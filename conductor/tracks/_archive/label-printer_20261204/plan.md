# Implementation Plan: Printers and the Brother PT-1950/1960

**Track ID:** label-printer_20261204
**Spec:** [spec.md](./spec.md)
**Created:** 2026-12-04
**Status:** [x] Complete (merged as #62, 2026-12-07)

## Overview

A short hardware session with the prototype comes first, because what the printer can chain shapes the batch options the role offers. Then the role, its terms, the simulated printer and the contract suite, approved before any driver code. Then the driver, test-first against a fake USB transport, then the CLI and docs. The driver's hardware checks are batched into the final phase.

**Hardware sessions:** two, Phase 1 (exploration with `docs/hardware/pt-1950/pt.py`, on macOS) and Phase 6 (the driver, on macOS and a Linux machine). 12 mm tape is enough for both.

## Phase 1: Chaining and Media Detection (hardware, prototype)

### Tasks

- [x] Task 1.1: Add chained jobs to the prototype: several labels in one job with `ESC i K` not `08`, ending each label but the last in `0C`, and an option for a cut between labels. Check the encoding against Brother's raster documentation for other PT models, and mark what's assumed.
  - `pt.py batch N` prints N numbered labels as one job, with `--mode`, `--advanced`, `--cut-each`, `--once`, `--separate` and `--out`. `decode_prn.py` now reads raw jobs and shows `0C` page ends.
  - Checked against Brother's *Raster Command Reference* for the PT-E550W/P750W/P710BT (v1.02), all **assumed** for the PT-1950/1960:
    - A multi-page job repeats the control codes (`ESC i M`, `ESC i A`, `ESC i K`, `M`) before each page and ends each page but the last with `0C`, the last with `1A`. `--once` sends them before the first page only.
    - In that reference `ESC i M` bit 6 (`0x40`) is auto cut, and `ESC i A n` cuts every n labels when auto cut is on. On the PT-1950/1960 `0x40` is cut marks (already verified before this track) and `ESC i A` is refused (Task 1.2).
    - `ESC i K` bit 3 (`0x08`) is "no chain printing". Chain printing (bit clear) means the **last** label isn't fed and cut; it doesn't control cuts between pages.
    - The printer sends "printing completed" once per page, so `print_job` waits for one per label.
    - The reference's status table puts model code at byte 4 (bytes 2–5 are Brother code, series, model, country), so `B050` is probably not firmware.
- [x] Task 1.2: Print on hardware: two labels chained with cuts, two chained without, and two as separate jobs. Record for each whether it cut where expected, how much leader was fed, and the status messages received.
- [x] Task 1.3: Media detection: dump full status with 12 mm tape and with no cassette, and compare every byte with Brother's raster documentation (tape colour, text colour, media type, error bits). If P-touch Editor reads anything beyond `ESC i S`, find it in the USB capture.
- [x] Task 1.4: Record the results in `docs/hardware/pt-1950.md`, marked verified, assumed or unknown.

### Results (2026-12-04, unit `A6G180619`)

Recorded in `docs/hardware/pt-1950.md` (Several labels in one job, Status, Geometry, Brother's references).

- Labels in one job print on one strip: one leader, ~4 mm between labels, one cut at the end, one "printing completed" per label.
- No command cuts between labels in a job: `ESC i A` is refused; `ESC i M` bits `0x01`–`0x40` and `ESC i K` bits `0x01`, `0x02`, `0x04`, `0x10` don't cut or half cut. A label that must come off alone is its own job, with its own ~25 mm leader.
- Chain printing (`ESC i K 00`) leaves the last label uncut, and the next job continues the strip with no leader.
- `ESC i M` `0x04`/`0x08` and `0x10` widen the margins (~4 mm and ~12 mm a side, against ~2 mm).
- Status reports width and type only: no colour (white and clear tape both `00`), no cover open. No cassette gives status type `02` and byte 8 `01`, unlatched.
- P-touch Editor reads only `ESC @` `ESC i S` (existing USB capture), so there is no hidden media query.

For the role and driver:

- Batch options the PT-1950/1960 can offer: no cut between labels (one job), or a cut after each (separate jobs). Chaining across batches is possible but leaves the last label in the printer until the next print.
- Drain queued status messages before `ESC i S` and check byte 18: a stale phase change was read as the reply three times.
- Read status while sending. Two 4.9 KB jobs sent whole got one completion for two labels and a `04`, though both printed; cause unknown.

### Verification

- [x] The hardware doc says which batch options the PT-1950/1960 supports, and which status bytes describe the media.

## Phase 2: Printer Role (approval required)

### Tasks

- [x] Task 2.1: Propose the role: the `Printer` ABC's methods and the types for the loaded media and the printer's capabilities (resolution, printable height, accepted image kinds, batch and cut options), plus the `CONTEXT.md` terms. Get the maintainer's approval, and ask whether "printers take images; layout belongs to consumers" should be an ADR.
  - Approved 2026-12-04 (ADR 0009, renumbered 0010 after #59 took 0009; `CONTEXT.md`: Printer, Media, Batch, Image kind):
    - `Printer(Device)`: `capabilities` (abstract property), `media() -> Media | None` read from the printer on each call (`None`: nothing loaded), `print(images: Sequence[np.ndarray], cut: CutMode = CutMode.EACH) -> None`, returning once the printer reports the batch done.
    - `CutMode`: `EACH`, `END`. `Media(kind: str, width_mm: float, printable_height: int, length_mm: float | None = None)`. `PrinterCapabilities(resolution_dpi: tuple[float, float], cut_modes: frozenset[CutMode], image_kinds: frozenset[ImageKind])`; later fields get defaults.
    - `ImageKind`: `BILEVEL` (2-D bool, `True` is ink), `GRAYSCALE` (2-D uint8, 0 black, 255 no ink), `COLOR` (uint8 `(rows, columns, 3)`, RGB). All three defined now.
    - Rows run across the media, column 0 prints first; row 0 is the top of the printable area, so shorter images align to the top (maintainer's choice over centring).
    - Validation in the base, before any print data is sent: a bare array, or an image of no kind or an unlisted kind, raises `TypeError`; mixed kinds in a batch, an empty batch or image, an image taller than `printable_height`, or an unlisted `cut` raise `ValueError`.
    - `PrintError(DeviceError)` for what the printer reports (no media, refused job, cutter jam), with `printed: int`, the images the printer confirmed before the error (at least this many printed). Timeouts stay `DeviceTimeout`.
    - PT-1950/1960: `{BILEVEL}`, both cut modes (`EACH` as separate jobs), 180 × 180 dpi; no chaining or margin options in the role.
    - `SimulatedPrinter(media=..., capabilities=...)` keeps `printed: list[PrintedBatch]` (images and cut); `media=None` makes `print()` raise `PrintError`.
- [x] Task 2.2: Contract suite `tests/contracts/printers.py`: image validation (dtype, shape, height, empty) before anything is sent, batches, cut options refused when unsupported, media reported after open, errors raised.
- [x] Task 2.3: The `Printer` ABC in `educelab.devices.printers.base`, with validation in the base so every driver gets it.
- [x] Task 2.4: `SimulatedPrinter`, which keeps each printed batch and its options; it passes the contract. Add a printer to `el-devices simulate`, which exercises one simulated device per role.
- [x] Task 2.5: Add the approved terms to `CONTEXT.md`, and the role to `docs/guide.md` ("Roles at a glance", image layout, and image conversion under "What the library deliberately doesn't do").
  - Deviation: the contract passes an explicit, listed `cut` wherever it prints, because the default `cut=CutMode.EACH` is refused by a printer that can only cut at the end. Kept as designed (refuse rather than approximate); the guide tells code meant for any printer to pass `cut`.

### Verification

- [x] Full suite: `pytest`, `ruff check .`, `ruff format --check .` (3617 passed, 2026-12-04).

## Phase 3: PT-1950/1960 Protocol

### Tasks

- [x] Task 3.1: Fake USB transport in `tests/fakes/`: it replies to `ESC @` `ESC i S` with status, parses jobs, sends phase-change and "printing completed" messages, and refuses a job over 4 KB when the status endpoint isn't read while sending. Its errors and media are configurable.
- [x] Task 3.2: Tests, then the job encoder: raster lines (bit order, centring on the head for the tape width), PackBits, `Z` for blank lines, `1A` at the end, and the chained form from Phase 1.
- [x] Task 3.3: Tests, then status parsing: media width and type, the tape-width table (links to the hardware doc's Geometry section), and error bits mapped to `DeviceError`s with readable messages.
- [x] Task 3.4: Tests, then sending: write the job, read the status endpoint until "printing completed" or an error, with timeouts that scale with job length and link to the hardware doc.
- [x] Task 3.5: `PTouchPrinter` passes the printer contract on the fake.
  - Sending drains queued messages, requests status (skipping stale phase changes), then writes each job while a reader thread empties the status endpoint, and waits for one "printing completed" per label. Whether that thread fixes the missing completions seen with 4.9 KB jobs in Phase 1 is owed to the hardware run.
  - 12 mm geometry uses dots 14–93 (80), one dot inside each end of the measured 13–94 (±2). *Superseded 2026-12-07 by the edges run: 13–96 (84).* 6, 9 and 18 mm follow Brother's PT-P750W print heights, marked assumed.
  - Opening with no cassette succeeds, so `media()` can report `None` as the role requires; Task 4.2 decides what other printer errors do at open.

### Hardware runs owed

- [x] `pytest -m hardware` printer contract on the PT-1950/1960, 12 mm tape (Task 6.1).
- [x] A 2-label `CutMode.END` batch over 4 KB (e.g. two 25 mm labels): both labels print and both "printing completed" messages arrive with the reader thread. *6.4 KB, 2026-12-07, in `tests/test_ptouch_hardware.py`.*
- [x] **Before Phase 5 removes `pt.py`:** `uv run docs/hardware/pt-1950/pt.py edges` on 12 mm tape (white if possible), cover closed. Read with the leader on the left; step k (counted from 0, long ticks at 0, 5 and 10) is dot 8 + k on the top edge and dot 90 + k on the bottom. The first fully visible top step and the last fully visible bottom step give the printable dots. If they are 13 and 94, `TAPE_GEOMETRY[12]` becomes 13–94 (82 dots); record the result in `pt-1950.md`, Geometry. Asked for by the maintainer (2026-12-04); the printer is away for a few days. *Run 2026-12-07: dots 13–96 print fully, 97 partly. The maintainer didn't need the cause of the partial dot looked into. The driver first used 13–95 (83); after the calibration strip showed a clear gap at the bottom edge, the maintainer chose 13–96 (84 dots) to print edge to edge and leave cropping risk to each use.*
- [x] `el-devices ptouch test` on 12 mm tape: row 0 and the last row land on the tape. *2026-12-07, at 83 dots: both lines on the tape, ticks 5 mm apart, bar solid.*

### Verification

- [x] Full suite: `pytest`, `ruff check .`, `ruff format --check .` (3700 passed, 2026-12-04). Ruff 0.17.5 also flags `tests/fakes/timing.py:154` (SIM114), unchanged from `main`.

## Phase 4: Discovery, Opening and Packaging

### Tasks

- [x] Task 4.1: Tests, then `discover()`: printers by VID:PID with USB serial numbers, nothing sent; `PTouchPrinter(serial_number=...)` picks one.
- [x] Task 4.2: Tests, then `open()`: claim the interface, read status, read once more to clear a latched communication error, raise on a real error. On Linux, detach `usblp` if it holds the interface, and turn a permission failure into a `DeviceError` naming the udev rule. On Windows, raise a `DeviceError` explaining that the Brother driver holds the printer.
  - Opening with no cassette succeeds (the role's `media()` reports `None`); other printer errors at open raise `PrintError` and release the printer. On macOS the driver finds Homebrew's libusb itself when pyusb can't, so `DYLD_FALLBACK_LIBRARY_PATH` isn't needed (owed: check on the lab's Mac in Phase 6).
- [x] Task 4.3: The `[usb]` extra (pyusb) in `pyproject.toml` and `[all]`; pyusb imported through `errors.import_optional("usb.core", extra="usb")`. A missing libusb (pyusb's `NoBackendError`) gets a message saying how to install it.
  - `el-devices discover` lists the printer too (`test_discover_asks_every_driver_with_discovery` requires it). Checked against pyusb 1.3.1 that every pyusb call the driver makes exists; `discover()` ran on the lab's Mac with real pyusb and no printer attached.

### Verification

- [x] Full suite: `pytest`, `ruff check .`, `ruff format --check .` (3728 passed, 2026-12-04; `tests/fakes/timing.py` SIM114 as in Phase 3).

## Phase 5: CLI and Docs

### Tasks

- [x] Task 5.1: Tests, then `el-devices ptouch`: status and loaded media for the one printer attached, `--serial-number` to pick one, and `test` printing a numpy calibration pattern (edges, a 5 mm ruler, a start bar).
- [x] Task 5.2: `docs/hardware/onboarding/printers.md`: the checklist for a new printer model or media size.
- [x] Task 5.3 (after the `pt.py edges` run under Phase 3, Hardware runs owed): Update `docs/hardware/pt-1950.md` for the driver: constants it links to, the Manual check through `el-devices ptouch`, and a Linux access section (the udev rule for `04f9:2019`, where to install it, the reload commands, `usblp` and CUPS). Remove `pt.py`; keep `decode_prn.py`. *Doc written 2026-12-04; `pt.py` removed 2026-12-07 after the edges run. Deviation: its edge test, which onboarding step 3 and #61 need, moved into `el-devices ptouch edges`, through a driver-only `PTouchPrinter.print_across_head()`.*
- [x] Task 5.4: Amend the `docs-site_20261012` spec so its shipped rules file covers Brother `04f9`.
- [x] Task 5.5: `conductor/product.md` (roadmap row, roles), `conductor/tech-stack.md` (`[usb]`, libusb, interface surface), `CLAUDE.md` (extras and vendor SDKs), and the hardware index row.
- [x] Task 5.6: File issues for Windows support and for measuring 18 mm tape with the onboarding checklist. *#60 (Windows), #61 (18 mm).*

### Verification

- [x] Full suite: `pytest`, `ruff check .`, `ruff format --check .`. *2026-12-04: 3738 passed, 84 skipped; Ruff and mypy clean. Task 5.3 stays open until `pt.py` can be removed.* Approved 2026-12-07.

## Phase 6: Hardware Check

### Tasks

- [x] Task 6.1: `pytest -m hardware` for the printer contract on the PT-1950/1960, 12 mm tape. *New `tests/test_ptouch_hardware.py`; 2026-12-07: 26 passed, 2 skipped. A second run of the print tests by mistake used another ~25 cm of tape.*
- [x] Task 6.2: `el-devices ptouch` and `el-devices ptouch test`, and a 5 KB+ image and a batch through the API. Record results in the hardware doc's Manual check (unit, tape, date). *2026-12-07: all printed; plus `el-devices ptouch edges` (dot 97 fully on this time, so the edge moves about a dot between jobs).*
- [x] Task 6.3: On a Linux machine (the lab's Fedora box), install the documented udev rule and run `el-devices ptouch` and `el-devices ptouch test` as an ordinary user, with and without `usblp` loaded. Record the results in the Linux access section. *2026-12-07, run by the maintainer: all worked, with and without `usblp`; no CUPS queue.*
- [x] Task 6.4: Run the onboarding checklist's steps that 12 mm tape allows, and record what's left for 18 mm.

### Verification

- [x] Hardware results recorded in `docs/hardware/pt-1950.md`.

## Final Verification

- [x] All acceptance criteria met *(2026-12-07)*
- [x] Tests passing on the CI matrix *(passed on every push to #62; CI runs on pull requests; locally 3752 passed, 84 skipped, Ruff and mypy clean, 2026-12-07)*
- [x] Documentation updated
- [x] Ready for review

---

_Generated by Conductor. Tasks will be marked [~] in progress and [x] complete._
