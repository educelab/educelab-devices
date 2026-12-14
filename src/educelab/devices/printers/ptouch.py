"""Brother PT-1950/1960 label printer over raw USB.

The protocol was worked out from Brother's own jobs and test prints; see
docs/hardware/pt-1950/index.md and pt-1950/protocol.md, which every constant here
links to.
"""

import errno
import logging
import os
import queue
import sys
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum
from typing import Any

import numpy as np

from educelab.devices.device import DeviceInfo, synchronized
from educelab.devices.errors import (
    DeviceBusy,
    DeviceError,
    DeviceNotFound,
    DeviceTimeout,
    NotConnected,
    PrintError,
    import_optional,
)
from educelab.devices.printers.base import (
    CutMode,
    ImageKind,
    Media,
    Printer,
    PrinterCapabilities,
)

__all__ = [
    "TAPE_GEOMETRY",
    "PTouchPrinter",
    "Status",
    "StatusType",
    "TapeGeometry",
    "encode_jobs",
    "media_from_status",
    "packbits",
    "raster_lines",
]

logger = logging.getLogger(__name__)

MODEL = "PT-1950/1960"
VENDOR_ID, PRODUCT_ID = 0x04F9, 0x2019
OUT_ENDPOINT, IN_ENDPOINT = 0x02, 0x81  # pt-1950/index.md, Transport
HEAD_DOTS = 112  # pt-1950/protocol.md, Job format: 14-byte raster lines
LINE_BYTES = HEAD_DOTS // 8
# Along the tape, pt-1950/protocol.md, Job format; across, the head pitch.
DPI = 180.0

# pt-1950/protocol.md, Job format: what Brother's driver sends. ESC i M 02
# without cut marks; ESC i K 08 so the last label is fed and cut, not chained.
MODE = 0x02
# ESC i M: dashes before each label (pt-1950/protocol.md, Cut marks and copies).
CUT_MARKS = 0x40
ADVANCED = 0x08
PACKBITS = 2
PAGE_END = b"\x0c"  # more labels follow in this job
JOB_END = b"\x1a"  # print, feed, cut, end the job


@dataclass(frozen=True)
class TapeGeometry:
    """Where an image lands on the head for one tape width.

    Attributes:
        first_dot: Head dot that row 0 of an image prints on.
        dots: Rows an image may have.
        verified: Measured on this printer, rather than assumed.
    """

    first_dot: int
    dots: int
    verified: bool


# pt-1950/index.md, Geometry. Dots 13-96 printed fully on 12 mm tape, edge to edge,
# and the whole head on 18 mm. 6 and 9 mm use the print heights in Brother's
# PT-P750W reference (another model), centred where 12 mm is.
TAPE_GEOMETRY = {
    6: TapeGeometry(first_dot=39, dots=32, verified=False),
    9: TapeGeometry(first_dot=30, dots=50, verified=False),
    12: TapeGeometry(first_dot=13, dots=84, verified=True),
    18: TapeGeometry(first_dot=0, dots=112, verified=True),
}


def packbits(data: bytes) -> bytes:
    """Compress ``data`` with TIFF PackBits, as the printer's ``M 02`` mode expects."""
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        run = 1
        while i + run < n and data[i + run] == data[i] and run < 128:
            run += 1
        if run > 1:
            out += bytes([257 - run, data[i]])
            i += run
            continue
        start = i
        i += 1
        while i < n and i - start < 128 and not (i + 1 < n and data[i] == data[i + 1]):
            i += 1
        out += bytes([i - start - 1]) + data[start:i]
    return bytes(out)


def raster_lines(image: np.ndarray, first_dot: int) -> np.ndarray:
    """One raster line per image column, as (columns, 14) bytes.

    Row ``r`` of ``image`` prints on head dot ``first_dot + r``. The most
    significant bit of a line's first byte is dot 0.

    Raises:
        ValueError: The image doesn't fit on the head from ``first_dot``.
    """
    rows, columns = image.shape
    if first_dot < 0 or first_dot + rows > HEAD_DOTS:
        raise ValueError(
            f"{rows} rows from dot {first_dot} don't fit a {HEAD_DOTS}-dot head"
        )
    dots = np.zeros((columns, HEAD_DOTS), dtype=bool)
    dots[:, first_dot : first_dot + rows] = image.T
    return np.packbits(dots, axis=1)


