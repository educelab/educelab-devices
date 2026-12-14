# Brother PT-1950/1960 label printer

The PT-1950/1960 is a thermal-transfer tape label printer for laminated TZe tape,
6–18 mm wide (per the printer's cover). The lab has one unit, labelled PT-1950/1960. We
are evaluating it for printing sample labels (a QR code and two lines of text) in-house.

The driver is `PTouchPrinter` in `educelab.devices.printers.ptouch`, a `Printer`
([Driver behavior](#driver-behavior)).

## Start here

**What to expect**

- Only 12 and 18 mm laminated tape are verified. 6 and 9 mm are assumed
  ([Geometry](#geometry)).
- 18 mm labels always have a blank border of about 1.1 mm along each edge, since the
  tape is wider than the head ([Geometry](#geometry)).
- The printer reports tape width and type, but not color or an open cover
  ([Status](protocol.md#status)).
- It cuts only at the end of a job, so a label that must come off on its own needs its
  own job ([Driver behavior](#driver-behavior)).
- Every bad job wastes tape. Check new job code against the decoder first
  ([Hazards](#hazards)).
- Windows isn't a supported platform ([Driver behavior](#driver-behavior)).

**What to do first**

1. Install the `[usb]` extra and libusb. On Linux, also install the udev rules
   ([Linux access](#linux-access)). Full steps: [Fedora](../../setup/fedora.md#ptouch),
   [Ubuntu](../../setup/ubuntu.md#ptouch).
2. Load 12 or 18 mm laminated tape. Run `el-devices ptouch list`, then `el-devices ptouch` to
   read the tape ([Manual check](#manual-check)).
3. Run `el-devices ptouch test` and check that both edge lines are on the tape.
4. If a message shows on the display, see [State and recovery](#state-and-recovery).

## Where the facts come from

We learned everything from [Transport](#transport) on with a prototype, `pt.py`, on the
lab's unit on macOS, 2026-12-03 and 2026-12-04. The driver replaced it. The prototype is
in the repository's history up to commit `d8d7293` (`docs/hardware/pt-1950/pt.py`). Facts
are marked as in [How sure we are](../README.md#how-sure-we-are).

## Identity

| | |
|---|---|
| Vendor | Brother |
| Model | PT-1950/1960 (label on the unit and the USB product string) |
| Unit | USB serial `A6G180619` |
| USB IDs | `04f9:2019` |
| USB strings | manufacturer `Brother`, product `PT-1950/1960` |
| IEEE 1284 ID | `MFG:Brother;CMD:PT-CBP;MDL:PT-1950/1960;CLS:PRINTER;` |
| Firmware | not reported over USB |
| Model code | status bytes 2–5 are `42 30 35 30` ("B050"): Brother code `B`, series `0`, model `5`, country `0` in Brother's layout ([Status](protocol.md#status)) |

All verified on the lab's unit. Brother sells the PT-1950 and PT-1960 as separate models.
This unit reports both names and one USB ID, so treat them as the same hardware until
another unit says otherwise (**assumed**).

## Hazards

- Every bad job uses tape: about 25 mm of leader plus the print. Check new job code
  against the decoder ([`pt-1950/decode_prn.py`](decode_prn.py)) before you print.
- The status request starts with a reset, so sending one while a job is printing may
  break that job (**assumed**). Brother's reference for the PT-E550W/P750W/P710BT, a
  different model, says not to send `ESC i S` (the status request) while printing.
- `ESC i A` (cut every n labels) is refused and wastes the job
  ([Several labels in one job](protocol.md#several-labels-in-one-job)).

## Manual check

`el-devices ptouch` checks a printer by hand. It needs the `[usb]` extra and libusb.

```bash
el-devices ptouch list                  # attached printers, by serial number
el-devices ptouch                       # the one attached printer and its tape
el-devices ptouch status --serial-number A6G180619
el-devices ptouch test                  # print a 50 mm calibration strip
el-devices ptouch edges                 # one-dot lines across both tape edges
```

`test` prints a line along each edge of the printable area, a 4-column bar where printing
starts, and a ruler with ticks every 5 mm (longer every 10 mm). It uses about 75 mm of
tape, with the leader. Check three things:

- Both edge lines are on the tape.
- The ticks are 5 mm apart.
- The bar is solid.

`edges` prints ten one-dot steps along each edge of the tape, on the head's own dots. It
places them so the table's first and last dots fall on step 5, or as near as the head
allows. It also prints which dots the steps are on and which steps to expect. Read it as
in [Geometry](#geometry). It uses about 50 mm of tape.

Dated runs are in [Hardware runs](#hardware-runs).

## Geometry

The head has 112 dots (15.8 mm). On **12 mm tape**, dots 13–96 print fully on the tape:
84 dots (11.9 mm). Dot 12 doesn't print. Dot 97 prints only partly, fading out along a
2 mm line. So the tape's edges lie at about dots 12.5 and 97.5. The tape is centred near
dot 55, not at the head's centre at 56 (**verified**, 2026-12-07, white tape, with
one-dot lines on dots 8–17 and 90–99). `el-devices ptouch edges` now prints that pattern.

We didn't look into why dot 97 fades. Tape wandering sideways, an uneven edge, or weak
printing at the end of the head could each explain it. An earlier strip of one-dot lines stepping across the tape gave
13–94 to about ±2 dots. P-touch Editor's 12 mm print area starts at about dot 14.

The driver uses all of dots 13–96 (84 dots, `TAPE_GEOMETRY`), so labels can print edge
to edge. Decide for each use whether a row at either edge may lose a few pixels to the
tape's wander.

- On the calibration strip at 83 dots (dots 13 and 95), the top line sat right on the
  tape's top edge. The bottom line left a noticeable gap to the bottom edge. The gap
  didn't drift along the strip (**verified**, 2026-12-07).
- A second edge test the same day, from `el-devices ptouch edges`, again put dot 13
  first. It printed dot 97 in full, where the first strip had printed it only partly.
- So the tape's edge sits about a dot differently from one job to the next, and dots
  13–96 landed on both (**verified**).

On **18 mm tape** all 112 dots (15.8 mm) print on the tape, with slightly more than 1 mm
of blank tape past dot 0 and past dot 111. So the head sits about centred on the tape
(**verified**, 2026-12-14, white tape, [18 mm tape](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/pt-1950/2026-12-14-18mm-tape.md)). The tape is wider than the
head, so the edge test can't find its edges. The driver uses the whole head
(`TAPE_GEOMETRY[18]`).

So 18 mm labels can't print edge to edge, with this driver or Brother's. Brother's driver
also sends 112-dot lines on 18 mm tape. Text stretched past its canvas in P-touch Editor
was clipped to a band 15.6–16.0 mm tall, starting about 1.1 mm from the top edge
(**verified**, 2026-12-14, [P-touch Editor on 6–18 mm tape](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/pt-1950/2026-12-14-ptouch-editor-18mm.md)). 180 dpi across the
tape is still **assumed**. The band agrees with it to about a dot, but only if the clip
falls exactly on the 112 dots.

6 and 9 mm tape are unmeasured. The driver's entries for them take their heights from
Brother's PT-P750W reference (another model), centred where 12 mm tape is. They are
marked unverified (**assumed**).

Each job starts with 25–27 mm of blank leader before the print. With `ESC i M 02` (the job's
mode byte, which sets cut marks and margins), the job ends about 2 mm after the print,
then cuts (**verified**, 2026-12-04, measured from photos). Margin bits in `ESC i M` lengthen
both ([Several labels in one job](protocol.md#several-labels-in-one-job)).

With `ESC i M 42`, the printer also prints two short dashes about 2 mm before each label:
cut marks ([Cut marks and copies](protocol.md#cut-marks-and-copies)). Jobs with `ESC i M 02` print
none (**verified**). Marks also appeared on early jobs without any `ESC i M`, so they are
probably the printer's default (**assumed**).

### QR codes

P-touch Editor's 0.42 in QR code (version 1, "ABC 123") on 12 mm tape used 3 dots
(0.42 mm) per module and a 2-module quiet zone, 75 dots in all (**verified**, decoded
from the capture).

On 12 mm tape, a phone reads version-1 codes (`EL-2026-000123`, error correction M)
printed at either of these sizes (**verified**, 2026-12-04):

- 3 dots per module with a 2-module quiet zone.
- 2 dots (0.28 mm) per module with a 4-module quiet zone.

The lab's own detector hasn't been tried.

## Linux access

Setup steps: [Fedora](../../setup/fedora.md#ptouch), [Ubuntu](../../setup/ubuntu.md#ptouch).
They install the package's udev rules (`el-devices setup install-rules`). The rules cover
`04f9:2019` only, not Brother's other devices.

The maintainer checked this on the lab's Fedora machine, 2026-12-07, with a hand-written
rule for `04f9:2019` (`MODE="0666"`, `TAG+="uaccess"`). The shipped rules are installed
now but not yet re-tested. An ordinary user ran `el-devices ptouch list`, `el-devices ptouch` and
`el-devices ptouch test`, and all three worked. They worked again with `usblp` loaded and
the printer replugged. Plugging the printer in didn't add a CUPS queue (`lpstat -v`)
(all **verified**).

We haven't run the shipped rule with the printer yet. We didn't try what happens without
a rule, so the udev rule paragraph below is **assumed**.

**udev rule.** Without one, only root can open the printer through libusb. An ordinary
user can't read its serial number either. The driver's error names this section. The
rules use `MODE="0666"`, so any user can open the printer, including over SSH and from
services. `TAG+="uaccess"` alone would allow only the user logged in at the machine.

**usblp.** Linux's `usblp` module binds printer-class interfaces, including this one. The
driver detaches it before claiming the interface, and with the udev rule that works
without root (**verified**, Fedora). The driver doesn't reattach `usblp` when it closes.
Replug the printer to give it back.

To keep `usblp` off the printer for good, add `blacklist usblp` to a file in
`/etc/modprobe.d/`. That stops every USB printer from using it.

**CUPS.** Fedora didn't add a queue for the printer when it was plugged in. If CUPS does
have one (added by hand, or by another distribution), CUPS can hold the interface, and
opening raises `DeviceBusy` (**assumed**). The setup guides say how to remove the queue.
Don't print from CUPS and the driver on the same machine.

## Driver behavior

How `PTouchPrinter` maps the protocol onto the `Printer` role. Its constants cite the
sections of this page they come from.

- **Capabilities.** 180 × 180 dpi (`DPI`, the head pitch across the tape and the line
  pitch along it), bilevel images only, and every cut mode. A `True` pixel is a black
  dot.
- **Media.** `media()` reads status ([Status](protocol.md#status)). The tape width picks a row of
  `TAPE_GEOMETRY`, which gives `printable_height`. The tape type gives `kind`
  (`TAPE_TYPES`). No cassette reports `None`. A width with no row in the table raises
  `PrintError`. `Media` has no color, because the printer reports none
  ([Status](protocol.md#status)).
- **Where an image lands.** Row 0 of an image prints on the width's `first_dot`, the top
  of the printable area, and rows run down the tape. Images shorter than the printable
  height leave the rest blank. Columns run along the tape, one raster line each.
- **Cuts.** The printer cuts only at the end of a job
  ([Several labels in one job](protocol.md#several-labels-in-one-job)).


    | Mode | Jobs sent | Leader ([Geometry](#geometry)) | Between labels | `ESC i M` |
    |---|---|---|---|---|
    | `EACH` | one per image | one per label | a cut | `02` |
    | `END` | one, with the controls repeated for each label | one | `0C`, a small gap | `02` |
    | `MARKS` | the same as `END` | one | `0C`, a small gap, and cut marks before each label, the first included (**verified**, 2026-12-09) | `42` (`CUT_MARKS`) |

    All three use `ESC i K 08`, so there is no chaining (`MODE`, `ADVANCED`).

- **Sending.** A thread reads the status endpoint while the job is written
  ([Sending a job](protocol.md#sending-a-job)). `print()` returns after one "printing completed" per
  label.

    - Each job's timeout is 15 s per label plus its length at 4 mm/s, half the measured
      speed (`JOB_TIMEOUT`, `PRINT_SPEED`).
    - An error message from the printer raises `PrintError`, with `printed` counting the
      labels already completed. Silence raises `DeviceTimeout`.
    - A two-label `CutMode.END` batch of 6.4 KB printed both labels, and both completions
      arrived, twice (**verified**, 2026-12-07).
    - The 4,916-byte jobs that once lost a completion were sent without the reader
      thread.
- **Before each job,** the driver reads status. It raises `PrintError` before sending
  anything if the printer reports an error, or if the tape width differs from the one the
  batch was checked against. It never requests status while a job runs, since the request
  starts with a reset ([Hazards](#hazards)).
- **Opening** picks the printer by USB serial number and refuses to guess when several are
  attached. It reads status. A latched communication error (`04` in byte 9) is read once
  more and clears ([Status](protocol.md#status)). Opening with no cassette succeeds. Any other
  printer error raises `PrintError` and releases the printer.
- **Edge test.** `print_across_head()` prints a 112-row image on the head's own dots,
  ignoring the printable area, for measuring a tape width (`el-devices ptouch edges`). It
  isn't part of the `Printer` role.
- **Closing** releases the interface. It doesn't reattach `usblp` on Linux
  ([Linux access](#linux-access)).
- **libusb.** pyusb looks for libusb itself. On macOS, if it finds none, the driver tries
  Homebrew's `/opt/homebrew/lib` and `/usr/local/lib` (`HOMEBREW_LIBUSB`), since ctypes
  doesn't search them. That fallback is untested on a Mac without libusb on the default
  path (**unknown**).
- **Windows** isn't supported. Brother's Windows driver holds the printer, so libusb can't
  open it without replacing that driver (**assumed**).

## Onboarding

Where each step of the [printer checklist](../onboarding/printers.md) stands, for the lab's
unit on laminated tape. Steps 2, 3 and 7 were repeated on 18 mm tape:

| Step | Status | Recorded in |
|---|---|---|
| 1. Identity and status | Done, 2026-12-04: tape in, no cassette, cover open (not reported), each read twice | [Identity](#identity), [Status](protocol.md#status) |
| 2. Media detection | Done for 12 mm white and clear tape, which read the same: width and type, no color. The driver's `media()` was run on white only. 18 mm white done, 2026-12-14. | [Status](protocol.md#status) |
| 3. Geometry | Done: 12 mm, 2026-12-07, dots 13–96. 18 mm, 2026-12-14, dots 0–111. Both verified in `TAPE_GEOMETRY` | [Geometry](#geometry) |
| 4. Resolution | Done, 2026-12-07: the calibration strip's ticks matched a steel rule to well under 1 mm along the strip, so 180 dpi along the tape holds | [Manual check](#manual-check) |
| 5. Cutting and leader | Done: prototype 2026-12-04, the driver's `EACH` and `END` 2026-12-07, `MARKS` 2026-12-09 | [Several labels in one job](protocol.md#several-labels-in-one-job), [Geometry](#geometry) |
| 6. Large jobs | Done, 2026-12-07: 6.4 KB as one image and as a two-label batch | [Driver behavior](#driver-behavior) |
| 7. Hardware tests | Done: 12 mm, 2026-12-09, and 18 mm, 2026-12-14. 27 passed, 2 skipped on each | [Hardware runs](#hardware-runs) |

Left for other widths: steps 2, 3 and 7 for 6 and 9 mm, when the lab has those
cassettes. Steps 4–6 don't depend on the tape width.

## State and recovery

| Symptom | Cause | Recovery |
|---|---|---|
| INTERFACE ERROR on the display | A command or line the printer can't parse, or a job left unfinished for 10.4 s ([Status](protocol.md#status)) | Read status twice to clear the latched flag (verified). After an unfinished job, the next job printed and cleared the message (verified once, 2026-12-07). Whether a key press clears it is untested |
| INTERFACE RECEIVING for a few seconds | The driver is ending an unfinished job with NULs ([Status](protocol.md#status)) | None. It clears by itself (verified, 2026-12-07) |
| INTERFACE WAITING on the display | The job didn't end (no `1A`) | Send `1A` (verified); resetting and resending is untested |
| Status byte 9 = `04` | Usually a broken or unfinished job ([Status](protocol.md#status)) | Read status again. It clears after one read (verified) |
| Nothing prints, no message | The job was sent without reading status ([Sending a job](protocol.md#sending-a-job)) | Resend, and read status while you send (verified, 2026-12-04) |

Causes are **verified** unless a row says otherwise.

## Transport

The printer uses the USB printer class (interface class 7, subclass 1, protocol 2). It has
bulk OUT endpoint `0x02` (64-byte packets) and bulk IN `0x81` (16-byte packets).

The prototype talks to it directly through pyusb and libusb, with no printer driver or
CUPS queue. This is **verified** on macOS, where no kernel driver claims the interface,
and on Fedora with a udev rule. That Linux needs the rule for non-root access is
**assumed**, from ptouch-print's documentation ([Linux access](#linux-access)).

The printer applies flow control, so writes block while it is busy. Brother's software
wrote a 25.8 KB job in four writes of about 6.4 KB, about 0.3 s each, roughly 21 KB/s
(**verified**, [USB capture](protocol.md#capture-provenance)).

One status request, sent while the printer was waiting in the middle of a job, timed out
after 5 s (**verified**). Use generous write timeouts.

## Protocol

The status replies, job format and sending rules are in
[PT-1950/1960 protocol](protocol.md), with Brother's references and the captures
they were decoded from.

## Hardware runs

Each run is in its own file in
[`docs/evidence/pt-1950/`](https://github.com/educelab/educelab-devices/tree/main/docs/evidence/pt-1950),
in date order:

- [2026-12-04: the prototype](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/pt-1950/2026-12-04-prototype.md): Brother's label replayed and
    the prototype's own jobs.
- [2026-12-07: the driver](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/pt-1950/2026-12-07-driver.md): `el-devices ptouch` and its test
    label.
- [2026-12-07: hardware tests](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/pt-1950/2026-12-07-hardware-tests.md): 26 passed, 2 skipped.
- [2026-12-09: hardware tests with cut marks](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/pt-1950/2026-12-09-hardware-tests-cut-marks.md):
    27 passed, 2 skipped.
- [2026-12-14: 18 mm tape](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/pt-1950/2026-12-14-18mm-tape.md): media, edge test, calibration strip and hardware
    tests on the first 18 mm cassette.
- [2026-12-14: P-touch Editor on 6–18 mm tape](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/pt-1950/2026-12-14-ptouch-editor-18mm.md): Brother's captures on four widths,
    and where its driver clips on 18 mm.
