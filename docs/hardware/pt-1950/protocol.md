# Brother PT-1950/1960 protocol

The USB raster protocol the PT-1950/1960 speaks: status, the job format, and how jobs are
sent. What is known about the printer itself, and what the driver does, is in
[the PT-1950/1960 page](index.md).

Brother's Windows driver produced the working job format, which we captured
([Capture provenance](#capture-provenance)). The prototype reproduces it, and labels
print and cut correctly (**verified**, 2026-12-04).

Brother publishes no command reference for the PT-1950/1960. Command and byte meanings
cited from a Brother reference come from manuals for **other models** (the
PT-E550W/P750W/P710BT and the PT-P900). They are **assumed** for this printer until tested
on it, and some have turned out different ([Brother's references](#brothers-references)).

## Status

To read status, send `ESC @` (initialize), then `ESC i S`, as Brother's software does.
The printer answers with 32 bytes starting `80 20`. P-touch Editor sends nothing else to
learn about the printer or its media (**verified**, [USB capture](#usb-capture)).

With nothing queued, the printer answers a read at once with an empty packet instead of
timing out. So poll. The reply came after four empty packets, about 4 ms (**verified**,
2026-12-07). The driver sleeps 5 ms between empty packets (`EMPTY_POLL`).

If a half-received job may be pending, send 100 NUL bytes before `ESC @`. The printer
then finishes reading the job as data. The driver does this only when a status request
gets no reply, and then asks once more (`INVALIDATE`).

Unfinished jobs behave in two ways. The test sent a job's controls and 5 bytes of a
15-byte raster line, then stopped (**verified**, 2026-12-07, three runs of each, nothing
printed):

- **Left alone,** the printer gives up after 10.3–10.4 s. It sends an error message
    (status type `02`, byte 9 = `04`) and shows INTERFACE ERROR. It shows nothing before
    that.

    - The driver then opens normally. The next job printed with no key pressed and cleared
        the message (seen once).
- **Opened at once,** the printer ignores the first status request and reads it as raster
    data. The retry with NULs gets an answer straight away, 2.1 s after opening began. That
    is well before the printer's own 10.4 s, so the NULs are what end the job.

    - The display shows INTERFACE RECEIVING for about 5 s, starting about a second after
        the retry. It then clears with no error.

| Byte | Meaning | Seen |
|---|---|---|
| 2–5 | Brother code, series, model, country | `42 30 35 30` always |
| 8 | Error information 1 | `00` with tape loaded; `01` (no media) with no cassette |
| 9 | Error information 2 | `04` (communication error) after every job the printer didn't parse, after a refused `ESC i A`, and sometimes after a good job |
| 10 | Tape width, mm | `0c` with 12 mm tape, white or clear; `00` with no cassette |
| 11 | Tape type | `01` with laminated TZe; `00` with no cassette |
| 15 | Mode | the last job's `ESC i M` value, once a job has started |
| 18 | Status type | `00` reply to `ESC i S`, `01` printing completed, `02` error, `06` phase change |
| 19 | Phase | `00` receiving, `01` printing |
| 20–21 | Phase number | always `00 00` |
| 22 | Notification | always `00` |
| 24, 25 | Tape color, text color | always `00`, with white and with clear tape |

Every other byte read `00` (**verified**, 2026-12-04). Tape width and type matched the
loaded cassette. The status types match the order the printer sends them during a job
([Sending a job](#sending-a-job)).

Byte meanings come from Brother's raster references for the PT-E550W/P750W/P710BT and the
PT-P900 ([Brother's references](#brothers-references)). Those references name `04` in byte
9 only for the P900 (**assumed** here).

What the status says about the media (**verified**, 2026-12-04):

- **Width and type only.** Tape and text color read `00` with both white and clear 12 mm
  tape, so this printer doesn't report color.
- **No cassette is an error, not an empty reply.** The reply to `ESC i S` has status type
  `02`, byte 8 `01` and width and type `00`, on every read. It doesn't latch.
- **An open cover isn't reported**, with or without a cassette. The reply is the same as
  with the cover closed. What a job does with the cover open is **unknown**.

**A status request can read a queued message instead of its reply** (**verified**, three
times on 2026-12-04). The printer's last message of a job (phase change back to
receiving) may still be waiting when you send the next status request. The first read
returns that message. The real reply arrives later, mixed in with the next job's
messages. Drain the status endpoint before you request status, and check byte 18 of the
reply.

**Error flags latch until read** (**verified**). Byte 9 reports `04` on the first status
read after a broken job and `00` on the next, with nothing cleared on the printer. Read
status twice before you decide the printer is in error.

The same `04` also appeared once after a job that printed and cut correctly (2026-12-04),
so it doesn't always mean the job failed. We sent those jobs without reading the
printer's status messages, which Brother's software always reads. The unread messages may
be what set it (**assumed**).

## Job format

```
ESC i M 02            0x02 is always set by Brother's driver; add 0x40 for cut marks
ESC i K 08            no chaining: cut after this label
M 02                  PackBits compression on
G nL nH <data>        one raster line: n bytes of PackBits that unpack to 14 bytes
Z                     one blank raster line
...
1A                    print, feed, cut, and end the job
```

A job of several labels repeats everything from `ESC i M` for each label. Each label but
the last ends with `0C` ([Several labels in one job](#several-labels-in-one-job)).

- **112-dot lines** (**verified**). Every line unpacks to exactly 14 bytes, on 6, 9, 12
  and 18 mm tape alike. No command in the job carries the tape width. Byte 0's most
  significant bit is dot 0. Read the label so that printing starts on the left, and dot 0
  is at the top.
- **180 dpi along the tape** (**verified**: 5 mm ticks measured 4.97 mm). One raster line
  is 1/180 in.
- **PackBits lines are what's verified.** The prototype's encoder groups runs differently
  from Brother's, and both print identically (**verified**).
- **Uncompressed lines** printed scrambled. Those tests didn't read status (see
  [What doesn't work](#what-doesnt-work)), so whether the printer accepts them is
  **unknown**.
- **`1A` ends the job; `0C` ends a label within it** (**verified**). In the `.prn` capture files (see [Capture provenance](#capture-provenance)),
  Brother's driver ends each page with `0C`. Its port software sends `1A` in that place
  (**verified**, USB capture).
- Sent with `0C` and nothing after it, a label prints but doesn't cut. The display shows
  INTERFACE PRINTING, then INTERFACE WAITING. Sending `1A` afterwards cuts it.
- `ESC i R 01` and `ESC i a 01` (raster mode) are not needed. Brother's driver sends
  neither (**verified**). Whether `ESC i R 01` is harmful is **unknown**.

## Cut marks and copies

P-touch Editor's "cut marks" option toggles bit `0x40` of `ESC i M`: `ESC i M 42` with
marks, `ESC i M 02` without. Nothing else in the job changes (**verified** from captures).
The marks are two short dashes printed about 2 mm before the label.

The printer cuts either way (**verified**, 2026-12-04, with `42` and `02`). So the
prototype sends `02` unless you ask for marks (`--marks`).

Printing two copies changes only byte 12 of the spool header (`01` to `02`). The job
itself is identical, so Brother's port software sends it once per copy (**assumed**).

## Several labels in one job

We tested this on 2026-12-04 with `pt.py batch`: two numbered labels per job on 12 mm
white tape, following Brother's raster reference for the PT-E550W/P750W/P710BT
([Brother's references](#brothers-references)). We measured lengths from photos, to about
±1 mm. All **verified** unless marked.

**Labels in one job print on one strip.** Each label after the first is preceded by its
own `ESC i M`, `ESC i K` and `M 02`. Every label but the last ends in `0C`.

- The printer feeds the leader once, leaves about 4 mm between labels, and cuts once after
  the last.
- It sends one "printing completed" per label, with a phase change back to receiving and
  forward to printing between them.
- Sending the controls before the first label only is untested.

**No command found cuts between labels in a job.**

- `ESC i A 1` ("cut every 1 label" on the P750W) is refused. Nothing prints, the display
  shows an error, and the printer sends an error message with `04` in byte 9.
- `ESC i M 0x40` prints cut marks before each label, as P-touch Editor's option says, and
  doesn't cut. On the P750W the same bit is auto cut.
- `ESC i M` bits `0x01`, `0x04`, `0x08`, `0x10` and `0x20`, and `ESC i K` bits `0x01`,
  `0x02`, `0x04` and `0x10`, neither cut nor half cut. On the P750W, `ESC i K 0x04` is
  half cut and `0x10` is special tape (no cutting).
- Untested: `ESC i M 0x80` and `ESC i K` `0x20`, `0x40` and `0x80`. On the P750W these are
  mirror printing, unused, high resolution and no buffer clearing.

P-touch Editor's two-copy capture is the same job as its one-copy capture
([Cut marks and copies](#cut-marks-and-copies)). That fits a printer that cuts only at
the end of a job (**assumed**). So a label that must come off on its own needs a job of
its own, with its own leader.

**`ESC i M` bits `0x04`, `0x08` and `0x10` set the margins.**

- With `ESC i M 02`, the printer leaves about 2 mm before and after each label (4 mm
  between labels, 2 mm after the last).
- Adding `0x04` or `0x08` makes that about 4 mm (8 mm between).
- Adding `0x10` makes it about 12 mm (24 mm between, 11 mm after, and a leader 10 mm
  longer).
- Bits `0x01` and `0x20` change nothing visible. Combinations are untested.

**Chain printing joins jobs.** With `ESC i K 00` (no `0x08`), the job's last label is
neither fed nor cut. The next job's first label printed about 4 mm after it, with no
leader. That job's cut separated the two jobs' labels as one strip.

**Status after a chained or long job is irregular** (**unknown** cause). Two jobs, one
chained and one with `ESC i K 18`, sent only one "printing completed" for two labels,
plus a phase change with `04` in byte 9. Both printed in full.

Both jobs were 4,916 bytes, the only jobs over about 4 KB in that test. We sent both whole before
reading status, and both began with a status request that read a queued message
([Status](#status)). Either may be the cause. Chaining alone is not, since the other job
was not chained.

## Sending a job

Brother's software does this for each label (**verified**, USB capture, 2026-12-04):

1. Send `ESC @` and `ESC i S`, and read the status reply.
2. Wait about 0.55 s.
3. Send the whole job at once. The printer's flow control sets the pace. A 25.8 KB, 310 mm
   job took 1.2 s to send and about 36 s to print, so the printer holds at least that
   much.
4. Keep reading the status endpoint. The printer sends three messages:

    - A phase change to printing (byte 18 `06`, byte 19 `01`), as soon as the job has
      arrived.
    - "Printing completed" (`01`), when the label is done.
    - A phase change back to receiving (`06`, `00`).

The prototype does the same and waits for "printing completed". A 5.1 KB label printed in
full that way, with the printer reporting completion 11 s after we sent the job
(**verified**, 2026-12-04).

A job over about 4 KB is refused if you send it without the wait and without reading the
status messages. Nothing prints, the display stays on its normal view, and the next
status read shows `04` in byte 9 (**verified**, 2026-12-04):

| Job | Lines (length) | Bytes | Sent | Result |
|---|---|---|---|---|
| QR test label, left half | 305 (43 mm) | 3,656 | at once, no wait | printed |
| QR test label, right half | 160 (23 mm) | 1,485 | at once, no wait | printed |
| Ruler, mostly blank lines | 465 (66 mm) | 696 | at once, no wait | printed |
| QR test label, whole | 465 (66 mm) | 5,127 | at once, no wait | refused |
| QR test label, whole | 465 (66 mm) | 5,127 | 2 KB, then 1 KB/s | printed |
| QR test label, whole | 465 (66 mm) | 5,127 | as Brother does | printed |
| QR test label, whole | 465 (66 mm) | 5,127 | as Brother does, no wait | printed |
| QR test label, whole | 465 (66 mm) | 5,229 | 100 NULs + `ESC @` first, no wait, status read | printed |

**Read the status endpoint while the printer takes a job.** Neither the wait nor the NUL
preamble matters. A job over about 4 KB goes through only when the host reads the
printer's status messages (**verified**, 2026-12-04). Presumably the printer stalls once
it can't queue the phase-change message (**assumed**). Pacing (`--rate`) also got a job
through without the read. Why is **unknown**.

## What doesn't work

These failures came from the first day's tests (2026-12-03). We sent every one without the
wait or the status reads, and each was over 4 KB. So some may have been refused for that
([Sending a job](#sending-a-job)) rather than for a bad format. Re-test before you rule a
format out.

- **ptouch-print / ptouch-rs** (112 dots, PackBits) have the right line format. Their
  sequence (`M 02`, `ESC i R 01`, each line as a single 14-byte literal run, `1A`)
  printed nothing, as a refused job does. It was 354 lines (about 6.4 KB), sent without
  reading status. It may only have been refused for that (**unknown**).
- **CUPS ptouch-driver** (model file `Brother-PT-1950.xml`, marked unverified) sends
  16-byte lines and the legacy `ESC i R 01`. 16-byte lines print scrambled, as do 12- and
  20-byte lines.
- A job containing `ESC i M 40`, `ESC i K 08` and `ESC i d` (margin) raised INTERFACE
  ERROR. The first two work on their own, so `ESC i d` is probably not supported
  (**assumed**).
- Raster rows sent without the `G` header raised INTERFACE ERROR.

A job the printer can't finish leaves data behind. The next job's strip then carried
pieces of the earlier pattern (**verified**). Start every job with the reset.

## Brother's references

Brother publishes raster command references for other PT models, not for the
PT-1950/1960. Byte and bit meanings on this page that aren't marked verified come from
these:

- *Software Developer's Manual: Raster Command Reference*, PT-E550W/P750W/P710BT,
  version 1.02:
  <https://download.brother.com/welcome/docp100064/cv_pte550wp750wp710bt_eng_raster_102.pdf>
- The same for the PT-P900/P900W/P950NW, version 1.02:
  <https://download.brother.com/welcome/docp100407/cv_ptp900_eng_raster_102.pdf>

Where this printer differs: `ESC i M 0x40` prints cut marks rather than auto cutting,
`ESC i A` is refused, and tape color and cover open aren't reported.

## Capture provenance

The captures aren't kept in the repository. To make new ones, print to `FILE:` from
P-touch Editor. `decode_prn.py` lists a capture's commands and renders its raster as a
PNG.

| | |
|---|---|
| Source | P-touch Editor on Windows, Brother driver for the PT-1950, printer port set to `FILE:` |
| Files | "ABC 123" text; a QR code of "ABC 123", 0.42 in square, 0.25 in from the left, 0.03 in from the top (both 2026-12-03); 309.9 mm of `--ABC…XYZabc…xyz0123456789--`, one and two copies, with and without cut marks (2026-12-04); the same long label once for each of 6, 9, 12 and 18 mm (2026-12-14) |
| Tape | 12 mm, set by hand (printer not connected), except the 2026-12-14 files |

The long-label files differ only in `ESC i M` and the copies byte of the header
([Cut marks and copies](#cut-marks-and-copies)).

Each file starts with a 58-byte Brother header that isn't sent to the printer. It holds a
32-bit header length (58), the 32-bit file length, the copy count at byte 12, the driver
name `PT19r.dll` in UTF-16, and tape width (`0c` for 12 mm, `12` for 18 mm) and type
(`01`) in its last bytes. Byte 8 differed between the 2026-12-14 files, and its meaning is
unknown. The printer commands follow, starting at `ESC i M`. The 2026-12-14 files are
compared in
[P-touch Editor on 6–18 mm tape](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/pt-1950/2026-12-14-ptouch-editor-18mm.md).

## USB capture

| | |
|---|---|
| Source | USBPcap through Wireshark on Windows, 2026-12-04; P-touch Editor printing to the connected printer |
| Jobs | A 2.9 KB short label, then the 309.9 mm label with cut marks (25.8 KB) |

Timeline of the long label, from its status request:

| Time (s) | Direction | What |
|---|---|---|
| 0.000 | out | `ESC @`, `ESC i S` |
| 0.005 | in | status reply (byte 18 `00`) |
| 0.555 | out | the job: four writes of about 6.4 KB taking about 0.3 s each, then 49 bytes |
| 1.736 | out | last write done |
| 1.767 | in | phase change to printing (`06 01`) |
| 37.782 | in | printing completed (`01 01`), then phase change to receiving (`06 00`) |

The short label followed the same pattern. The long job's bytes match its `FILE:` capture
after the 58-byte header, except that the final `0C` is `1A`.