def _label(image: np.ndarray, first_dot: int, end: bytes, mode: int = MODE) -> bytes:
    out = bytearray(b"\x1biM" + bytes([mode]))
    out += b"\x1biK" + bytes([ADVANCED])
    out += b"M" + bytes([PACKBITS])
    for line in raster_lines(image, first_dot):
        if line.any():
            packed = packbits(line.tobytes())
            out += b"G" + len(packed).to_bytes(2, "little") + packed
        else:
            out += b"Z"
    out += end
    return bytes(out)


def encode_jobs(
    images: Sequence[np.ndarray], cut: CutMode, first_dot: int
) -> list[tuple[bytes, int]]:
    """Encode bilevel ``images`` as print jobs, each with its number of labels.

    The printer cuts only at the end of a job (pt-1950/protocol.md, Several
    labels in one job), so `CutMode.EACH` makes one job per image and `CutMode.END` one job
    of every image, which repeats the controls for each label and ends all but
    the last with ``0C``. `CutMode.MARKS` is `CutMode.END` with cut marks on.
    """
    if cut is CutMode.EACH:
        return [(_label(image, first_dot, JOB_END), 1) for image in images]
    mode = MODE | CUT_MARKS if cut is CutMode.MARKS else MODE
    pages = [
        _label(image, first_dot, JOB_END if i == len(images) - 1 else PAGE_END, mode)
        for i, image in enumerate(images)
    ]
    return [(b"".join(pages), len(pages))]


class StatusType(IntEnum):
    """Status byte 18 (pt-1950/protocol.md, Status)."""

    REPLY = 0x00
    COMPLETED = 0x01
    ERROR = 0x02
    TURNED_OFF = 0x04
    NOTIFICATION = 0x05
    PHASE_CHANGE = 0x06


STATUS_SIZE = 32
STATUS_HEADER = b"\x80\x20"
NO_MEDIA = 0x01  # error information 1
COMMUNICATION_ERROR = 0x04  # error information 2; latches until read

# Error bits from Brother's references for other PT models (pt-1950/protocol.md,
# Status); only "no media" and "communication error" are seen on this printer.
ERROR_1 = {
    0x01: "no tape cassette",
    0x04: "cutter jam",
    0x08: "weak batteries",
    0x40: "high-voltage adapter",
}
ERROR_2 = {
    0x01: "wrong tape",
    0x04: "communication error",
    0x08: "communication buffer full",
    0x10: "cover open",
    0x20: "overheating",
}
TAPE_TYPES = {
    0x01: "laminated tape",
    0x03: "non-laminated tape",
    0x11: "heat-shrink tube",
    0x17: "heat-shrink tube",
}


@dataclass(frozen=True)
class Status:
    """A 32-byte status message, reduced to the bytes the driver reads.

    Attributes:
        error1: Error information 1 (byte 8).
        error2: Error information 2 (byte 9).
        tape_mm: Tape width in millimetres, 0 with no cassette (byte 10).
        tape_type: Tape type code (byte 11).
        mode: The last job's ``ESC i M`` value (byte 15).
        kind: What the message is (byte 18); a plain int if unknown.
        phase: 0 receiving, 1 printing (byte 19).
    """

    error1: int
    error2: int
    tape_mm: int
    tape_type: int
    mode: int
    kind: StatusType | int
    phase: int

    @classmethod
    def parse(cls, data: bytes) -> "Status":
        """Read a status message.

        Raises:
            ValueError: ``data`` isn't a 32-byte status message.
        """
        data = bytes(data)
        if len(data) != STATUS_SIZE or not data.startswith(STATUS_HEADER):
            raise ValueError(f"not a status message: {data.hex(' ')!r}")
        try:
            kind: StatusType | int = StatusType(data[18])
        except ValueError:
            kind = data[18]
        return cls(
            error1=data[8],
            error2=data[9],
            tape_mm=data[10],
            tape_type=data[11],
            mode=data[15],
            kind=kind,
            phase=data[19],
        )

    def errors(self) -> list[str]:
        """The error bits set, by name."""
        names = []
        for value, table, byte in (
            (self.error1, ERROR_1, 8),
            (self.error2, ERROR_2, 9),
        ):
            for bit in range(8):
                mask = 1 << bit
                if value & mask:
                    names.append(
                        table.get(mask, f"error bit {mask:#04x} in byte {byte}")
                    )
        return names


