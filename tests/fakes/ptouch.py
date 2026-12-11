"""A stand-in for pyusb with a Brother PT-1950/1960 behind it.

Pass a `FakeUsb` wherever `PTouchPrinter` takes ``usb``. Each `FakePTouch` is
both the pyusb device and the printer: it parses what is written to it as the
real printer does (docs/hardware/pt-1950/index.md) and records each job it prints in
`jobs`. What it models, all seen on the lab's unit:

- ``ESC @`` ``ESC i S`` is answered with a 32-byte status. With no cassette the
  reply is an error (status type 02, "no media").
- Each label printed sends a phase change to printing, "printing completed",
  and a phase change back to receiving. Messages wait in a queue until read,
  so a status request sent after a job can read the job's last message first.
- A job over 4 KB prints only once the host reads the status endpoint after
  sending it. A write before that discards the job and latches a
  communication error (`04` in byte 9) that clears after one status reply.
- A command the printer doesn't know, ``ESC i A`` among them, raises an
  interface error: an error message with `04`, and everything up to the next
  ``ESC @`` is ignored.

The printer finishes instantly; nothing here waits for real printing time.

For opening, `FakePTouch.fail` makes a pyusb call raise a `FakeUSBError` with
the given errno (as pyusb reports a permission or busy error), and
``serial_readable=False`` makes the serial number raise as pyusb does on Linux
without access to the device.
"""

import threading
from array import array
from collections import deque
from dataclasses import dataclass, field
from types import SimpleNamespace

import numpy as np

VID, PID = 0x04F9, 0x2019
HEAD_DOTS = 112
LINE_BYTES = HEAD_DOTS // 8
REFUSE_ABOVE = 4096  # bytes; larger jobs need a status read to print

REPLY, COMPLETED, ERROR, PHASE_CHANGE = 0x00, 0x01, 0x02, 0x06
RECEIVING, PRINTING = 0x00, 0x01
NO_MEDIA = 0x01  # error information 1
COMMUNICATION_ERROR = 0x04  # error information 2


class FakeUSBError(OSError):
    def __init__(self, strerror: str, errno: int | None = None):
        super().__init__(errno, strerror)


class FakeUSBTimeoutError(FakeUSBError):
    pass


class FakeNoBackendError(ValueError):
    pass


def unpackbits(data: bytes) -> bytes:
    """Expand TIFF PackBits, as the printer does."""
    out = bytearray()
    i = 0
    while i < len(data):
        n = data[i] - 256 if data[i] > 127 else data[i]
        i += 1
        if n >= 0:
            out += data[i : i + n + 1]
            i += n + 1
        elif n != -128:
            out += bytes([data[i]]) * (1 - n)
            i += 1
    return bytes(out)


@dataclass
class PrintedPage:
    """One label as the printer received it: unpacked 14-byte raster lines."""

    lines: list[bytes]
    mode: int
    advanced: int

    def dots(self) -> np.ndarray:
        """The label as (head dots, lines) of bool, head dot 0 in row 0."""
        if not self.lines:
            return np.zeros((HEAD_DOTS, 0), dtype=bool)
        raw = np.frombuffer(b"".join(self.lines), dtype=np.uint8)
        return np.unpackbits(raw.reshape(len(self.lines), LINE_BYTES), axis=1).T == 1


@dataclass
class PrintedJob:
    pages: list[PrintedPage]
    size: int  # bytes received for the job

    @property
    def chained(self) -> bool:
        """Whether the last label was left uncut for the next job."""
        return not self.pages[-1].advanced & 0x08


@dataclass
class _Page:
    lines: list[bytes] = field(default_factory=list)
    mode: int = 0
    advanced: int = 0


