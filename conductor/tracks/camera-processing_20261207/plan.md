# Implementation Plan: On-Camera Processing, Black Level and Chunk Data

**Track ID:** camera-processing_20261207
**Spec:** [spec.md](./spec.md)
**Created:** 2026-12-07
**Status:** [~] In Progress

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
- [~] Task 1.2: Run it on the three cameras through each backend available on the lab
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
- [ ] Task 1.3: Write up the results here under Probe results, and in the hardware docs.

### Decision stop

- Where the black level comes from, its metadata form, and how BlackLevel writes are
  handled.
- Which processing settings are offered and under which names, and whether writing LUT
  tables comes into scope.
- Whether gain and black level also come from chunks.
- Whether #47's piece for pixel-format changes is needed.

## Phase 2: Black level

- [ ] Task 2.1: Fake: model the black level the way the probe found it (nodes, chunks or
  pixels).
- [ ] Task 2.2: Contract: every frame has `black_level` and its source, or says it's
  unknown; `SimulatedCamera` presents both cases.
- [ ] Task 2.3: Core: report it in capture and preview metadata.

## Phase 3: Processing settings

- [ ] Task 3.1: Fake: the processing nodes, with the couplings and resets the probe
  found.
- [ ] Task 3.2: Settings and their metadata recording; measure the cost per capture.
- [ ] Task 3.3: If needed: keep the app's values across a `pixel_format` change (#47's
  piece).

## Phase 4: Chunk data (#56)

- [ ] Task 4.1: Fake: chunks, including frames with a chunk missing.
- [ ] Task 4.2: Contract: a frame's exposure and start time come from chunks where
  offered. The existing guess stays for cameras without them.
- [ ] Task 4.3: Core and backends: turn chunk mode on and read the chunks, per the
  probe's results for each backend.

## Phase 5: Hardware and docs

- [ ] Task 5.1: Run the hardware suites on the 50S5M, the 31S4C and the IDS, including
  #53 (timing contract on the 31S4C in Mono16 and RGB8).
- [ ] Task 5.2: Update the docs:
  - `docs/guide.md`
  - `docs/exposure.md`
  - `spinnaker.md` (its "Not exposed" list)
  - `usb3-vision.md`
  - `ids-u3-36p0xcp.md`
  - the GenICam onboarding checklist
- [ ] Task 5.3: File follow-up issues; close #42, #53 and #56 with the PR.

## Final Verification

- [ ] All acceptance criteria met
- [ ] `pytest`, `ruff check .`, `ruff format --check .` pass
- [ ] Hardware docs updated
- [ ] Ready for review

---

_Generated by Conductor. Tasks will be marked [~] in progress and [x] complete._