def media_from_status(status: Status) -> Media | None:
    """The loaded tape described by ``status``, or ``None`` with no cassette.

    Raises:
        PrintError: The tape's width has no entry in `TAPE_GEOMETRY`.
    """
    if status.error1 & NO_MEDIA or status.tape_mm == 0:
        return None
    geometry = TAPE_GEOMETRY.get(status.tape_mm)
    if geometry is None:
        raise PrintError(
            f"{status.tape_mm} mm tape is loaded, and the PT-1950/1960 driver has "
            f"no geometry for it; see docs/hardware/pt-1950/index.md, Geometry"
        )
    kind = TAPE_TYPES.get(status.tape_type, f"tape type {status.tape_type:#04x}")
    return Media(
        kind=kind, width_mm=float(status.tape_mm), printable_height=geometry.dots
    )


STATUS_REQUEST = b"\x1b@\x1biS"  # initialize, then request status, as Brother does
INVALIDATE = b"\x00" * 100  # pt-1950/protocol.md, Status: finishes a half-received job

# Seconds. pt-1950/index.md, Transport, and pt-1950/protocol.md, Sending a job: writes
# block while the printer prints; a 310 mm label took about 36 s (8.6 mm/s).
# Jobs get JOB_TIMEOUT per label for leader, cut and messages, plus their
# length at half the measured speed.
JOB_TIMEOUT = 15.0
PRINT_SPEED = 4.0  # mm/s
STATUS_TIMEOUT = 2.0
WRITE_TIMEOUT = 5.0
READ_POLL = 0.1
EMPTY_POLL = 0.005  # between empty packets
DRAIN_LIMIT = 64  # messages; a printer that never stops talking is broken

INTERFACE = 0
HARDWARE_DOC = "docs/hardware/pt-1950/index.md"
LINUX_ACCESS = f"{HARDWARE_DOC}#linux-access"
# ctypes doesn't search Homebrew's library folders, so pyusb misses its libusb.
HOMEBREW_LIBUSB = (
    "/opt/homebrew/lib/libusb-1.0.dylib",
    "/usr/local/lib/libusb-1.0.dylib",
)
NO_LIBUSB = (
    "pyusb found no libusb to talk to USB devices through. Install it: "
    "`brew install libusb` on macOS, `sudo apt install libusb-1.0-0` on Debian "
    f"or Ubuntu, `sudo dnf install libusb1` on Fedora. See {HARDWARE_DOC}."
)


def load_usb() -> Any:
    """Import pyusb, or explain how to install it."""
    usb = import_optional("usb", extra="usb")
    for module in ("usb.core", "usb.util", "usb.backend.libusb1"):
        import_optional(module, extra="usb")
    return usb


def find_printers(usb: Any) -> list[Any]:
    """The attached PT-1950/1960 printers, as pyusb devices.

    Raises:
        ImportError: pyusb can't find libusb.
    """
    try:
        found = usb.core.find(
            find_all=True,
            idVendor=VENDOR_ID,
            idProduct=PRODUCT_ID,
            backend=_backend(usb),
        )
        return list(found)
    except usb.core.NoBackendError as exc:
        raise ImportError(NO_LIBUSB) from exc


def _backend(usb: Any) -> Any:
    """Homebrew's libusb on macOS if pyusb can't find one, else ``None`` (pyusb's)."""
    if sys.platform != "darwin" or usb.backend.libusb1.get_backend() is not None:
        return None
    for path in HOMEBREW_LIBUSB:
        if os.path.exists(path):
            backend = usb.backend.libusb1.get_backend(find_library=lambda _, p=path: p)
            if backend is not None:
                return backend
    return None


def read_serial(usb: Any, device: Any) -> str | None:
    """A device's USB serial number, or ``None`` if it can't be read.

    pyusb raises ``ValueError`` when it can't read string descriptors, which on
    Linux usually means the udev rule isn't installed.
    """
    try:
        return device.serial_number
    except (ValueError, usb.core.USBError) as exc:
        logger.debug("can't read the serial number of a %s: %s", MODEL, exc)
        return None


