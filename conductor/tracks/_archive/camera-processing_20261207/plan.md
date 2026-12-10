# Implementation Plan: On-Camera Processing, Black Level and Chunk Data

**Track ID:** camera-processing_20261207
**Spec:** [spec.md](./spec.md)
**Created:** 2026-12-07
**Status:** [x] Complete (merged as #67, 2026-12-08)

**Phase checkpoints:** stop for maintainer verification after each phase (workflow
default). The probe runs first because the design depends on it. Every other hardware
run is batched in Phase 5 (maintainer, 2026-12-07).

## Overview

Probe the cameras first: where the black level can be read, how the processing nodes
behave, and where chunks work. A decision stop then settles the design. After that come
black level, processing settings and chunk data, each built against the fake first.
One hardware session and the docs finish the track.

## Phase 1: Probe

A probe script kept in this track's folder (`probe/`) so it can be rerun. Cameras: a
CM3-U3-50S5M, the CM3-U3-31S4C and the IDS, on a known USB 3 cable.

### Tasks

- [x] Task 1.1: Write the probe, with these checks:
  - **(a) Black level sources.** For each format, a dark frame (cap on) at several
    BlackLevel values, compared with:
    - every `BlackLevel*` node, including raw or integer ones;
    - chunk `BlackLevel`;
    - masked or optical-black pixels, if the camera sends any;
    - the buffer trailer;
    - a shortest-exposure frame under room light.
  - **(b) Processing nodes.**
    - Availability, ranges and couplings in each format.
    - Whether a `pixel_format` change resets them.
    - The `SaturationEnabled` drift.
    - Whether `Mono8` is sharpened on the 50S5M.
  - **(c) Chunks.**
    - Which chunks each camera offers through PySpin, Aravis and GenTL.
    - Whether `ChunkModeActive` can be written while acquiring.
    - What chunk mode costs in bandwidth and frame rate.
  - Done as `probe/probe.py`, with checks `nodes`, `black`, `processing` and `chunks`.
    Smoke-tested against the fake GenICam cameras only. Chunk reads through each
    backend's API are untried until Task 1.2.
- [x] Task 1.2: Run it on the three cameras through each backend available on the lab
  machines.
  - Scope changed (maintainer, 2026-12-08): one run on the Mac, with whatever is
    plugged into the rig: the IDS (`4110091493`), the 31S4C (`19299005`) and one
    50S5M (`20298452`) of five. Every check ran through Aravis; chunks also ran
    through Spinnaker and GenTL, and nodes through Spinnaker, since those are what
    differ by backend.
  - The first runs left processing nodes changed, and the restore was rewritten:
    the checks now write only feature nodes, never raw registers; a switched-off
    value is written with its switch on for the moment; values an auto mode picks
    are left alone; and a second walk of the formats reports anything still
    different. The 31S4C and 50S5M were put back by hand (the 31S4C's sharpening,
    SharpnessAuto, Hue and defect-correction registers; `UserSetLoad` Default on
    both) and checked against the first run's baseline.
- [x] Task 1.3: Write up the results here under Probe results, and in the hardware docs.

### Probe results

Runs of 2026-12-08 in `probe/results/`, on the lab Mac. Details are in
`spinnaker.md`, `usb3-vision.md` and `ids-u3-36p0xcp.md`.

- **Black level** (caps on, every format, BlackLevel swept, 3 exposures × 2 gains):
  - **CM3s (31S4C and 50S5M).** `BlackLevel`'s unit is `%`, of the format's full
    range: dark median = BlackLevel / 100 × 2^bits. At 5.859 % that's 15 in 8-bit, 240 in
    12-bit and 3840 in 16-bit. Its range is 0–12.48 % (0–511 12-bit codes); 8-bit
    truncates.
    - YCbCr luma is 16 + BlackLevel / 100 × 219.
    - It doesn't move with exposure or gain. Dark signal adds one 12-bit code at 100 ms
      (Mono16 median 3856, as pgs-scan read).
    - At 0 % frames clip at 0, apart from about one code of the sensor's own offset
      (Mono16 median 16 on the 50S5M, 0 on the 31S4C).
    - The spec's "12 % gave 7552" doesn't fit; 12.48 % gave 8176 on both.
  - **IDS.** `BlackLevel`'s unit is `DN`, in the current format's counts.
    `BlackLevelSelector` follows the format (`Offset8Bit`, `Offset10Bit`). 0 reads 0 in
    Mono8 and 1 in Mono10.
  - **Chunk BlackLevel** equals the node every frame. The XML's raw nodes add nothing
    the node doesn't say.
  - **No masked pixels.** Room-light frames at the shortest exposure have no edge
    structure, on all three.
- **Processing** (31S4C and 50S5M; the IDS has none):
  - **A format change resets nothing** once SharpnessAuto is off; with it on, the camera
    picks Sharpness again. So #47's piece isn't needed.
  - **Each value is writable only while its switch is on:**
    - Gamma ← `GammaEnabled`, Hue ← `HueEnabled`, Saturation ← `SaturationEnabled`.
    - Sharpness ← `SharpnessEnabled`, with `SharpnessAuto` `Off`.
    - `pgrDefectPixelCorrectionTestMode` exists only while
      `pgrDefectPixelCorrectionEnable` is on.
    - `SaturationAuto` and `HueAuto` offer only `Off`.
  - **What each format offers:**
    - Bayer formats offer only defect correction.
    - Hue and Saturation appear only in RGB8 and YCbCr.
    - The 50S5M's Mono8 has no gamma or sharpening nodes.
    - LUTEnable appears in Mono8, RGB8 and YCbCr on the 31S4C, and nowhere on the 50S5M.
  - **The SaturationEnabled drift (85.94) didn't reproduce:** 9 toggles at 3 Sharpness
    values all stayed at 100.
  - **Reading cost:** about 0.5 ms per node through Aravis (79 nodes in 36–40 ms).
  - **Raw registers mask bits by format.** Writing them back changed sharpening and the
    defect-correction type, so the driver must write only feature nodes.
  - **Mono8 isn't sharpened like Mono16** (followup, with nothing written first).
- **Chunks** (31S4C and 50S5M through Aravis, Spinnaker and GenTL; none on the IDS
  through Aravis):
  - Every backend reads ExposureTime, Gain, BlackLevel and Timestamp.
  - **Cost:** 60 bytes a frame, with no measurable change in frame rate.
  - **Writing ChunkModeActive:** through Aravis it writes while acquiring. Spinnaker and
    GenTL hold it read-only until acquisition stops.
  - **The chunk Timestamp** equals the frame's device timestamp.
  - **Decodes that fail:**
    - The CRC chunk ID doesn't match the XML, so Aravis can't find it.
    - genapi can't decode ChunkPixelFormat.
  - **#56:** the first frame after an exposure increase was misdated in 2–5 of 12
    trials. Each misdated frame had been exposed 0.23–0.28 s before the write, at the old
    exposure. No frame that began after a write was misdated, and decreases never were.
- **Gap runs** (caps on the 31S4C, the 50S5M `0135BAD4` and the IDS; the other four
  50S5Ms weren't capped, so `…-aravis-dark-uncapped` is kept but not used):
  - **CM3 offset rises with gain above about 16 dB:** `Mono16` 3840 to 3984–4544 at
    48 dB, varying by run and unit. At 0 dB it's flat with exposure to 3 s.
  - **CM3 clamp:** with it on, at 24–48 dB and 1–3 s, the dark level drops 5,700–8,000
    counts between consecutive frames, then climbs again. With it off it rises steadily.
    Only Aravis can write `BlackLevelClampingEnable`.
  - **IDS offset is flat** with gain (to 18 dB) and exposure (to 1.5 s).
  - **Binning doesn't sum the offset,** on either model. The IDS needs binning written
    with acquisition stopped, through Aravis.
  - **BlackLevelAuto:** CM3 offers only `Off`; the IDS's reads `ContinuousWithOffset`,
    read-only.
  - **Chunk mode outlives a close** on the CM3.
  - **Exposure across a format change** is raised to the new minimum; setting, node and
    frame agree.
  - **Unisolated:** through Spinnaker and GenTL, after the processing check's writes, a
    trip through Mono8 turned gamma off on the 31S4C. The Saturation drift happened once
    in 27 toggles, through GenTL.
  - **Probe fixes:** the restore now covers writable nodes beside a read-only auto (the
    IDS's BlackLevel); binning is written paused; Aravis's XML fetch retries.
  - Every camera was back at its starting state after the runs, apart from `Sharpness`,
    which `SharpnessAuto` picks.
- **Rig:** three cameras streaming on one link overrun it even at 133 MB/s each. The
  IDS then got `size-mismatch` frames, and its room-light frames were taken alone.

### Decisions (maintainer, 2026-12-08)

- **Black level:** from the `BlackLevel` node, converted to the frame's counts by a
  per-model rule (FLIR CM3: % of the format's full range; IDS: counts in the current
  format). Source `"node"`. No model of the rise with gain; the guide warns about it
  above about 16 dB and about the CM3 clamp at long, high-gain exposures.
- **Models not onboarded:** `black_level` is unknown (`None`), not guessed from the XML
  unit. Onboarding adds the model's rule. (Taken from "Yes" to the recommendation;
  confirm if the XML-unit option was meant.)
- **Chunks:** chunk mode with `ExposureTime`, `Gain`, `BlackLevel` and `Timestamp`, used
  for #56. Set at open like the trigger, whatever was found; left on at close. The guide
  lists it among what opening changes.
- **Processing:** gamma, sharpness, saturation, hue and defect correction as settings,
  each with its switch; values are writable only while the switch allows. LUT tables out
  of scope. Opened as found, not restored at close.
- **#47's piece:** not built. The driver re-reads processing settings after a
  `pixel_format` change (covers the unisolated gamma flip).

## Phase 2: Black level

- [x] Task 2.1: Fake: model the black level the way the probe found it (nodes, chunks or
  pixels).
- [x] Task 2.2: Contract: every frame has `black_level` and its source, or says it's
  unknown; `SimulatedCamera` presents both cases.
- [x] Task 2.3: Core: report it in capture and preview metadata.

Phase 2 notes: metadata `black_level` (int or `None`) and `black_level_source`
(`"node"`, `"simulated"` or `None`); `PreviewFrame` carries both. The node is read at
each capture. Phase 3 should make it `None` when gamma or a LUT changes levels.

## Phase 3: Processing settings

- [x] Task 3.1: Fake: the processing nodes, with the couplings and resets the probe
  found.
- [x] Task 3.2: Settings and their metadata recording; measure the cost per capture.
- [x] Task 3.3: If needed: keep the app's values across a `pixel_format` change (#47's
  piece).

Phase 3 notes:
- Settings under node names; each value read-only until its switch allows. `black_level`
  is `None` while `GammaEnabled` or `LUTEnable` is on.
- **Cost per capture** (fake node accesses): the first capture after a setting write
  reads processing, 32 accesses on a 31S4C in RGB8 and 24 on a 50S5M in Mono16. After
  that, 6: `BlackLevel` and the auto-picked `Sharpness`. At the probe's per-node times,
  that's about 3 ms per capture through Aravis and 0.2 ms through Spinnaker and GenTL,
  and 16 or 1 ms on the first. Phase 5 measures it on hardware.
- Task 3.3 isn't needed (decision): settings read the camera each time, and the
  recorded processing is read again after every setting write, a format change included.

## Phase 4: Chunk data (#56)

- [x] Task 4.1: Fake: chunks, including frames with a chunk missing.
- [x] Task 4.2: Contract: a frame's exposure and start time come from chunks where
  offered. The existing guess stays for cameras without them.
- [x] Task 4.3: Core and backends: turn chunk mode on and read the chunks, per the
  probe's results for each backend.

Phase 4 notes:
- `Buffer.chunks()` on every backend, in the backend contract. Chunk mode goes on in
  `_configure`, before acquisition starts, with only `CHUNKS` enabled; a refusal is
  logged and the camera opens without it.
- Frames take `exposure_time` (and their start time), `gain` and `black_level` (source
  `"chunk"`) from their chunks, falling back to the nodes for any that's missing.
  `tests/test_genicam_chunks.py` runs this through all four backends' fakes.
- GenTL attaches each buffer with `size_filled`; checked only against the fake. Phase 5
  checks it, and the in-flight dating, on hardware.

## Phase 5: Hardware and docs

- [x] Task 5.1: Run the hardware suites on the 50S5M, the 31S4C and the IDS, including
  #53 (timing contract on the 31S4C in Mono16 and RGB8).
- [x] Task 5.2: Update the docs:
  - `docs/guide.md`
  - `docs/exposure.md`
  - `spinnaker.md` (its "Not exposed" list)
  - `usb3-vision.md`
  - `ids-u3-36p0xcp.md`
  - the GenICam onboarding checklist
- [x] Task 5.3: File follow-up issues; close #42, #53 and #56 with the PR. Filed #63
  (LUT tables), #64 (CM3 black level at high gain), #65 (31S4C gamma through Mono8) and
  #66 (IDS frame at the old exposure). The closes go in the PR.

Phase 4 approved by the maintainer, 2026-12-08.

Phase 5 notes:
- **Scope (maintainer):** one camera per model, and only what this track changed: the
  whole Aravis suite on the 50S5M, then the new checks on each backend and the timing
  contract on the 31S4C. Not the whole suite per camera and backend.
- **Fixed from the runs:** Aravis's missing `<Inc>` on the CM3's `Sharpness` broke
  `settings()`; a frame beginning after a write at the old exposure was let through once
  dated by its chunk, so under `not_before` a chunk exposure off the held one is stale.
- **#53:** the timing contract passes on the 31S4C in both formats with signal ratios
  below 75 % of full scale; the sensor flattens above about 80 %.
- **Processing cost per capture:** 1.6–6.7 ms through Aravis after the first capture
  (8–17 ms on it), about 1 ms through Spinnaker and GenTL.
- Results in usb3-vision.md (Hardware runs, 2026-12-08). An interrupted full run left
  the 31S4C with auto exposure and gain off; put back from the probe baseline and
  this morning's settings.

## Final Verification

- [x] All acceptance criteria met
- [x] `pytest`, `ruff check .`, `ruff format --check .` pass
- [x] Hardware docs updated
- [ ] Ready for review

---

_Generated by Conductor. Tasks will be marked [~] in progress and [x] complete._