class FakePTouch:
    """A PT-1950/1960 on the USB bus, as pyusb would see it.

    Args:
        serial_number: The USB serial number.
        tape_mm: Width of the loaded tape, or ``None`` for no cassette.
        tape_type: Status byte 11 for the loaded tape (1 is laminated).
    """

    idVendor = VID
    idProduct = PID
    manufacturer = "Brother"
    product = "PT-1950/1960"

    def __init__(
        self,
        serial_number: str = "A6G180619",
        tape_mm: int | None = 12,
        tape_type: int = 0x01,
    ) -> None:
        self._serial_number = serial_number
        self.serial_readable = True
        self.fail: dict[str, int] = {}  # pyusb call -> errno it raises
        self.claimed = False
        self.detached = 0
        self.tape_mm = tape_mm
        self.tape_type = tape_type
        self.error1 = 0  # persistent conditions, e.g. 0x04 cutter jam
        self.error2 = 0  # e.g. 0x10 cover open
        self.latched_error2 = 0
        self.fail_after_pages: int | None = None  # then send an error message
        self.fail_error1 = 0x04
        self.jobs: list[PrintedJob] = []
        self.refused_jobs = 0
        self.status_requests = 0
        self.interface_errors = 0
        self.written = bytearray()
        self.reads = 0
        self.configured = False
        self.kernel_driver_active = False
        # The unit answers a read at once with an empty packet when nothing is
        # queued, and its status reply came after four (pt-1950/protocol.md, Status).
        self.empty_when_idle = True
        self.reply_delay = 4  # empty packets before a status reply
        self.block_limit = 0.02  # seconds a read waits when not empty_when_idle
        self._delay = 0

        self._cond = threading.Condition()
        self._out: deque[bytes] = deque()
        self._in = bytearray()
        self._ignoring = False  # after an interface error, until ESC @
        self._mode = 0
        self._advanced = 0
        self._compression = 0
        self._page: _Page | None = None
        self._pages: list[PrintedPage] = []
        self._job_bytes = 0
        self._job_reads = 0
        self._pending: PrintedJob | None = None

    # pyusb device calls

    @property
    def serial_number(self) -> str:
        if not self.serial_readable:
            raise ValueError(
                "The device has no langid (permission issue, no string "
                "descriptors supported or device error)"
            )
        return self._serial_number

    def _maybe_fail(self, call: str) -> None:
        if call in self.fail:
            raise FakeUSBError(
                f"[Errno {self.fail[call]}] {call} failed", self.fail[call]
            )

    def set_configuration(self) -> None:
        self._maybe_fail("set_configuration")
        self.configured = True

    def is_kernel_driver_active(self, interface: int) -> bool:
        return self.kernel_driver_active

    def detach_kernel_driver(self, interface: int) -> None:
        self._maybe_fail("detach_kernel_driver")
        self.kernel_driver_active = False
        self.detached += 1

    def write(self, endpoint: int, data: bytes, timeout: int | None = None) -> int:
        assert endpoint == 0x02, f"bulk OUT is 0x02, not {endpoint:#x}"
        data = bytes(data)
        with self._cond:
            self.written += data
            if self._pending is not None:
                self._refuse_pending()
            self._in += data
            self._parse()
            self._cond.notify_all()
        return len(data)

    def read(self, endpoint: int, size: int, timeout: int | None = None) -> array:
        assert endpoint == 0x81, f"bulk IN is 0x81, not {endpoint:#x}"
        with self._cond:
            self.reads += 1
            if self._job_active():
                self._job_reads += 1
            if self._pending is not None:
                job, self._pending = self._pending, None
                self._print(job)
            if self._delay:
                self._delay -= 1
                return array("B")
            if self.empty_when_idle:
                if not self._out:
                    return array("B")
            else:
                wait = self.block_limit
                if timeout is not None:
                    wait = min(wait, timeout / 1000)
                self._cond.wait_for(lambda: bool(self._out), timeout=wait)
                if not self._out:
                    raise FakeUSBTimeoutError("Operation timed out", errno=110)
            return array("B", self._out.popleft()[:size])

    # Test helpers

    def queue_raw(self, data: bytes) -> None:
        """Put ``data`` on the status endpoint, e.g. an empty packet."""
        with self._cond:
            self._out.append(bytes(data))
            self._cond.notify_all()

    def pending_messages(self) -> list[bytes]:
        with self._cond:
            return list(self._out)

    def status(self, kind: int, phase: int = RECEIVING, err1=0, err2=0) -> bytes:
        loaded = self.tape_mm is not None
        msg = bytearray(32)
        msg[0:6] = b"\x80\x20B050"
        msg[8] = err1
        msg[9] = err2
        msg[10] = self.tape_mm if loaded else 0
        msg[11] = self.tape_type if loaded else 0
        msg[15] = self._mode
        msg[18] = kind
        msg[19] = phase
        return bytes(msg)

    # The printer

    def _job_active(self) -> bool:
        return self._page is not None or bool(self._pages)

    def _send(self, kind: int, phase: int = RECEIVING, err1=0, err2=0) -> None:
        self._out.append(self.status(kind, phase, err1, err2))

    def _parse(self) -> None:
        buf = self._in
        while buf:
            b = buf[0]
            if self._ignoring:
                at = buf.find(b"\x1b@")
                if at < 0:
                    del buf[: max(len(buf) - 1, 0)]
                    return
                del buf[:at]
                self._ignoring = False
                continue
            if b == 0x00:
                del buf[:1]
            elif b == 0x1B:
                if len(buf) < 2:
                    return
                if buf[1] == ord("@"):
                    del buf[:2]
                    self._initialize()
                elif buf[1] == ord("i"):
                    if len(buf) < 3:
                        return
                    cmd = chr(buf[2])
                    if cmd == "S":
                        del buf[:3]
                        self._status_request()
                    elif cmd in "MK":
                        if len(buf) < 4:
                            return
                        value = buf[3]
                        del buf[:4]
                        self._start_page(4)
                        if cmd == "M":
                            self._mode = self._page.mode = value
                        else:
                            self._advanced = self._page.advanced = value
                    else:
                        self._interface_error()
                else:
                    self._interface_error()
            elif b == ord("M"):
                if len(buf) < 2:
                    return
                self._compression = buf[1]
                del buf[:2]
                self._start_page(2)
            elif b == ord("G"):
                if len(buf) < 3:
                    return
                n = buf[1] | buf[2] << 8
                if len(buf) < 3 + n:
                    return
                payload = bytes(buf[3 : 3 + n])
                del buf[: 3 + n]
                line = unpackbits(payload) if self._compression == 2 else payload
                self._start_page(3 + n)
                self._page.lines.append(line[:LINE_BYTES].ljust(LINE_BYTES, b"\0"))
            elif b == ord("Z"):
                del buf[:1]
                self._start_page(1)
                self._page.lines.append(bytes(LINE_BYTES))
            elif b in (0x0C, 0x1A):
                del buf[:1]
                self._start_page(1)
                self._end_page(last=b == 0x1A)
            else:
                self._interface_error()

    def _initialize(self) -> None:
        self._page = None
        self._pages = []
        self._job_bytes = 0
        self._job_reads = 0
        self._mode = 0
        self._advanced = 0
        self._compression = 0

    def _status_request(self) -> None:
        self.status_requests += 1
        self._delay = self.reply_delay
        err2 = self.error2 | self.latched_error2
        self.latched_error2 = 0
        if self.tape_mm is None:
            self._send(ERROR, err1=self.error1 | NO_MEDIA, err2=err2)
            return
        self._send(REPLY, err1=self.error1, err2=err2)

    def _interface_error(self) -> None:
        self.interface_errors += 1
        self._initialize()
        self._ignoring = True
        self._send(ERROR, err2=COMMUNICATION_ERROR)

    def _start_page(self, size: int) -> None:
        self._job_bytes += size
        if self._page is None:
            self._page = _Page(mode=self._mode, advanced=self._advanced)

    def _end_page(self, last: bool) -> None:
        page = self._page
        self._pages.append(PrintedPage(page.lines, page.mode, page.advanced))
        self._page = None
        if not last:
            return
        job = PrintedJob(self._pages, self._job_bytes)
        reads = self._job_reads
        self._pages = []
        self._job_bytes = 0
        self._job_reads = 0
        if job.size > REFUSE_ABOVE and reads == 0:
            self._pending = job
        else:
            self._print(job)

    def _refuse_pending(self) -> None:
        self._pending = None
        self.refused_jobs += 1
        self.latched_error2 |= COMMUNICATION_ERROR

    def _print(self, job: PrintedJob) -> None:
        if self.tape_mm is None or self.error1 or self.error2:
            err1 = self.error1 | (NO_MEDIA if self.tape_mm is None else 0)
            self._send(ERROR, err1=err1, err2=self.error2)
            return
        printed: list[PrintedPage] = []
        for page in job.pages:
            if self.fail_after_pages is not None and len(printed) >= (
                self.fail_after_pages
            ):
                self._send(ERROR, PRINTING, err1=self.fail_error1)
                break
            self._send(PHASE_CHANGE, PRINTING)
            self._send(COMPLETED, PRINTING)
            self._send(PHASE_CHANGE, RECEIVING)
            printed.append(page)
        if printed:
            self.jobs.append(PrintedJob(printed, job.size))


