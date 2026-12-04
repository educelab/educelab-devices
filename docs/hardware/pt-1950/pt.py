# /// script
# requires-python = ">=3.11"
# dependencies = ["pyusb", "pillow", "qrcode"]
# ///
"""Prototype PT-1950/1960 printing over raw USB, using the job format
captured from Brother's Windows driver (P-touch Editor, PT19r.dll).
See ../pt-1950.md for the protocol and what was verified.

  uv run pt.py status
  uv run pt.py replay FILE.prn            send a captured job as-is
  uv run pt.py calib [--png out.png]
  uv run pt.py edges [--png out.png]      which head dots land on the tape
  uv run pt.py label QR L1 L2 [--module N] [--png out.png]
  uv run pt.py image IMAGE [--top N]      print a black-and-white image
  uv run pt.py job IMAGE --out job.bin    encode only, for checking
  uv run pt.py batch N [--mode 0x42] [--advanced 0x00] [--cut-each N] [--separate]
                                          numbered labels as one job (--out to check)
"""

import argparse
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

VID, PID = 0x04F9, 0x2019  # Brother PT-1950/1960
HEAD_PX = 112  # 14 bytes per raster line, as Brother's driver sends
DPI = 180
# Image height per tape width. 12 mm tape covers head dots 13-94 (pt-1950.md, Geometry);
# 6, 9 and 18 mm are unmeasured.
TAPE_PX = {6: 32, 9: 52, 12: 76, 18: 112}
FONT = "/System/Library/Fonts/Supplemental/Courier New Bold.ttf"
# Status byte 18, from Brother's raster references for other PT models (assumed here).
# Status tables from Brother's raster reference for the PT-E550W/P750W/P710BT (v1.02)
# and PT-P900 (v1.02); assumed here.
STATUS_TYPE = {
    0x00: "reply",
    0x01: "printing completed",
    0x02: "error",
    0x04: "turned off",
    0x05: "notification",
    0x06: "phase change",
}
MEDIA = {
    0x00: "none",
    0x01: "laminated",
    0x03: "non-laminated",
    0x11: "heat-shrink 2:1",
    0x17: "heat-shrink 3:1",
    0xFF: "incompatible",
}
ERROR_1 = {
    0x01: "no media",
    0x04: "cutter jam",
    0x08: "weak batteries",
    0x40: "high-voltage adapter",
}
ERROR_2 = {
    0x01: "replace media",
    0x04: "communication error (P900)",
    0x08: "communication buffer full (P900)",
    0x10: "cover open",
    0x20: "overheating",
}
TAPE_COLOR = {
    0x01: "white",
    0x02: "other",
    0x03: "clear",
    0x04: "red",
    0x05: "blue",
    0x06: "yellow",
    0x07: "green",
    0x08: "black",
    0x09: "clear (white text)",
    0x20: "matte white",
    0x21: "matte clear",
    0x22: "matte silver",
    0x23: "satin gold",
    0x24: "satin silver",
    0x30: "blue (D)",
    0x31: "red (D)",
    0x40: "fluorescent orange",
    0x41: "fluorescent yellow",
    0x50: "berry pink (S)",
    0x51: "light gray (S)",
    0x52: "lime green (S)",
    0x60: "yellow (F)",
    0x61: "pink (F)",
    0x62: "blue (F)",
    0x70: "white (heat-shrink)",
    0x90: "white (flex ID)",
    0x91: "yellow (flex ID)",
    0xF0: "cleaning",
    0xF1: "stencil",
    0xFF: "incompatible",
}
TEXT_COLOR = {
    0x01: "white",
    0x02: "other",
    0x04: "red",
    0x05: "blue",
    0x08: "black",
    0x0A: "gold",
    0x62: "blue (F)",
    0xF0: "cleaning",
    0xF1: "stencil",
    0xFF: "incompatible",
}
PRN_HEADER = 58  # Brother spool wrapper at the start of a captured .prn