class _Link:
    """Status requests and jobs over one opened printer's endpoints."""

    def __init__(self, usb: Any, device: Any) -> None:
        self._usb = usb
        self._device = device

    def write(self, data: bytes, timeout: float) -> None:
        logger.debug("> %d bytes: %s", len(data), data[:32].hex(" "))
        try:
            self._device.write(OUT_ENDPOINT, data, timeout=round(timeout * 1000))
        except self._usb.core.USBTimeoutError as exc:
            raise DeviceTimeout(f"{MODEL} didn't take data for {timeout:g} s") from exc
        except self._usb.core.USBError as exc:
            raise _usb_error(exc, "write to") from exc

    def read_raw(self, timeout: float) -> bytes | None:
        """One packet from the status endpoint, or ``None`` if none came.

        With nothing queued, the printer answers a read at once with an empty
        packet instead of letting it time out (pt-1950/protocol.md, Status), so poll.
        """
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            try:
                data = bytes(
                    self._device.read(
                        IN_ENDPOINT,
                        STATUS_SIZE,
                        timeout=max(1, round(remaining * 1000)),
                    )
                )
            except self._usb.core.USBTimeoutError:
                return None
            except self._usb.core.USBError as exc:
                raise _usb_error(exc, "read from") from exc
            if data:
                logger.debug("< %s", data.hex(" "))
                return data
            if remaining <= EMPTY_POLL:
                return None
            time.sleep(EMPTY_POLL)

    def read(self, timeout: float) -> Status | None:
        data = self.read_raw(timeout)
        if not data:
            return None
        try:
            return Status.parse(data)
        except ValueError:
            logger.debug("ignoring a packet that isn't a status message")
            return None

    def drain(self) -> None:
        """Discard messages left from earlier jobs (pt-1950/protocol.md, Status)."""
        for _ in range(DRAIN_LIMIT):
            if self.read_raw(READ_POLL / 5) is None:
                return
        raise DeviceError(f"{MODEL} keeps sending status messages")

    def request_status(self) -> Status:
        """Request status, retrying once after NULs to finish a half-received job."""
        self.drain()
        for request in (STATUS_REQUEST, INVALIDATE + STATUS_REQUEST):
            self.write(request, WRITE_TIMEOUT)
            deadline = time.monotonic() + STATUS_TIMEOUT
            while time.monotonic() < deadline:
                status = self.read(READ_POLL)
                if status is None:
                    continue
                if status.kind in (StatusType.REPLY, StatusType.ERROR):
                    return status
                logger.debug("skipping a %r message while waiting", status.kind)
            logger.debug("no status reply; clearing any half-received job")
        raise DeviceTimeout(f"{MODEL} didn't answer a status request")

    def print_job(self, job: bytes, labels: int, timeout: float) -> int:
        """Send ``job`` and wait for ``labels`` "printing completed" messages.

        A thread reads the status endpoint while the job is written, as
        Brother's software does: a job over about 4 KB doesn't print otherwise
        (pt-1950/protocol.md, Sending a job).

        Returns:
            The number of labels the printer confirmed, always ``labels``.

        Raises:
            PrintError: The printer reported an error; ``printed`` counts the
                labels it confirmed first.
            DeviceTimeout: The job didn't finish within ``timeout`` seconds.
        """
        messages: queue.Queue[Status | Exception] = queue.Queue()
        stop = threading.Event()

        def read_messages() -> None:
            try:
                while not stop.is_set():
                    status = self.read(READ_POLL)
                    if status is not None:
                        messages.put(status)
            except Exception as exc:  # noqa: BLE001 - raised in the waiting thread
                messages.put(exc)

        reader = threading.Thread(
            target=read_messages, name="ptouch-status", daemon=True
        )
        deadline = time.monotonic() + timeout
        reader.start()
        try:
            self.write(job, timeout)
            return self._await_labels(messages, labels, deadline)
        finally:
            stop.set()
            reader.join()

    def _await_labels(
        self,
        messages: "queue.Queue[Status | Exception]",
        labels: int,
        deadline: float,
    ) -> int:
        done = 0
        while done < labels:
            try:
                message = messages.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                raise DeviceTimeout(
                    f"{MODEL} confirmed {done} of {labels} labels in time"
                ) from None
            if isinstance(message, Exception):
                raise message
            if message.kind is StatusType.ERROR:
                raise PrintError(f"{MODEL} reported {_describe(message)}", printed=done)
            if message.kind is StatusType.COMPLETED:
                done += 1
        return done


