"""Brother PT-1950/1960 label printer over raw USB.

The protocol was worked out from Brother's own jobs and test prints; see
docs/hardware/pt-1950.md, which every constant here links to.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from educelab.devices.printers.base import CutMode

__all__ = ["TAPE_GEOMETRY", "TapeGeometry", "encode_jobs", "packbits", "raster_lines"]

VENDOR_ID, PRODUCT_ID = 0x04F9, 0x2019
HEAD_DOTS = 112  # pt-1950.md, Job format: 14-byte raster lines
LINE_BYTES = HEAD_DOTS // 8
DPI = 180.0  # along the tape, pt-1950.md, Job format; across, the head pitch

# pt-1950.md, Job format: what Brother's driver sends. ESC i M 02 without cut
# marks (0x40); ESC i K 08 so the last label is fed and cut, not chained.
MODE = 0x02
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


# pt-1950.md, Geometry. 12 mm tape covers dots 13-94 to about +/-2 dots; one dot
# is kept back at each end. The other widths use the print heights in Brother's
# PT-P750W reference (another model), centred where 12 mm is.
TAPE_GEOMETRY = {
    6: TapeGeometry(first_dot=38, dots=32, verified=False),
    9: TapeGeometry(first_dot=29, dots=50, verified=False),
    12: TapeGeometry(first_dot=14, dots=80, verified=True),
    18: TapeGeometry(first_dot=0, dots=112, verified=False),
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


def _label(image: np.ndarray, first_dot: int, end: bytes) -> bytes:
    out = bytearray(b"\x1biM" + bytes([MODE]))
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

    The printer cuts only at the end of a job (pt-1950.md, Several labels in one
    job), so `CutMode.EACH` makes one job per image and `CutMode.END` one job
    of every image, which repeats the controls for each label and ends all but
    the last with ``0C``.
    """
    if cut is CutMode.EACH:
        return [(_label(image, first_dot, JOB_END), 1) for image in images]
    pages = [
        _label(image, first_dot, JOB_END if i == len(images) - 1 else PAGE_END)
        for i, image in enumerate(images)
    ]
    return [(b"".join(pages), len(pages))]
