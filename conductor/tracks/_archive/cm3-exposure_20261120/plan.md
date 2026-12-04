# Implementation Plan: Exposure Integrity Across Capture Modes

**Track ID:** cm3-exposure_20261120
**Spec:** [spec.md](./spec.md)
**Created:** 2026-11-20
**Status:** [x] Complete (merged as #55, 2026-12-04)

**Phase checkpoints:** stop for maintainer verification after each phase (workflow
default). Phase 1 ends with a decision stop. Hardware runs are batched in Phase 5, except
the probe, which the design depends on (maintainer, 2026-11-20).

## Overview

Probe first: find which CM3 state is true, how the timing settings constrain each other,
and whether the frame rate can be fitted without shortening the exposure. Then build a
fake that can be wrong in the ways the camera is, and write contracts that fail against
today's code. A private timing module in the GenICam core then makes them pass. It
records the requested exposure and `frame_rate`, and checks the camera against them
after every change that affects timing. Viewer keys, docs, and one hardware session
finish the track.

## Phase 1: Probe

A scripted probe, kept in this track's folder (`probe/`) so it can be rerun. It drives the
cameras through the library, reading nodes directly through the connection where needed.
It logs every `Acquisition*`, `Trigger*`, `Sensor*`, `Exposure*` and
`DeviceLinkThroughput*` node in each state.

**Prep (maintainer):**
- one CM3-U3-50S5M with a Spectralon filling a region of its view
- the other four 50S5Ms, the CM3-U3-31S4C and the IDS U3-36PxXCP, each with any still,
  unsaturated scene that has some detail
- the XLC2 at a fixed level, with room lights held constant (or off)

Nothing moves during a camera's run.

### Tasks

- [x] Task 1.1: Write the probe script with these checks:
  - **(a)** Which state is true: states a, b and c at 3 or more exposures, each level
    fitted against exposure for its intercept, and a row profile of a flat target in
    each state.
  - **(b)** Replay pgs-scan's `_idle_hidden_cameras` sequence through the library:
    concurrent trigger switches, throughput caps written while acquiring, and pixel
    format switches. Drop one step at a time to find which leaves a camera bright. Vary
    the throughput limit in the bright state.
  - **(c)** Rate nodes and the exposure ceiling, free-running and triggered:
    - Does `AcquisitionFrameRateAuto = Off` with `AcquisitionFrameRateEnabled = false`
      make `ExposureTime`'s range the sensor's own?
    - What lifts the triggered 27.9 ms cap?
    - Is the range stale until a restart?
    - Build a table of which writes move which other settings' ranges: pixel format,
      throughput, ROI and decimation, trigger, rate, exposure.
  - **(d)** Fit the rate to a long exposure through ROI and decimation changes, as a
    preview does. Check the exposure is kept by signal, not only by the node.
  - **(e)** Time a trigger switch, and how long each step of it takes.
  - **Cross-mode comparison:** one exposure, free-running against triggered, and after
    a mode switch.

  Done as `probe/probe.py` (`nodes`, `a` to `e`, `cross`, `all`). Added while running:
  replays that end the leaving camera's preview first (`preview`, `preview-zoom`) or
  swap all five cameras (`five`), a reading after 2 s idle, and a `formats` check (one
  exposure in each pixel format), after (c) showed the 27.9 ms cap is Mono8's.
- [x] Task 1.2: Run it:
  - **One 50S5M:** everything, (a) to (e).
  - **The other 50S5Ms:** the cross-mode comparison.
  - **The 31S4C:** the cross-mode comparison, (c) and (d), in Mono16 and RGB8.
  - **The IDS:** the cross-mode comparison, (c), (d) and (e).

  2026-11-23, all through Aravis, cameras on a spectralon under room light:
  - **The five 50S5Ms:** target 20298452, Mono16.
  - **The 31S4C:** `154837` (Mono16) and `155033` (RGB8), at 11 ms.
  - **The IDS:** `160416` for (c) to (e), and `160710` for the cross-mode comparison with five cameras open, all in Mono8 (its only plain format) and at `--target-mbps 240`. At 280 MB/s or more next to a monitor at 80, its frames come in incomplete (size-mismatch), and with three cameras open the idle share (400/3) overloads the link in (b).
- [x] Task 1.3: Write up the findings in this plan, under Probe results, and in the
  hardware docs (`spinnaker.md`, `usb3-vision.md`, `ids-u3-36p0xcp.md`).

### Decision stop

Decided by the maintainer, 2026-11-24:

- [x] **Set back: yes.** No range is ever stale, so after a write that affects timing the
  module reads the exposure and rate back and rewrites them. On the CM3s every silent
  cut came from the automatic rate, and fitting the rate avoids them.
- [x] **Preview under `frame_rate = None` fits the rate** to the fastest the exposure
  allows: 40.5 ms frames against 52.6 ms held, with the exposure kept in every geometry.
- [x] **A trimmed exposure undoes the write** that caused it and raises `CommandRejected`
  naming both settings, so the camera never sits in a state other than the one asked.
- [x] **Trigger switches:**
  - **CM3s:** no node writes. The camera drops its rate nodes under trigger and restores
    its rate mode at `"Off"`; the module re-checks and reapplies `frame_rate`.
  - **IDS:** before switching to `"Software"`, the exposure is checked against the
    triggered ceiling, and an exposure over it raises as above. An exposure written
    under trigger over the ceiling raises too. Over about 0.6 s, the IDS must free-run.
- [x] **The fake's profiles take the numbers as measured** (Probe results):
  - **50S5M:** 52.27 ms at 19 Hz at its maximum limit, 124 ms at 80 MB/s, Mono8
    27.87 ms, 32 s triggered or with the rate disabled, and the bright state.
  - **31S4C:** 32.01 ms in Mono16 and 47.27 ms in RGB8 at its maximum limit.
  - **IDS:** free-running 2.0 s at 162 MB/s or below, 1.40 s at 240 and 1.43 s at 300;
    triggered 0.598 s at 108, 0.659 s at 162 and 0.699 s at 240; no rate mode.
- [x] **ADR 0007's amendment**, and a new ADR 0008, "Timing settings are held, not just
  written": the core treats exposure and `frame_rate` as requests it checks after
  every change that affects timing, and raises rather than accept a cut. The
  amendment:
  > *Amended 2026-11-24.* Preview frames carry the same exposure guarantees as
  > captures: the camera integrates the exposure requested, or the request raises.
  > Preview no longer manages the frame rate; the `frame_rate` setting governs it in
  > preview as in capture.
- [x] Throughput-limit writes on a camera in `"Software"` trigger mode always pause
  acquisition, so a round trip can't leave the next frame bright (maintainer,
  2026-11-23; see [The bright state](#the-bright-state-throughput-limit-round-trips)).
  This costs about 145 ms per write. Pausing only for raises was rejected: it rests on
  firmware behavior that is only partly explained.
- [x] The round trip goes into the fake as one of the CM3's known faults, and the timing
  contract checks it by signal on hardware, since no node shows it (maintainer,
  2026-11-23).

### Added at Phase 3's start (maintainer, 2026-11-24)

- [x] **"Fastest" is `AUTO`, not `None`.** `set_setting` can't take `None`, and `None`
  already means "a state the setting can't express". A new `AUTO` value
  (`educelab.devices.settings`) is taken only by settings with `accepts_auto`, and a
  setting in that state reads `AUTO`. `frame_rate` is the first. `AUTO` means "the
  library chooses", as documented for each setting; it isn't an alias for a camera's
  auto node (`frame_rate = AUTO` is not the CM3's `AcquisitionFrameRateAuto`). A
  canonical setting takes `AUTO` only where that holds across cameras, and absorbs only
  the on/off switch; the camera's other auto controls keep their native names. ADR 0008
  records this. Moving `ExposureAuto`, `GainAuto` and white balance onto `AUTO` is an
  issue, not this track (#52).

## Phase 2: Fake and Contracts

### Tasks

- [x] Task 2.1: Add an opt-in scene and timing profile to the shared fake
  (`tests/fakes/genicam.py`), with tests of the fake itself:
  - integrated exposure = min(requested, the ceiling for the current state)
  - pixels = scene × integrated exposure × gain
  - FLIR and IDS profiles built from Phase 1, with sources in their docstrings
  - the default stays the `frame_id % 200` counter

  Done as `FakeCamera(timing=..., scene=...)`, with the profiles in
  `tests/fakes/timing.py` (`CM3_50S5M_TIMING`, `CM3_31S4C_TIMING`,
  `IDS_U3_36P_TIMING`) and the `cm3_50s5m` and `ids_u3_36p` factories. The CM3
  profile carries the round-trip fault. Tests in `tests/test_fake_timing.py`.
- [x] Task 2.2: Add the check that signal is proportional to exposure × gain to
  `FrameCameraContract`, running on `SimulatedCamera` and on fakes using the scene.

  Every GenICam fake in the contract suites now has a scene (`fakes.genicam.SCENE`);
  a subclass whose frames don't follow light overrides `follows_light`.
- [x] Task 2.3: Add a GenICam timing contract (`tests/contracts/`) for the three
  backends' fakes and `genicam_hardware.py`:
  - limits are true now, in each mode and at each `frame_rate`
  - a request the camera would trim raises
  - the signal doesn't depend on mode history
  - replaces `test_exposure_time_round_trips`

  It fails against the current code; its failures are marked expected until Phase 3.
  If the 2.3× can't be modelled from Phase 1's findings, note that the mode-history test
  only proves anything on hardware.

  Done as `tests/contracts/genicam_timing.py`, run on the four backends' fakes of the
  three models in `tests/test_genicam_timing.py`, and mixed into
  `GenICamHardwareTests`. Height isn't tried: the library only changes geometry
  through preview. The round trip is modelled, so the mode-history test fails on the
  fakes too. Expected failures (36 cases):
  - `frame_rate` isn't offered yet
  - the CM3s' Mono16 to Mono8 switch cuts the exposure
  - the IDS's trigger switch and a raise to 300 MB/s cut a 2 s exposure
  - the CM3s' round trip reads 2× bright

### Verification

- [x] Full suite: `pytest`, `ruff check .`, `ruff format --check .`. The new contract
  fails only where expected.

  2026-11-24: 3517 passed, 36 xfailed. Three PySpin name checks fail
  (`test_fake_pyspin.py`) both before and after this phase: the installed PySpin lacks
  names the fake uses.

## Phase 3: Timing Module and `frame_rate`

### Tasks

- [x] Task 3.1: The timing module, private to the GenICam core:
  - records the requested exposure and `frame_rate`
  - checks the camera against them after open, after writes flagged as affecting timing
    (through `_set_setting`), after restarts (through `_acquisition_paused`), and at
    preview start and stop
  - descriptors declare whether a write affects timing; `moves_rate` goes
- [x] Task 3.2: The five-step exposure write: work out the rate, make room, write, fit,
  read back. A trimmed exposure raises `CommandRejected` as decided at the stop.
- [x] Task 3.3: The `frame_rate` setting on the CM3s and the IDS:
  - opens as `AUTO` (changed from "opens as found", maintainer 2026-11-24: `AUTO` is the
    library's choice, so nothing is handed back on close, and a camera left at a
    fitted rate would otherwise open as held)
  - `AUTO` is the fastest the exposure allows, a number is held
  - the IDS's `_raise_frame_rate` becomes what `AUTO` means there
  - `_SELF_SLOWING_VENDORS` stays as the switch inside the module
- [x] Task 3.4: Trigger switches set the rate-mode nodes (and whatever Phase 1 found) to
  a known state. Switching back to `"Off"` reapplies the recorded `frame_rate`.
- [x] Task 3.5: Rewire preview through the module:
  - `_hold_frame_rate` and `_release_frame_rate` go
  - the host-crop fallback is driven by the module's read-back, and `_exposure_caps` goes
  - the preview rate under `None` as decided at the stop
- [x] Task 3.6: `metadata["exposure_time"]` is the exposure the module verified.
  `_frame_period` reads the rate from the module.

Done together, since they share one module (`cameras/_timing.py`):
- **Which cameras:** rate control only on the verified models (the CM3s by
  `AcquisitionFrameRateAuto`, the IDS as self-slowing) and on IDS-vendor cameras as
  before. Elsewhere the rate is the camera's, and only the exposure is read back.
- **`AUTO` on the CM3:** the fit measures the readout gap at the current rate and
  never writes a faster rate first, which would cut the exposure. Past the slowest
  rate it switches the rate off (`AcquisitionFrameRateEnabled` false, 32 s).
- **Refusals:** a timing write the camera would cut the exposure for (or a held rate
  it can't keep) is undone and raises `CommandRejected` saying which.
- **Throughput limit:** written paused while on the software trigger.
- **Trigger switches:** no node writes (Phase 1); the check after reapplies the rate.
- **Preview:** the hold, release and `_exposure_caps` are gone. The fallback to whole
  frames follows the check.
- **Unit tests:** in `tests/test_genicam_frame_rate.py`. The preview tests of the old
  hold and release were replaced.
- **Hardware docs:** `usb3-vision.md`, `spinnaker.md`, `ids-u3-36p0xcp.md` and the
  guide describe the new behavior, marked as fakes only until Phase 5.

### Verification

- [x] Full suite passes, with the Phase 2 contract's expected failures now passing.

  2026-11-24: 3579 passed; the timing contract's 84 cases all pass and its
  expected-failure marks are gone. The three PySpin name checks failed then; fixed in
  a0fe6e8.

Checkpoint approved by the maintainer, 2026-12-03.

## Phase 4: Viewer and Docs

### Tasks

- [x] Task 4.1: `el-devices preview` gains:
  - keys to step the exposure up and down and to cycle `frame_rate` (`AUTO` and a few
    fixed rates)
  - an overlay showing the requested and verified exposure and `resulting_frame_rate`

  Done 2026-12-03: `e`/`E` double and halve the exposure, `t` cycles `AUTO`, 10, 5, 2
  and 1 Hz (where allowed; a refused rate moves on), and the overlay adds the exposure
  asked and kept, `frame_rate` and the resulting rate, read on the frame thread.
  docs/preview.md section 8's CM3 bullet is stale; Task 4.2 rewrites it.
- [x] Task 4.2: Write `docs/exposure.md` and `docs/multi-camera.md`, trim
  `docs/preview.md`'s exposure section to link to them, and add short sections to
  `docs/guide.md` linking out.

  Done 2026-12-03. Also: the guide describes `AUTO` and `frame_rate`, and its stalled-stream
  section the limit-write timeout; spinnaker.md, usb3-vision.md and ids-u3-36p0xcp.md mark
  the timing behavior verified and record the CM3 rate-off rule, the IDS's 1 ms gap and
  its 3.77-3.86x over 4x.
- [x] Task 4.3: Write `docs/hardware/onboarding/genicam-cameras.md`, and add the two
  CLAUDE.md rules: run a category's onboarding checklist for a new model, and write a
  checklist when a new category of device is added.
- [x] Task 4.4: Add ADR 0007's amendment as worded at the decision stop, and the new ADR
  if one was decided.

### Verification

- [x] Full suite passes. Docs build, if the docs site exists by then.

  2026-12-03: 3594 passed; no docs site yet.

Checkpoint approved by the maintainer, 2026-12-03, with ADR 0007's amendment and ADR 0008.

## Phase 5: Hardware Session

### Hardware runs owed

Partial run, 2026-11-24 (Aravis; 50S5M 0135D4E2, 31S4C 01267ABD, IDS 4110091493):

- Found and fixed: a free-running frame in flight when the exposure was shortened
  passed `not_before` and carried the new exposure (50S5M, 56 ms to 2 ms). Frames that
  could be that one are now dated by the old exposure. The contract now subtracts a
  frame at the shortest exposure: the CM3s sit 15 counts up in Mono8.
- 50S5M: linear to 2 s in Mono8 and Mono16, free-running and triggered (4.00-4.10
  over 4x). Six of seven timing tests pass; throughput_limit stalls (below).
- Open: with the rate off (2 s, AUTO), the 50S5M stops sending at the minimum limit
  (5.0 MB/s), and often still at the maximum after it. Reproduced through
  `set_setting`; restarts alone don't stall. Not yet understood.
- 31S4C: not run usefully. GainAuto had left it at 21.9 dB, so it saturates even at
  its smallest aperture; the contract should set gain low too. Unknown-speed cable.
- IDS: five of seven passed, while the CM3 apertures were being changed (4.43 and
  3.27 where it measured 3.84 still). Rerun.

Run, 2026-12-03 (Aravis; five 50S5Ms and the IDS; 75 % Spectralon under the XLC2,
white at 0.03 for the CM3s and 0.15 for the IDS; contract gain at minimum):

- IDS: all seven timing tests pass. Each 50S5M: six pass; throughput_limit fails.
- The throughput_limit failure isn't a stall. After a limit write, a 50S5M restarts its
  frame count and sends nothing for about 37 frame periods at the minimum (5 MB/s):
  18.6 s at 0.5 s, 71-73 s at 2 s, written live or paused; then frames come normally.
  Shorter at higher limits: 10.3 s at 10 MB/s, 5.9 s at 20, 3.3 s at 50 (0.5 s).
  Decided: documented (spinnaker.md, Hazards); a capture with no frame since a limit
  write raises `DeviceTimeout` naming the write, not `StreamStalled`; the contract waits
  for it. throughput_limit then passed on 0135D4E2.

- CM3-U3-31S4C: not recorded. It wasn't available on 2026-12-03, and the 2026-11-24 run
  was unusable (gain 21.9 dB, unknown-speed cable). Low priority.

- [x] The timing contract through Aravis on the five CM3-U3-50S5Ms, the CM3-U3-31S4C and
  the IDS. On one 50S5M and the IDS, also through Spinnaker or GenTL where installed.
  It needs a dim, still scene: some pixels must stay mid-scale at 2 s.

  2026-12-03: passed on the five 50S5Ms and the IDS through Aravis; on 0135D4E2 through
  Spinnaker and GenTL within the full suite below. The 31S4C is not recorded (above).
- [x] The cross-mode comparison on every camera, within 3 %.

  2026-12-03: the contract's mode-history test, on the same cameras.
- [x] A hands-on viewer check on a CM3 and the IDS, run by the maintainer:
  - step through long and short exposures while zooming and panning
  - the exposure is never lost
  - the rate recovers after a short exposure
  - the preview doesn't stutter

  2026-12-03, by the maintainer on 50S5M 0135D4E2 and the IDS (Aravis; XLC2 white at
  0.2): all fine.
- [x] `el-devices genicam` and `pytest -m hardware` on each backend installed.

  2026-12-03, `pytest -m hardware` (which covers what `el-devices genicam` checks):
  0135D4E2 40 passed through Aravis, 41 through Spinnaker and 40 through GenTL (FLIR's
  producer); the IDS 39 through Aravis. The one failure, the 12-bit layout check, was the
  featureless target; it now skips when the scene lacks detail. Skipped for the flat
  target too: the two preview region-position checks.
- [x] Results recorded in the hardware docs (usb3-vision.md, Hardware runs, 2026-12-03).

## Final Verification

- [x] All acceptance criteria met, except two parts the maintainer accepted as
  follow-ups (2026-12-03):
  - the CM3-U3-31S4C never ran the timing contract, only the probe (#53)
  - on hardware, preview keeping the exposure is checked by the node, not by signal
    (#54)
- [x] Tests passing: 3594 passed, 30 skipped; Ruff check and format clean.
- [x] Code review on PR #55 (2026-12-03): seven findings fixed; 3596 passed, 30
  skipped. The guess at which exposure a free-running frame had after a cut is
  documented in exposure.md, with chunk data as the fix (#56).
- [x] Review fixes checked on the CM3 (2026-12-04, usb3-vision.md, Hardware runs): a
  refused limit write is undone, and only a lowered limit changes how a timeout reads.
  The check found that the frame already begun at a lowered limit cleared that mark
  before the silence, so a timeout in it read as a stall. The mark now stays until a
  frame begun after the write; captures still deliver every frame. 3597 passed, 30
  skipped.
- [x] Documentation updated
- [x] Ready for review

## Probe results

### CM3-U3-50S5M (2026-11-23)

Five 50S5Ms (firmware 1.12.3.00) on the lab Mac through Aravis 0.8.36, Mono16, gain 0,
auto exposure and gain off. The target was 20298452 (Aravis serial 0135BAD4), and
20298479 (0135BAEF) was the light monitor. Every camera saw the Spectralon on paper,
under daylight rather than the XLC2. The scene was dim (about 7 % of full scale at
25 ms) and drifted between some readings, by up to 8 % in one camera's view. Runs are in
`probe/results/20261123-*`.

**The 2.3× bright state didn't reproduce through these swaps** (found later; see
[The bright state](#the-bright-state-throughput-limit-round-trips)).
- **States a, b and c integrate the same.** On the target, at 6.3, 12.5, 18.8 and
  25 ms:
  - **Fits:** slope 176.8 DN/ms free-running, 176.7 triggered by `trigger()` or by the
    capture, and 177.6 and 178.6 idle after a swap.
  - **Intercepts:** all at the black level (3838 DN).
  - **Row profiles:** state b and c against a were flat (0.994 to 0.999 top to bottom),
    so rows don't integrate until readout.
- **No replay of pgs-scan's swap left the target bright.** Each variant read 0.998 to
  1.022 of free-running, by the capture's trigger, by `trigger()`, and after 2 s idle:
  - at 25 ms: the full swap among four cameras, sequential switches, no caps, caps
    before the switches, a restart after the caps, the target switching alone, and a
    Mono8 round trip first
  - at 11 ms: the full swap, the leaving camera's preview (whole sensor and zoomed)
    ended first, and all five cameras swapping, the monitor too
  - the bright-state throughput variation never ran, since no state was bright
- **The cross-mode comparison passes on all five.** At 11 ms the states were
  free-running, the capture's trigger, `trigger()`, back to free-running, `trigger()`
  again, free-running again, and idle after a swap. Against each camera's median
  free-running reading, every steady reading was within 0.9 %. Two outliers (0.954 and
  0.971) fell in readings whose frames spread over 1 %: the scene changed. A rerun on
  three cameras met more drift (two readings 5–8 % off) and is provisional.
- **Pixel formats agree.** At 11 ms, signal as a fraction of full scale above black was
  0.0318 (Mono8), 0.0312 (Mono12Packed) and 0.0313 (Mono16), free-running and triggered
  alike.

**What limits the exposure (c).** The camera keeps whatever its range allows, and the
signal agrees with the node within 0.5 % (1.1 % at 124 ms, extrapolated from the 12.5
and 25 ms fit):

| State | `ExposureTime` maximum | Frame rate | Kept by signal |
| --- | --- | --- | --- |
| Free, rate automatic, 190.9 MB/s | 52.27 ms | 19.0 Hz | 52.4 ms |
| Free, rate automatic, 80 MB/s | 124.03 ms | 8.02 Hz | 125 ms |
| Free, rate fixed at 10 Hz | 99.72 ms | 10.0 Hz | 100.1 ms |
| Free, rate mode `Off` and `Enabled` false | 32 s | follows the exposure | 300 ms → 302.9 ms, 300.3 ms per frame |
| Software trigger, any rate mode or limit | 32 s | — | 300 ms → 301–302 ms |

- **Triggered, the rate nodes go away.** `AcquisitionFrameRateEnabled` and
  `AcquisitionFrameRate` become unavailable, `AcquisitionFrameRateAuto` reads `Off`,
  and `SensorShutterMode` reads `Global` (`Rolling` free-running). Switching back to
  `"Off"` brings back the rate mode the camera had, whether `Continuous`, fixed at
  5 Hz, or disabled. A trigger switch needs no rate writes from the driver.
- **No range is stale.** Each write below moved every range at once, and a restart
  after it moved nothing.
- **Writes that cut a longer exposure silently** (a 40 ms exposure, rate automatic):
  - Mono8: cut to 27.87 ms, at 35.66 Hz, and the throughput limit reset to 180.864 MB/s
  - half the height: cut to 25.36 ms, at 39.0 Hz
  - decimation by 2: cut to 14.11 ms, at 70.2 Hz

  The node reads the cut value. These are the report's 27.872 ms and 35.66 Hz to the
  digit: its cameras were most likely in Mono8 when the exposure was set, and kept the
  cut value in Mono16.
- **What else moves the limits:**
  - **Throughput limit:** sets the automatic rate (80 MB/s gives 8.02 Hz, 124 ms) and
    raises the minimum exposure (25.1 to 59.5 µs).
  - **Rate mode `Off`:** keeps the last rate set by hand (10 Hz here). With
    `AcquisitionFrameRateEnabled` false, the ceiling is 32 s.
  - **Exposure writes within range:** move nothing else.

**Long exposures through geometry changes (d)**, 40 ms asked, the node and the signal
agreeing within 0.3 % everywhere:

| Rate mode | Half height | A tenth | Decimation 2 | Period |
| --- | --- | --- | --- | --- |
| Automatic | cut to 25.4 ms | cut to 4.9 ms | cut to 14.1 ms | follows the image |
| Held at 19 Hz (today's preview) | kept | kept | kept | 52.6 ms |
| Fitted to the exposure | kept once written back | kept once written back | kept once written back | 40.5 ms |
| Disabled (`Off`, `Enabled` false) | kept | kept | kept | 40.1–40.3 ms |

Today's preview held 40 ms in all three of its regions (signal 0.999–1.005).

**Trigger switch (e).**
- **One camera:** stopping took 80–90 ms (the drain), each node write 1–2 ms, and
  starting 13–16 ms. Priming took 81 ms, except the first switch, whose first trigger
  was ignored (1.1 s). `set_setting("trigger", ...)` took 180 ms to `"Software"` and
  95 ms to `"Off"`.
- **Four cameras at once:** 1.3–1.4 s to `"Software"` (each ignored its first trigger)
  and 130–145 ms to `"Off"`.

The 31S4C and the IDS are below. The cross-mode comparison under the XLC2, for the 3 %
criterion, is owed in Phase 5.

### CM3-U3-31S4C (2026-11-23)

19299005 (Aravis serial 01267ABD), firmware 1.12.3.00, through Aravis, at 11 ms, with
0135BAD4 as the monitor. Every camera saw the Spectralon under constant room light. Runs
`154837` (Mono16) and `155033` (RGB8).

- **The cross-mode comparison passes in both formats.** The target read within 0.3 % in
  every state, and the other two cameras within 2.2 %, with no frames flagged.
- **It behaves as the 50S5M does.** Its rate nodes go away under trigger, and
  `SensorShutterMode` goes from `Rolling` to `Global`. With the rate disabled or under
  trigger its ceiling is 32 s, and no range is stale. The node agrees with the signal
  within 1 % at 40 ms. At 300 ms, extrapolated from the fit at shorter exposures, the
  signal read 1.3–1.7 % high in Mono16 and 3.3–3.7 % in RGB8.
- **The ceilings are lower, and in RGB8 the link sets them:**

  | Format | Free, rate automatic, max limit | Free, automatic, 80 MB/s | Free, 10 Hz |
  | --- | --- | --- | --- |
  | Mono16 | 32.01 ms at 31.0 Hz (195.4 MB/s) | 76.28 ms at 13.0 Hz | 99.73 ms |
  | RGB8 | 47.27 ms at 21.0 Hz (198.2 MB/s) | 124.13 ms at 8.0 Hz | 99.67 ms |
  | Mono8 (from the write table) | 27.09 ms at 36.6 Hz (117.2 MB/s) | — | — |

- **Geometry (d):** as on the 50S5M. In automatic rate mode, Mono16 cut 40 ms to the
  frame's ceiling and below: whole 32.0, half height 15.6, a tenth 3.2, decimation by 2
  10.7. In RGB8 the cuts were 23.4, 4.5 and 11.7. Held, fitted or disabled, 40 ms was
  kept by signal (0.999–1.006).
- **Today's preview loses the exposure in Mono16.** It held 32.0 ms, not the 40 asked,
  since 40 is over the whole frame's ceiling; in RGB8 it held 40.

### IDS U3-36PxXCP-M (2026-11-23)

4110091493 through Aravis, Mono8 (its only plain format), gain factor 1, with 0135BAD4
as the monitor. Runs `160416` ((c) to (e)) and `160710` (the cross-mode comparison, with
five cameras open so the idle share is pgs-scan's 80 MB/s).

- **The cross-mode comparison passes:** 0.999–1.000 in every state, and 0.995–1.004 on
  the four 50S5Ms beside it.
- **Its maximum overloads a shared link.** At 280 or 300 MB/s next to a 50S5M
  free-running at 80, nearly every frame came in incomplete (`size-mismatch`); at
  240 MB/s and below, none did. The runs used `--target-mbps 240`. The probe's three-camera
  run failed the same way in (b), where the idle share was 400/3: a triggered IDS at 133,
  a camera on screen at 181 and the monitor at 80.
- **No rate mode to change.** `AcquisitionFrameRateAuto` and
  `AcquisitionFrameRateEnabled` don't exist, so the rate is all there is, and the
  exposure caps it, not the reverse (its doc, Frame rate). The free-running ceiling is
  the throughput limit's: 1.40 s at 240 MB/s, 2.0 s at 108 (its minimum in Mono8).
- **Software trigger lowers the ceiling, and cuts the exposure silently.** Switched to
  `"Software"`, the ceiling fell to 0.698 s at 240 MB/s, 0.659 s at 162 and 0.597 s at
  108, and the rate's maximum fell with it. A 1.5 s exposure set free-running read
  0.659 s after the switch, and frames carried 0.659 s. Writing 1.5 s back was refused,
  even with acquisition stopped, and so were rate writes. Back at `"Off"`, the 2 s
  ceiling returned.
  - **Verified 2026-11-24:** it's the camera's own, not the driver's. Through raw
    Aravis with no stream, `TriggerMode = On` cut the maximum to the same values
    (0.598, 0.659, 0.699 s), with `TriggerSelector` `FrameStart` or `ExposureStart`,
    and with the rate lowered to 0.5 Hz beforehand.
  - **By signal:** a triggered frame with 1.5 s asked matched free-running 0.659 s to
    1.000, while free-running 1.5 s read 2.0× that.
  - **No way around it found:** its `LongExposure` user set is listed in the shared
    uEye+ description file but isn't implemented on this model. IDS's manual says only
    that under trigger the rate is a read-only maximum trigger frequency.
  - **Not seen before** because every long IDS exposure so far (1.9 s through arv-tool,
    PGS Spectral's 971 ms UV) was free-running.
- **Geometry (d):** 40 ms was kept by node and signal through half height and a tenth,
  in every rate mode. Decimation's 1.37× is the probe's fault: it compared the
  decimated frame against the whole one subsampled in both directions, but the IDS
  decimates only the axis written.
- **Trigger switch (e):** stopping took 185–212 ms, each node write 2–8 ms, starting
  9 ms and priming 109 ms. `set_setting("trigger", ...)` took 323–327 ms to `"Software"`
  and 96–99 ms to `"Off"`.

### The bright state: throughput-limit round trips

pgs-scan reproduced the bright state only through its rig's out-of-scan shot (handoff,
2026-11-23). Tracing every Aravis call in that path showed what the probe's swaps lacked.
`CardinalDirectionRig.capture` raises an idle camera's limit just before the shot: the
shot's cameras join the group sending at once, so 80 becomes 190.9 MB/s. `_end_shot`
lowers it to 80 after. Each later shot then read 2.39× true.

**The rule.** A camera on its software trigger, with no frame between the writes:

| After a frame at | Writes | Next frame | One frame later |
| --- | --- | --- | --- |
| max (190.9) | 80, then max | 2.38–2.39× | true |
| 120 | 80, then 120 | 1.47–1.50× | — |
| max | 80, 120, then max | 1.59–1.65× | — |
| 80 | max, then 80 | true | — |
| max | 80, or 120 then 80 | true | — |
| 80 (from a restart) | max, 80, then max | true | — |

- **The factor is a ratio of limits.** It's the limit the frame came back to, divided by
  the last one written before it (190.9/80 = 2.386, 120/80 = 1.50, 190.9/120 = 1.59).
  That fits the camera counting the exposure in sensor lines for the limit it returned
  to, while the sensor still runs at the slower line time of the last one written.
- **The nodes can't show it.** `ExposureTime` and frame metadata read the exposure set.
- **What clears it:**
  - one more frame (a capture after the bright one is true)
  - a restart after the writes
  - a frame at the lower limit between the writes
  - writing the limit with acquisition paused, which costs about 145 ms per write with
    priming; only the final raise needs it
- **What doesn't:** rewriting the exposure, or how soon the trigger follows the write (0
  to 50 ms, library alone). Another camera streaming on the link changed nothing: the
  pattern read the same with Bottom-Left idle, or free-running at 80, 120 or 190.9 MB/s.

**Where it was seen:**
- **20298479 (Top-Left):** through Aravis and through Spinnaker, so it's the CM3's
  firmware, not the library.
- **The CM3-U3-31S4C 19299005, Mono16:** through the probe's `limits` check.
- **Free-running:** never seen, since a frame follows every write.
- **pgs-scan's scans:** read true because their limits stay put between shots.

**The report's state c** (triggered by `trigger()`, dim) was most likely shot without
the round trip; the scan solve already shoots that way.

---

_Generated by Conductor. Tasks will be marked [~] in progress and [x] complete._