def packbits(data: bytes) -> bytes:
    """TIFF PackBits: runs of 2+ equal bytes as repeats, the rest as literals."""
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        j = i
        while j + 1 < n and data[j + 1] == data[i] and j - i < 127:
            j += 1
        if j > i:  # repeat run of j - i + 1
            out += bytes([257 - (j - i + 1), data[i]])
            i = j + 1
            continue
        j = i + 1  # literal run until the next repeat
        while j < n and j - i < 128 and not (j + 1 < n and data[j] == data[j + 1]):
            j += 1
        out += bytes([j - i - 1]) + data[i:j]
        i = j
    return bytes(out)


def raster_lines(im: Image.Image, top: int | None = None) -> list[bytes]:
    """One 14-byte line per image column; image row 0 is the first byte's MSB."""
    bw = im.convert("1")
    if bw.height > HEAD_PX:
        sys.exit(f"image is {bw.height} px tall; the head has {HEAD_PX} dots")
    top = (HEAD_PX - bw.height) // 2 if top is None else top
    px = bw.load()
    lines = []
    for x in range(bw.width):
        line = bytearray(HEAD_PX // 8)
        for y in range(bw.height):
            if px[x, y] == 0:
                d = top + y
                line[d // 8] |= 0x80 >> (d % 8)
        lines.append(bytes(line))
    return lines


MODE = (
    0x02  # ESC i M as Brother's PT-1950 driver sends it; 0x40 is P-touch's "cut marks"
)
ADVANCED = 0x08  # ESC i K: no chain printing, so the last label is fed and cut


def encode_job(
    pages: list[list[bytes]],
    mode: int = MODE,
    advanced: int = ADVANCED,
    cut_each: int | None = None,
    repeat_controls: bool = True,
) -> bytes:
    """One job of one or more labels (pages), each a list of raster lines.

    Control codes go before each page, 0C after every page but the last, 1A after
    the last, as in Brother's raster reference for the PT-E550W/P750W/P710BT. On the
    PT-1950/1960 the labels print on one strip; nothing cuts between them, and
    ESC i A is refused (pt-1950.md, Several labels in one job).
    """
    out = bytearray()
    for i, lines in enumerate(pages):
        if i == 0 or repeat_controls:
            out += b"\x1biM" + bytes([mode])
            if cut_each is not None:
                out += b"\x1biA" + bytes([cut_each])
            out += b"\x1biK" + bytes([advanced])
            out += b"M\x02"  # PackBits
        for line in lines:
            if any(line):
                enc = packbits(line)
                out += b"G" + len(enc).to_bytes(2, "little") + enc
            else:
                out += b"Z"
        out += b"\x1a" if i == len(pages) - 1 else b"\x0c"
    return bytes(out)


class Printer:
    def __init__(self):
        import usb.core

        self.dev = usb.core.find(idVendor=VID, idProduct=PID)
        if self.dev is None:
            sys.exit("PT-1950/1960 (04f9:2019) not found")
        self.dev.set_configuration()

    def send(self, data: bytes):
        for i in range(0, len(data), 64):
            self.dev.write(0x02, data[i : i + 64], timeout=10000)

    def reset(self):
        self.send(b"\x00" * 100 + b"\x1b@")  # clear any half-received job, initialize

    def read_status(self, timeout_ms: int = 500) -> bytes | None:
        import usb.core

        try:
            buf = bytes(self.dev.read(0x81, 32, timeout=timeout_ms))
        except usb.core.USBTimeoutError:
            return None
        return buf if len(buf) == 32 else None

    def status(self) -> bytes:
        for attempt in range(3):
            if attempt:  # a half-received job may be swallowing commands
                self.reset()
            self.send(b"\x1b@\x1biS")  # as Brother's software does
            for _ in range(6):
                st = self.read_status()
                if st:
                    return st
        sys.exit("no status reply")

    def ready(self) -> bytes:
        st = self.status()
        if st[8] or st[9]:  # error bits latch until read once, so read again
            st = self.status()
        describe(st)
        if st[8] or st[9]:
            sys.exit("printer reports an error; clear it on the printer first")
        return st

    def print_job(
        self,
        job: bytes,
        settle: float = 0.6,
        rate: float | None = None,
        burst: int = 2048,
        timeout: float = 120.0,
        pages: int = 1,
    ):
        """Send a job the way Brother's software does, then wait until it has printed.

        Call ready() first. Brother waits about 0.55 s after the status read, sends the
        whole job at once and reads the printer's status messages until it reports the
        print complete (pt-1950.md, Sending a job). With rate set, the job is instead
        paced: burst bytes at once, then rate bytes/s. Brother's reference says a
        multi-page job reports "printing completed" once per page, so wait for pages.
        """
        time.sleep(settle)
        t0 = time.monotonic()
        if rate is None:
            self.dev.write(0x02, job, timeout=60000)
        else:
            self.send(job[:burst])
            for i in range(burst, len(job), 64):
                time.sleep(64 / rate)
                self.send(job[i : i + 64])
        print(f"job sent: {len(job)} bytes in {time.monotonic() - t0:.2f} s")
        done = 0
        while time.monotonic() - t0 < timeout:
            st = self.read_status()
            if st is None:
                continue
            kind = STATUS_TYPE.get(st[18], hex(st[18]))
            print(
                f"  {time.monotonic() - t0:5.1f} s  {kind}, phase {st[19]:#04x} "
                f"{st[20]:02x}{st[21]:02x}, notification {st[22]:#04x}, "
                f"errors {st[8]:#04x} {st[9]:#04x}"
            )
            if st[18] == 0x02:
                return st
            if st[18] == 0x01:
                done += 1
                if done == pages:
                    return st
        sys.exit(f"{done} of {pages} completion messages from the printer")


def flags(v: int, names: dict[int, str]) -> str:
    return ", ".join(names.get(1 << b, f"bit {b}") for b in range(8) if v >> b & 1)


def describe(st: bytes):
    """Every status byte, named as in Brother's raster references (assumed here)."""
    print("status:", st.hex(" "))
    print(f"  0-1   head mark, size: {st[0]:#04x} {st[1]:#04x}")
    print(f"  2-5   Brother, series, model, country: {st[2:6]!r}")
    print(f"  6-7   reserved: {st[6]:#04x} {st[7]:#04x}")
    print(f"  8     error 1: {st[8]:#04x} {flags(st[8], ERROR_1)}")
    print(f"  9     error 2: {st[9]:#04x} {flags(st[9], ERROR_2)}")
    print(f"  10    media width: {st[10]} mm")
    print(f"  11    media type: {MEDIA.get(st[11], hex(st[11]))}")
    print(f"  12-14 colors, fonts, reserved: {st[12]:#04x} {st[13]:#04x} {st[14]:#04x}")
    print(f"  15    mode: {st[15]:#04x}")
    print(f"  16    density: {st[16]:#04x}")
    print(f"  17    media length: {st[17]} mm")
    print(f"  18    status type: {STATUS_TYPE.get(st[18], hex(st[18]))}")
    print(f"  19-21 phase: type {st[19]:#04x}, number {st[20]:02x}{st[21]:02x}")
    print(f"  22    notification: {st[22]:#04x}")
    print(f"  23    expansion bytes: {st[23]}")
    print(f"  24    tape color: {TAPE_COLOR.get(st[24], hex(st[24]))}")
    print(f"  25    text color: {TEXT_COLOR.get(st[25], hex(st[25]))}")
    print(f"  26-29 hardware settings: {st[26:30].hex(' ')}")
    print(f"  30-31 reserved: {st[30]:#04x} {st[31]:#04x}")


def edges(step: int = 16) -> Image.Image:
    """Head-edge test: one-dot lines stepping across both ends of the head.

    Printed from head dot 0, step k (0-9, left to right) is dot 8 + k at the top
    and dot 90 + k at the bottom. Ticks mark each step, longer at 0, 5 and 10.
    The first top step and last bottom step on the tape give the printable dots.
    """
    w = step * 10 + 8
    im = Image.new("L", (w, HEAD_PX), 255)
    d = ImageDraw.Draw(im)
    for k in range(10):
        x = k * step
        d.line([(x, 8 + k), (x + step - 3, 8 + k)], fill=0)
        d.line([(x, 90 + k), (x + step - 3, 90 + k)], fill=0)
        d.line([(x, 40 if k % 5 == 0 else 52), (x, 71)], fill=0)
    d.line([(10 * step, 40), (10 * step, 71)], fill=0)
    return im


def calib(height: int, length_mm: float = 50) -> Image.Image:
    """Edge lines, a 5 mm ruler, and a full-height start bar."""
    w = round(length_mm / 25.4 * DPI)
    im = Image.new("L", (w, height), 255)
    d = ImageDraw.Draw(im)
    d.line([(0, 0), (w - 1, 0)], fill=0)
    d.line([(0, height - 1), (w - 1, height - 1)], fill=0)
    d.rectangle([0, 0, 3, height - 1], fill=0)
    for mm in range(0, int(length_mm) + 1, 5):
        x = min(round(mm / 25.4 * DPI), w - 1)
        y0 = height // 3 if mm % 10 == 0 else height // 2
        d.line([(x, y0), (x, height - 1)], fill=0)
    font = ImageFont.truetype(FONT, max(10, height // 4))
    d.text((8, 3), f"{height}px", font=font, fill=0)
    return im


def numbered(n: int, height: int, length_mm: float) -> Image.Image:
    """A framed label with a large number, so chained labels can be told apart."""
    w = round(length_mm / 25.4 * DPI)
    im = Image.new("L", (w, height), 255)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, w - 1, height - 1], outline=0)
    d.rectangle([0, 0, 3, height - 1], fill=0)
    font = ImageFont.truetype(FONT, round(height * 0.7))
    d.text((w / 2, height / 2), str(n), font=font, fill=0, anchor="mm")
    return im


def label(qr: str, l1: str, l2: str, height: int, module: int | None) -> Image.Image:
    import qrcode

    q = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M, border=4, box_size=1
    )
    q.add_data(qr)
    q.make(fit=True)
    matrix = q.get_matrix()  # includes the 4-module quiet zone
    n = len(matrix)
    module = module or height // n
    if module < 1:
        sys.exit(f"QR needs {n} modules incl. quiet zone; only {height} px available")
    side = n * module
    print(
        f"QR version {q.version}: {n} modules incl. quiet zone, {module} px/module "
        f"= {module / DPI * 25.4:.2f} mm, {side} px of {height}"
    )
    font = ImageFont.truetype(FONT, round(height * 0.38))
    tw = max(font.getlength(l1), font.getlength(l2))
    im = Image.new("L", (side + int(tw) + module * 2, height), 255)
    top = (height - side) // 2
    for r, row in enumerate(matrix):
        for c, v in enumerate(row):
            if v:
                im.paste(
                    0,
                    (
                        c * module,
                        top + r * module,
                        (c + 1) * module,
                        top + (r + 1) * module,
                    ),
                )
    d = ImageDraw.Draw(im)
    x = side + module
    d.text((x, height * 0.25), l1, font=font, fill=0, anchor="lm")
    d.text((x, height * 0.75), l2, font=font, fill=0, anchor="lm")
    return im


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    rp = sub.add_parser("replay")
    rp.add_argument("prn")
    c = sub.add_parser("calib")
    ed = sub.add_parser("edges", help="print the head-edge test from dot 0")
    ed.add_argument("--png", help="save the image instead of printing")
    lb = sub.add_parser("label")
    lb.add_argument("qr")
    lb.add_argument("l1")
    lb.add_argument("l2")
    lb.add_argument("--module", type=int)
    im_p = sub.add_parser("image")
    im_p.add_argument("image")
    im_p.add_argument(
        "--top", type=int, help="first head dot of the image; default centred"
    )
    im_p.add_argument("--rate", type=float, help="pace the job at this many bytes/s")
    im_p.add_argument(
        "--burst", type=int, default=2048, help="bytes sent before pacing"
    )
    im_p.add_argument(
        "--settle", type=float, default=0.6, help="seconds to wait before the job"
    )
    im_p.add_argument(
        "--marks", action="store_true", help="print cut marks (ESC i M 42)"
    )
    jb = sub.add_parser("job")
    jb.add_argument("image")
    jb.add_argument("--out", required=True)
    bp = sub.add_parser("batch", help="print numbered labels as one job")
    bp.add_argument("count", type=int)
    bp.add_argument("--length", type=float, default=20, help="label length, mm")
    bp.add_argument(
        "--mode", type=hexint, default=MODE, help="ESC i M byte (0x40: cut marks)"
    )
    bp.add_argument(
        "--advanced",
        type=hexint,
        default=ADVANCED,
        help="ESC i K byte (0x08: no chain printing)",
    )
    bp.add_argument(
        "--cut-each", type=int, help="send ESC i A N (refused by the PT-1950)"
    )
    bp.add_argument(
        "--once", action="store_true", help="control codes before the first label only"
    )
    bp.add_argument(
        "--separate", action="store_true", help="send each label as its own job"
    )
    bp.add_argument("--out", help="write the job to a file instead of printing")
    for p in (c, lb):
        p.add_argument("--png", help="save the image instead of printing")
        p.add_argument("--height", type=int, help="px; default from the loaded tape")
        p.add_argument(
            "--top", type=int, help="first head dot of the image; default centred"
        )
    a = ap.parse_args()

    if a.cmd == "status":
        describe(Printer().status())
        return
    if a.cmd == "job":
        job = encode_job([raster_lines(Image.open(a.image))])
        Path(a.out).write_bytes(job)
        print(f"wrote {a.out} ({len(job)} bytes)")
        return
    if a.cmd == "edges":
        im = edges()
        if a.png:
            im.save(a.png)
            print(f"wrote {a.png} ({im.width}x{im.height} px)")
            return
        pr = Printer()
        pr.ready()
        pr.print_job(encode_job([raster_lines(im, top=0)]))
        return
    if a.cmd == "batch":
        batch(a)
        return
    if a.cmd == "image":
        im = Image.open(a.image)
        pr = Printer()
        pr.ready()
        t0 = time.monotonic()
        job = encode_job([raster_lines(im, a.top)], mode=0x42 if a.marks else MODE)
        pr.print_job(job, settle=a.settle, rate=a.rate, burst=a.burst)
        print(
            f"sent {a.image} ({im.width}x{im.height} px) in {time.monotonic() - t0:.1f} s"
        )
        return
    if a.cmd == "replay":
        job = Path(a.prn).read_bytes()[PRN_HEADER:]
        pr = Printer()
        pr.ready()
        pr.print_job(job)
        print(f"sent {len(job)} bytes from {a.prn}")
        return

    pr = None if a.png and a.height else Printer()
    height = a.height
    if height is None:
        height = TAPE_PX.get(pr.ready()[10], 0)
    im = (
        calib(height) if a.cmd == "calib" else label(a.qr, a.l1, a.l2, height, a.module)
    )
    if a.png:
        im.save(a.png)
        print(
            f"wrote {a.png} ({im.width}x{im.height} px, {im.width / DPI * 25.4:.1f} mm long)"
        )
        return
    pr.print_job(encode_job([raster_lines(im, a.top)]))
    print(f"sent {im.width}x{im.height} px ({im.width / DPI * 25.4:.1f} mm long)")


def hexint(s: str) -> int:
    return int(s, 0)


def batch(a):
    """Numbered labels as one job, or as separate jobs with --separate."""
    pr = None if a.out else Printer()
    height = TAPE_PX[12] if pr is None else TAPE_PX.get(pr.ready()[10], 0)
    pages = [raster_lines(numbered(n, height, a.length)) for n in range(1, a.count + 1)]
    opts = {"mode": a.mode, "advanced": a.advanced, "cut_each": a.cut_each}
    if a.out:
        job = encode_job(pages, repeat_controls=not a.once, **opts)
        Path(a.out).write_bytes(job)
        print(f"wrote {a.out} ({len(job)} bytes, {len(pages)} labels)")
        return
    t0 = time.monotonic()
    if a.separate:
        for i, lines in enumerate(pages):
            if i:
                pr.ready()
            pr.print_job(encode_job([lines], **opts))
    else:
        job = encode_job(pages, repeat_controls=not a.once, **opts)
        pr.print_job(job, pages=len(pages))
    print(f"{len(pages)} labels in {time.monotonic() - t0:.1f} s")


if __name__ == "__main__":
    main()
