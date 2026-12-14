# Onboarding a printer model or media size

Run this checklist for every new printer model, and for each new media size on a known
model (a new tape width), before a consumer relies on it. Work through the steps in
order. When a model has several widths, steps 4 to 6 don't depend on the width. Repeat
steps 2, 3 and 7 for each width (the PT-1950/1960 page lists them that way).

## Before you start

- **Know where results go.** Each step ends in something you record in the model's doc,
  `docs/hardware/<model>.md` (listed in [the printers index](../printers/index.md)). Mark each
  fact **verified**, **assumed** or **unknown** as the README describes, with the unit,
  media and date. If you can't run a step, record it as **unknown**, with what would
  settle it.
- **Treat other models' manuals as hints.** Command references a vendor publishes for
  *other* models are a starting point, not evidence. Say which model a cited meaning
  comes from, and mark it **assumed** until a step here verifies it on this one. The
  PT-1950/1960 differed from Brother's PT-P750W reference in `ESC i M 0x40`, `ESC i A`
  and the status bytes ([Brother PT-1950/1960](../pt-1950/index.md)).
- **Expect to use media.** Every print uses media, and a tape printer feeds a leader
  before each job. Check new job code against a decoder before printing it (for
  Brother PT printers, [`pt-1950/decode_prn.py`](../pt-1950/decode_prn.py)), and keep the
  strips in order.

## Steps

1. **Identity and status.** Read the USB IDs, strings and serial number, and the
   printer's status with the media loaded, with none, and with the cover open. Done
   when the doc has the identity table, every status byte that changes is named with
   what changed it, and the conditions the printer doesn't report are listed. Read
   status twice for each, so a latched flag isn't taken for a condition.
2. **Media detection.** Load each media you have. Done when the doc says which status
   bytes describe the media (width, type, color, length) and which read nothing, and
   the driver's `media()` reports each one as loaded.
3. **Geometry per media width.** Print an edge test on the head's own dots (for the
   PT-1950/1960, `el-devices ptouch edges`): one-dot lines stepping across both edges.
   Done when the first and last dots that land on the media are recorded for this width,
   and the driver's table (`TAPE_GEOMETRY` for PT printers) uses them, marked verified.
   Then print `el-devices <printer> test` and check both edge lines are on the media.

    Before marking the width verified, check it against the vendor's own driver at the
    same width. Capture a job to a file (for Brother, P-touch Editor printing to
    `FILE:`), decode it, and compare its line length and commands with the other
    widths'. Then print content stretched past the vendor's canvas, and measure where
    it's clipped. Done when the doc says whether the vendor's driver sends anything
    different at this width, and where its printable area falls compared with the edge
    test.

4. **Resolution along the media.** Print a ruler of known spacing (the calibration
   strip's 5 mm ticks) and measure it over at least 40 mm. Done when the measured pitch
   matches `capabilities.resolution_dpi` to within 1 %. The PT-1950/1960 page records
   5 mm ticks measuring 4.97 mm (0.6 %) and a match to a steel rule "well under 1 mm"
   along the strip, with no percentage. Only the first figure shows it meets this step.
5. **Cutting and leader.** Print one image, two images in one job, and two jobs, with
   each cut option the printer offers. Done when the doc records where each cut falls,
   the leader before a job and the margin after it, whether anything cuts between
   images inside a job, and how chaining jobs behaves. The driver's `cut_modes` list
   only what is verified.
6. **Large jobs.** Print a batch over the size at which the transport stalls or refuses
   (for the PT-1950/1960, two 25 mm labels in one job, over 4 KB). Done when every
   image prints and the printer's completion messages all arrive, so `print()` returns
   without a timeout.
7. **The hardware tests.** Run `pytest -m hardware` for the printer's contract with the
   media loaded. Done when every test passes, or each failure is explained in the doc
   and filed as an issue. For each skipped test, record why it skipped and what it
   would need to run. Note partial coverage, such as a `media()` run on one media colour
   only, in the doc as **unknown** for the rest.
8. **Host access.** On each supported host, check that an ordinary user can open the
   device: libusb installed, and on Linux a udev rule and any kernel driver that claims
   it (for the PT-1950/1960, `usblp`). Done when the doc has a section for each host,
   with what was run and what is assumed.
