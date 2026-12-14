# 2026-12-14: P-touch Editor on 6–18 mm tape

Whether Brother's own driver sends anything different for wider tape, and where it
clips on 18 mm. This followed the [18 mm tape](2026-12-14-18mm-tape.md) run, which
tested only our driver.

## Setup

- P-touch Editor on Windows, Brother driver for the PT-1950 (`PT19r.dll`).
- Captures: the 309.9 mm `--ABC…XYZabc…xyz0123456789--` label printed to `FILE:` once
  for each of 6, 9, 12 and 18 mm tape. The files (`long-label-<width>mm.prn`) are kept
  by the maintainer, not in the repository.
- Clipping print: the same label printed directly to unit `A6G180619` on 18 mm white
  laminated tape, with the text stretched taller than P-touch Editor's canvas.
- Decoded with [`decode_prn.py`](../../hardware/pt-1950/decode_prn.py).

## Captures

All four files send the same commands: `ESC i M 02`, `ESC i K 08`, `M 02`, then 2,169
raster lines and `0C`. There's no width or print-information command at any width.
Every line unpacks to 14 bytes (112 dots), on 18 mm as on 6 mm.

The 58-byte file header is the only part that changes:

| Width | Byte 8 | Last bytes (width, type) |
|---|---|---|
| 6 mm | `01` | `06 01` |
| 9 mm | `02` | `09 01` |
| 12 mm | `03` | `0c 01` |
| 18 mm | `04` | `12 01` |

What byte 8 means is unknown. It counts up in the order the files were made, which was
also width order.

P-touch Editor sized the text to each width and centred the capitals at about dot 55.5
on all four:

| Width | Capitals (dots) | With descenders (dots) |
|---|---|---|
| 6 mm | 46–65 | 46–71 |
| 9 mm | 40–71 | 40–80 |
| 12 mm | 32–78 | 32–89 |
| 18 mm | 19–91 | 19–111 |

The text's extent doesn't mark P-touch Editor's print area, since the text is sized with
a margin.

## Clipping print

Measured from a photo with a steel rule beside the strip (about 25.4 px/mm, each letter
against the tape edges next to it):

- Along the tape, the letters fall where the 18 mm capture puts them, to within about
  1.5 %, since the label's length is fixed.
- Across the tape, C, D, E, F, G, H, I and J stop 1.10–1.18 mm from the top edge. C, E and
  F have flat tops 99–112 px wide, so the text was clipped there.
- At the bottom they stop 0.9–1.26 mm from the edge, a looser spread, partly because the
  edge detection varies by about ±0.1 mm.
- The inked band is 15.6–16.0 mm tall. 112 dots at 180 dpi is 15.8 mm.

So Brother's driver clips to the same 112 dots our driver uses. The clip falls about
1.1 mm inside each edge, where the edge strip put dots 0 and 111.
