# Printers

A printer prints finished images: you draw the label (text, QR codes, layout) as a numpy image, and the printer prints it as it is ([ADR 0010](adr/0010-printers-print-images-layout-belongs-to-consumers.md)).

```python
import numpy as np

from educelab.devices.printers import CutMode, SimulatedPrinter

with SimulatedPrinter() as printer:
    media = printer.media()  # 12 mm tape, 64 dots across
    label = np.zeros((media.printable_height, 200), dtype=bool)
    label[20:44, 10:190] = True  # a black bar; True is ink
    printer.print([label], cut=CutMode.EACH)
```

## Images

A printer prints a batch of numpy images and returns once the printer says it's done.
Each image is one of the `ImageKind`s the printer lists in `capabilities.image_kinds`,
and every image in a batch is the same kind:

| Kind | Layout |
|---|---|
| `BILEVEL` | 2-D `bool`; `True` is ink |
| `GRAYSCALE` | 2-D `uint8`; 0 is black, 255 is no ink |
| `COLOR` | `uint8` of shape `(rows, columns, 3)`, RGB |

Rows run across the media and columns along it. Hold a label so the print reads left to
right: row 0 is at the top, and column 0 printed first. Row 0 is the top of the
printable area, not of the media, so an image shorter than `media().printable_height`
sits at the top. Read `media()` before laying out a label; it's read from the printer
each call, so it follows a swapped cassette, and it's `None` with nothing loaded.
`capabilities.resolution_dpi` converts millimetres to dots, across and along the media.

## Cutting

`cut` is `CutMode.EACH` (cut after every image) or `CutMode.END` (cut once, after the
last). A printer refuses a mode it doesn't list in `capabilities.cut_modes` rather than
approximate it, so the default `EACH` fails on a printer that can only cut at the end;
pass `cut` explicitly in code meant for any printer. How a printer achieves a mode, and
what it costs in media, is in its hardware doc.

## When a print fails

Everything is checked before anything is sent: a bad image or cut raises `TypeError` or
`ValueError` and prints nothing. If the printer fails partway, `PrintError.printed`
says how many images it confirmed. At least that many came out, so a batch can be
resumed from `images[error.printed:]`, at the risk of a duplicate where the printer
confirms only whole batches. A `DeviceTimeout` or `NotConnected` partway carries no
count: how much printed is unknown, so check the output before resuming.

## The lab's printers

| Printer | Class | Hardware notes |
|---|---|---|
| Brother PT-1950/1960 label printer | [`PTouchPrinter`](reference/printers.md#educelab.devices.printers.ptouch.PTouchPrinter), from `educelab.devices.printers.ptouch` | [Brother PT-1950/1960](hardware/pt-1950.md) |

The [API reference](reference/printers.md) has every method.