class PTouchPrinter(Printer):
    """A Brother PT-1950/1960 tape label printer, over raw USB.

    Prints bilevel images at 180 dpi on TZe tape. The printer cuts only at the
    end of a job, so `CutMode.EACH` prints each image as its own job, each
    with about 25 mm of blank leader; `CutMode.END` prints the batch on one
    strip, and `CutMode.MARKS` adds a cut mark before each image on it. Only
    12 mm tape is measured; see docs/hardware/pt-1950/index.md.

    Args:
        serial_number: The printer's USB serial number. ``None`` opens the only
            one attached and refuses to guess when there are several.
        usb: The ``usb`` package (pyusb), or a stand-in with the same calls
            for testing. ``None`` imports pyusb on `open()`.
    """

    def __init__(self, serial_number: str | None = None, *, usb: Any = None) -> None:
        super().__init__()
        self._serial_number = serial_number
        self._usb = usb
        self._device: Any = None
        self._link: _Link | None = None

    @property
    def info(self) -> DeviceInfo:
        return DeviceInfo(
            backend="ptouch",
            model=MODEL,
            serial_number=self._serial_number,
            vendor="Brother",
        )

    @property
    def capabilities(self) -> PrinterCapabilities:
        return PrinterCapabilities(
            resolution_dpi=(DPI, DPI),
            cut_modes=frozenset(CutMode),
            image_kinds=frozenset({ImageKind.BILEVEL}),
        )

    @classmethod
    def discover(cls) -> list[DeviceInfo]:
        """List attached PT-1950/1960 printers by USB serial number.

        Nothing is sent to the printers. A serial number that can't be read
        (on Linux, usually a missing udev rule) is ``None``.

        Raises:
            ImportError: pyusb or libusb isn't installed.
        """
        usb = load_usb()
        return [
            DeviceInfo(
                backend="ptouch",
                model=MODEL,
                serial_number=read_serial(usb, device),
                vendor="Brother",
            )
            for device in find_printers(usb)
        ]

    def __repr__(self) -> str:
        serial = f" {self._serial_number}" if self._serial_number else ""
        return f"<PTouchPrinter{serial}>"

    def _open(self) -> None:
        usb = self._usb if self._usb is not None else load_usb()
        device = self._select(usb, find_printers(usb))
        self._usb, self._device = usb, device
        try:
            self._claim(usb, device)
            self._link = _Link(usb, device)
            status = self._status()
            errors = [e for e in status.errors() if e != ERROR_1[NO_MEDIA]]
            if errors:
                raise PrintError(f"{self!r} reports {', '.join(errors)}")
        except BaseException:
            self._close()
            raise

    def _select(self, usb: Any, found: list[Any]) -> Any:
        serials = [read_serial(usb, device) for device in found]
        if self._serial_number is not None:
            matches = [
                d
                for d, s in zip(found, serials, strict=True)
                if s == self._serial_number
            ]
            if not matches and None in serials:
                raise DeviceError(
                    f"can't read the serial number of an attached {MODEL}, so "
                    f"can't tell whether it is {self._serial_number}. On Linux, "
                    f"install the udev rule for {VENDOR_ID:04x}:{PRODUCT_ID:04x}; "
                    f"see {LINUX_ACCESS}."
                )
            found = matches
        if not found:
            wanted = (
                f" with serial {self._serial_number}" if self._serial_number else ""
            )
            raise DeviceNotFound(
                f"no {MODEL} ({VENDOR_ID:04x}:{PRODUCT_ID:04x}) attached{wanted}"
            )
        if len(found) > 1:
            listed = ", ".join(str(s) for s in serials)
            raise DeviceNotFound(
                f"{len(found)} {MODEL} printers are attached ({listed}); "
                f"pass serial_number to choose one"
            )
        device = found[0]
        if self._serial_number is None:
            self._serial_number = read_serial(usb, device)
        return device

    def _claim(self, usb: Any, device: Any) -> None:
        try:
            # usblp binds printer-class interfaces on Linux
            # (pt-1950/index.md, Linux access).
            if sys.platform.startswith("linux") and device.is_kernel_driver_active(
                INTERFACE
            ):
                logger.info("detaching the usblp kernel driver from %r", self)
                device.detach_kernel_driver(INTERFACE)
            device.set_configuration()
            usb.util.claim_interface(device, INTERFACE)
        except usb.core.USBError as exc:
            raise self._open_error(exc) from exc

    def _open_error(self, exc: Exception) -> DeviceError:
        code = getattr(exc, "errno", None)
        if code == errno.ENODEV:
            return NotConnected(f"{self!r} was disconnected while opening ({exc})")
        if sys.platform == "win32":
            return DeviceError(
                f"couldn't open {self!r} ({exc}). This driver reaches the printer "
                f"through libusb, and Brother's Windows driver holds it; Windows "
                f"isn't supported yet. See {HARDWARE_DOC}."
            )
        if code in (errno.EACCES, errno.EPERM):
            if not sys.platform.startswith("linux"):
                return DeviceError(
                    f"no access to {self!r} ({exc}); another program may hold it. "
                    f"See {HARDWARE_DOC}."
                )
            return DeviceError(
                f"no permission to open {self!r} ({exc}). On Linux, install the "
                f"udev rule for {VENDOR_ID:04x}:{PRODUCT_ID:04x}; see {LINUX_ACCESS}."
            )
        if code == errno.EBUSY:
            return DeviceBusy(
                f"another process holds {self!r} ({exc}); on Linux, usually CUPS. "
                f"See {LINUX_ACCESS}."
            )
        return DeviceError(f"couldn't open {self!r}: {exc}")

    def _close(self) -> None:
        usb, device = self._usb, self._device
        self._device, self._link = None, None
        if device is None or usb is None:
            return
        try:
            usb.util.release_interface(device, INTERFACE)
        except usb.core.USBError as exc:
            # The printer may already be gone; disposing below still frees it.
            logger.debug("couldn't release %r: %s", self, exc)
        usb.util.dispose_resources(device)

    def _status(self) -> Status:
        """Read status, reading again once to clear a latched communication error."""
        assert self._link is not None
        status = self._link.request_status()
        if status.error2 == COMMUNICATION_ERROR and not status.error1 & ~NO_MEDIA:
            logger.debug("clearing a latched communication error")
            status = self._link.request_status()
        return status

    def _media(self) -> Media | None:
        return media_from_status(self._status())

    def _print(
        self,
        images: tuple[np.ndarray, ...],
        kind: ImageKind,
        cut: CutMode,
        media: Media,
    ) -> None:
        geometry = TAPE_GEOMETRY[round(media.width_mm)]
        jobs = encode_jobs(images, cut, geometry.first_dot)
        columns = [image.shape[1] for image in images]
        lengths = columns if cut is CutMode.EACH else [sum(columns)]
        self._send(jobs, lengths, media)

    @synchronized
    def print_across_head(self, image: np.ndarray) -> None:
        """Print a bilevel image with one row per head dot, whatever tape is loaded.

        For measuring where a tape width's edges fall on the head
        (docs/hardware/onboarding/printers.md). Dots off the tape print on
        nothing. Use `print()` for labels.

        Raises:
            TypeError: ``image`` isn't a bool array.
            ValueError: ``image`` doesn't have `HEAD_DOTS` rows, or is empty.
            PrintError: No tape is loaded, or the printer reported an error.
        """
        if not isinstance(image, np.ndarray) or image.dtype != np.bool_:
            raise TypeError("print_across_head() takes a bool array")
        if image.ndim != 2 or image.shape[0] != HEAD_DOTS or image.shape[1] == 0:
            raise ValueError(
                f"the image needs {HEAD_DOTS} rows and at least one column, "
                f"not shape {image.shape}"
            )
        media = self._media()
        if media is None:
            raise PrintError(f"{self!r} has no media loaded")
        jobs = encode_jobs([image], CutMode.EACH, first_dot=0)
        self._send(jobs, [image.shape[1]], media)

    def _send(
        self, jobs: list[tuple[bytes, int]], lengths: list[int], media: Media
    ) -> None:
        """Send each job and wait for it, with a timeout from its length in lines."""
        assert self._link is not None
        printed = 0
        for (job, labels), length in zip(jobs, lengths, strict=True):
            timeout = JOB_TIMEOUT * labels + length / DPI * 25.4 / PRINT_SPEED
            try:
                self._check_ready(media)
                printed += self._link.print_job(job, labels, timeout)
            except PrintError as exc:
                raise PrintError(str(exc), printed=printed + exc.printed) from exc

    def _check_ready(self, media: Media) -> None:
        status = self._status()
        if status.kind is StatusType.ERROR or status.errors():
            raise PrintError(f"{self!r} reports {_describe(status)}")
        if status.tape_mm != round(media.width_mm):
            raise PrintError(
                f"{self!r} now has {status.tape_mm} mm tape, not the "
                f"{media.width_mm:g} mm the batch was checked against"
            )


def _describe(status: Status) -> str:
    return ", ".join(status.errors()) or "an error"


def _usb_error(exc: Exception, action: str) -> DeviceError:
    if getattr(exc, "errno", None) == errno.ENODEV:
        return NotConnected(f"{MODEL} was disconnected ({exc})")
    return DeviceError(f"couldn't {action} the {MODEL}: {exc}")
