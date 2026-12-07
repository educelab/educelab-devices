"""Decode a Brother PT .prn capture or a raw job (the bytes sent to the printer): list commands, unpack
raster lines, render a PNG."""

import sys
from pathlib import Path

from PIL import Image


def packbits(data: bytes) -> bytes:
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


def main(path: str, png: str):
    buf = Path(path).read_bytes()
    hdr = 0 if buf[0] == 0x1B else int.from_bytes(buf[0:4], "little")
    print(
        f"header {hdr} bytes, total field {int.from_bytes(buf[4:8], 'little')}, file {len(buf)}"
    )
    print("header:", buf[:hdr].hex(" "))
    i, lines, cmds = hdr, [], []
    compress = False
    while i < len(buf):
        b = buf[i]
        if b == 0x1B:
            cmds.append(buf[i : i + 4].hex(" "))
            i += 4
        elif b == 0x4D:
            compress = buf[i + 1] == 2
            cmds.append(f"M {buf[i + 1]:02x}")
            i += 2
        elif b == 0x47:
            n = buf[i + 1] | buf[i + 2] << 8
            payload = buf[i + 3 : i + 3 + n]
            lines.append(packbits(payload) if compress else payload)
            i += 3 + n
        elif b == 0x5A:
            lines.append(b"")
            i += 1
        elif b == 0x0C:
            cmds.append(f"page end after line {len(lines)}")
            i += 1
        else:
            cmds.append(f"end {b:02x}" if i == len(buf) - 1 else f"?? {b:02x} at {i}")
            i += 1
    widths = sorted({len(x) for x in lines if x})
    print("commands:", cmds)
    print(
        f"{len(lines)} lines; decoded widths {widths}; blank {sum(1 for x in lines if not x)}"
    )
    w = max(widths) * 8
    im = Image.new("L", (len(lines), w), 255)
    px = im.load()
    for x, line in enumerate(lines):
        for byte_i, v in enumerate(line):
            for bit in range(8):
                if v & (0x80 >> bit):
                    px[x, byte_i * 8 + bit] = 0  # first byte at the top, MSB first
    im.save(png)
    rows = [y for y in range(w) if any(px[x, y] == 0 for x in range(len(lines)))]
    print(f"inked rows {rows[0]}..{rows[-1]} of {w}" if rows else "no ink")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
