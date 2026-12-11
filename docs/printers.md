# Printers

A printer is a device that prints labels. You draw the label (text, QR codes, layout) as a numpy image, and the printer prints it as it is ([ADR 0010](adr/0010-printers-print-images-layout-belongs-to-consumers.md)).

This example uses `SimulatedPrinter`, which behaves like a real printer without hardware. A [real printer](#supported-printers) opens the same way.

```python
import numpy as np

from educelab.devices.printers import CutMode, SimulatedPrinter

with SimulatedPrinter() as printer:
    media = printer.media()  # 12 mm tape, 64 dots across
    label = np.zeros((media.printable_height, 200), dtype=bool)
    label[20:44, 10:190] = True  # a black bar; True is ink
    printer.print([label], cut=CutMode.EACH)
```

`media()` describes what is loaded, and `print()` takes a list of images and a cut mode. Both are covered below.

## Images

`print()` takes a batch of numpy images and returns once the printer says it's done.
Each image is one of the `ImageKind`s the printer lists in `capabilities.image_kinds`,
and every image in a batch is the same kind:

| Kind | Layout |
|---|---|
| `BILEVEL` | 2-D `bool`; `True` is ink |
| `GRAYSCALE` | 2-D `uint8`; 0 is black, 255 is no ink |
| `COLOR` | `uint8` of shape `(rows, columns, 3)`, RGB |

Rows run across the media and columns along it: `shape[0]` is the height across the
media, up to `printable_height`, and `shape[1]` is the length along it. Hold a label so
the print reads left to right: row 0 is at the top, and column 0 prints first. Row 0 is the top of the
printable area, not of the media, so an image shorter than `media().printable_height`
sits at the top. Read `media()` before you lay out a label. It reads the printer
on each call, so it follows a swapped cassette, and it's `None` with nothing loaded.
`capabilities.resolution_dpi` converts millimetres to dots, across and along the media.

## Cutting

`cut` takes one of three modes:

| `cut` | Cuts | Cut marks |
|---|---|---|
| `CutMode.EACH` | after every image | no |
| `CutMode.END` | once, after the last image | no |
| `CutMode.MARKS` | once, after the last image | yes, to cut along by hand, at least between images (a printer may also mark before the first) |

A printer refuses a mode it doesn't list in `capabilities.cut_modes` rather than
approximate it, so the default `EACH` fails on a printer that can only cut at the end.
Pass `cut` explicitly in code meant for any printer. How a printer achieves a mode, and
what it costs in media, is in its hardware doc.

## When a print fails

The library checks everything before it sends anything: a bad image or cut raises `TypeError` or
`ValueError` and prints nothing. If the printer fails partway, `PrintError.printed`
says how many images it confirmed. At least that many came out, so a batch can be
resumed from `images[error.printed:]`, at the risk of a duplicate where the printer
confirms only whole batches. A `DeviceTimeout` or `NotConnected` partway carries no
count: how much printed is unknown, so check the output before resuming.

## Supported printers

| Printer | Class | Hardware notes |
|---|---|---|
| Brother PT-1950/1960 label printer | [`PTouchPrinter`](reference/printers.md#educelab.devices.printers.ptouch.PTouchPrinter) | [Brother PT-1950/1960](hardware/pt-1950/index.md) |

To learn how devices open, close and share threads, read [Basics](basics.md). The [API reference](reference/printers.md) has every method.
