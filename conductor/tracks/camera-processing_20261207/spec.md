# Specification: On-Camera Processing, Black Level and Chunk Data

**Track ID:** camera-processing_20261207
**Type:** Feature
**Created:** 2026-12-07
**Status:** Draft

## Summary

GenICam frames say how they were made: their black level in DN, the on-camera
processing applied to them, and, where the camera sends chunk data, the exposure each
frame actually used. From issues #42 and #56. #53's hardware run joins the end-of-track
batch.

## Context

- **pgs-scan needs each frame's black level.** Its exposure solve needs each mono frame's
  pedestal in DN. Today it measures this from a lights-off frame, and room light got in
  when that frame was taken at the capture's exposure (#42, comment).
- **The rig's cameras can change.** Today it has five mono CM3-U3-50S5Ms (it used to have
  31S4Ms), and it can take any camera. A model nobody has measured must still work, and
  its frames must say the black level is unknown.
- **What's known about BlackLevel:**
  - It is a percentage, and it doesn't scale to DN in proportion: on the 50S5M in Mono16,
    0 % gave 16 counts and 12 % gave 7552.
  - The camera opens at 5.859 %. On the 31S4C that reads 3840 in 16 bits and 15 in 8.
  - pgs-scan read a median of 3856 in Mono16 on its rig.
  - On the IDS, `BlackLevel` is 0.0 and `BlackLevelAuto` is fixed at
    `ContinuousWithOffset`.
- **On-camera processing goes unreported (#42).** The 31S4C's saturation, gamma, hue,
  sharpness, LUT and defect correction change `RGB8` and YCbCr frames. The driver leaves
  them as it finds them and doesn't show what they are. The 50S5M sharpens `Mono16` and
  offers only `SharpnessEnabled`.
- **Chunk data could replace a guess (#56).** On the CM3 through Aravis, chunks report
  each frame's `ExposureTime`, `Gain` and `BlackLevel`. Today the core guesses which
  exposure the frame in flight used (`Timing.exposure_in_flight`), and misdated the first
  frame after a write in 5 of 12 trials. The IDS has no chunks through Aravis. Chunks
  haven't been checked through PySpin or GenTL.
- **The core is shared.** The Spinnaker, Aravis and GenTL backends all use it (ADR 0006),
  so each change reaches all three.

## User Story

As a developer of an acquisition app (pgs-scan first), I want each frame to report its
black level, the processing applied to it, and the exposure it used, so that I can turn
pixels into measurements without dark frames, guesswork or another program's leftover
settings.

## Acceptance Criteria

- [ ] **`black_level` metadata.** Every captured and preview frame carries `black_level`
  in DN for its pixel format, beside `full_scale`, and says where the value came from.
  - Where the driver can't find it, the frame says the value is unknown rather than
    guessing.
  - The probe settles where the value comes from and how the BlackLevel setting is
    handled.
- [ ] **Processing settings.** The 31S4C's on-camera processing is offered as settings:
  saturation, gamma, hue, sharpness and its auto mode, and defect correction. The LUT's
  enable switch is offered too, if the decision stop keeps the LUT in scope.
  - Auto modes keep their native names (`SaturationAuto`, `SharpnessAuto`); #52 decides
    `AUTO` later.
  - Couplings such as gamma being writable only while `GammaEnabled` is on are handled
    inside the setting.
- [ ] **Processing in metadata.** Frame metadata records the processing a frame went
  through, at a cost per capture that's measured and recorded.
- [ ] **Chunk exposure (#56).** On cameras and backends where chunks work, frames take
  their exposure (and gain and black level, if the decision stop says so) from chunk
  data, and their start time from it. Cameras without chunks keep the current guess.
- [ ] **A pixel format change can't lose settings.** If the probe shows a `pixel_format`
  change resets processing nodes, the driver keeps the app's values across it. This
  takes #47's piece for pixel-format changes.
- [ ] **Simulators and contracts.** The fake GenICam camera and `SimulatedCamera` present
  all of the above, and the camera contracts cover them.
- [ ] **Docs.** `docs/guide.md`, `docs/exposure.md`, `spinnaker.md`, `usb3-vision.md` and
  `ids-u3-36p0xcp.md` record what was learned. The GenICam onboarding checklist gains a
  chunk check and a black-level step. That step finds where a new model's black level
  comes from, checks it against a dark frame, and decides whether the model needs its
  own entry.
- [ ] **Hardware runs.** The hardware suites pass on the 50S5M, the 31S4C and the IDS,
  including #53's timing contract on the 31S4C in Mono16 and RGB8.

## Dependencies

- **Code:**
  - `cameras/_genicam.py`: descriptors, frame metadata, and `full_scale`/`_SATURATION`
  - `cameras/_timing.py`: `exposure_in_flight`
  - the three backends
  - `cameras/simulated.py`
  - the shared fake GenICam camera
  - `tests/contracts/`
- **Hardware:**
  - a CM3-U3-50S5M, the CM3-U3-31S4C and the IDS U3-36PxXCP
  - a known USB 3 cable
  - a dim, still scene for the probe and the final batch
- **Tracks:** none open.

## Out of Scope

- **Moving the native auto modes onto `AUTO`** (#52, #16).
- **The rest of #47's single acquisition path,** and the vendor adapters (#46).
- **`YCbCr411_8_CbYYCrYY`** (#43).
- **Restoring the throughput limit after a format change** (#51), unless the #47 piece
  makes it free.
- **Writing LUT tables,** unless the decision stop brings it in. Exposing the LUT's
  enable switch is in scope.
- **Black level for gphoto2 bodies.** Their frames say it's unknown.
- **Chunks other than exposure, gain, black level and timestamp.**

## Technical Notes

- **The black level should come from the camera or the frame, not a table.** Whether a
  model needs its own entry in a per-model table, like `_SATURATION`, is decided when
  that model is onboarded. It isn't assumed from the lab's current cameras. The probe
  looks for sources that work for any model, and the decision stop picks the default.
  Candidates:
  - **A raw or integer node behind the BlackLevel percentage,** in ADC codes. 5.859 %
    reads 3840 = 240 × 16 in Mono16, which suggests 240 codes of the 12-bit ADC.
  - **Chunk `BlackLevel`,** converted by a rule that holds across formats.
  - **Pixels the sensor masks from light,** if any camera sends them, or anything in a
    frame's trailer.
  - **A dark frame the driver takes itself,** at the shortest exposure, when the app asks
    for one or the black level changes.

  Whatever the source, the decision stop also settles how a BlackLevel other than the
  one the camera opens at is handled.
- **Processed formats.** In `RGB8` and YCbCr, gamma and the LUT change the pedestal, so
  the black level there may be known only while processing is at identity.
- **Chunk mode is turned on at `open()`,** before acquisition starts, if the probe
  shows `ChunkModeActive` can't be written while acquiring. A chunk value that's
  missing on a frame falls back to today's behavior and doesn't raise.
- **Metadata cost.** As with the white balance ratios: values the driver wrote itself
  are kept rather than read again, and under an auto mode they're read for every frame.

---

_Generated by Conductor. Review and edit as needed._