class FakeUsb:
    """The slice of the ``usb`` package (pyusb) the driver uses.

    ``default_backend`` says whether pyusb finds libusb on its own;
    ``libraries`` lists library paths a ``find_library`` may name instead.
    """

    def __init__(self, *printers: FakePTouch) -> None:
        self.printers = list(printers)
        self.disposed: list[FakePTouch] = []
        self.default_backend = True
        self.libraries: set[str] = set()
        self.find_backends: list[object] = []
        self.core = SimpleNamespace(
            find=self._find,
            USBError=FakeUSBError,
            USBTimeoutError=FakeUSBTimeoutError,
            NoBackendError=FakeNoBackendError,
        )
        self.util = SimpleNamespace(
            dispose_resources=self._dispose,
            claim_interface=self._claim,
            release_interface=self._release,
        )
        self.backend = SimpleNamespace(
            libusb1=SimpleNamespace(get_backend=self._get_backend)
        )

    def _get_backend(self, find_library=None):
        if find_library is None:
            return "libusb" if self.default_backend else None
        path = find_library("usb-1.0")
        return f"libusb at {path}" if path in self.libraries else None

    def _claim(self, device: FakePTouch, interface: int) -> None:
        device._maybe_fail("claim_interface")
        device.claimed = True

    def _release(self, device: FakePTouch, interface: int) -> None:
        device.claimed = False

    def _find(
        self, find_all=False, idVendor=None, idProduct=None, backend=None, **kwargs
    ):
        self.find_backends.append(backend)
        if backend is None and not self.default_backend:
            raise FakeNoBackendError("No backend available")
        found = [
            p
            for p in self.printers
            if (idVendor is None or p.idVendor == idVendor)
            and (idProduct is None or p.idProduct == idProduct)
        ]
        if find_all:
            return iter(found)
        return found[0] if found else None

    def _dispose(self, device: FakePTouch) -> None:
        self.disposed.append(device)
