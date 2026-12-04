# Timing settings are held, not just written

The GenICam core treats `exposure_time` and `frame_rate` as requests it holds, not values it writes once. After every change that can move the frame period (the exposure, the pixel format, the image size, the throughput limit, the trigger, the rate itself, and starting or restarting acquisition) it fits the frame rate to the exposure and reads the exposure back. Where the camera cut it but allows it, the exposure is written again. Where the camera can't keep it, the change that caused the cut is undone and raises `CommandRejected`, so the camera never sits in a state other than the one asked for. We chose this because cameras cut exposures silently: on the CM3-U3-50S5M a switch to Mono8, a smaller image or a lower throughput limit shortened a long exposure with no error, while `exposure_time`'s range had allowed it, and the IDS U3-36PxXCP-M cut a 1.5 s exposure to 0.66 s on its software trigger. Frames then carried an exposure they didn't integrate (cm3-exposure_20261120).

`frame_rate` is offered only on models whose rate behavior was verified on hardware, and on those the driver sets the rate itself rather than leaving the camera's automatic rate running. Its default is `AUTO`: the fastest rate the exposure allows. `AUTO` is a value a setting takes when the library chooses, by a rule the setting documents; only settings that declare `accepts_auto` take it, and a setting in that state reads `AUTO`. It is not an alias for a camera's auto node: `frame_rate = AUTO` is not the CM3's `AcquisitionFrameRateAuto`. A canonical setting takes `AUTO` only where the rule holds across cameras.

## Considered Options

- **Read back and report, without undoing**: callers would have to check every write, and the camera would sit cut until they did.
- **Leave the camera's automatic rate running and cap the exposure at its period**: every silent cut on the CM3s came from that rate, and a long exposure would need the caller to manage rate modes per model.
- **Hold the whole image's rate in preview** (the previous preview behavior): kept the exposure, but ran every small region at the whole image's rate, and left captures unprotected.
- **`None` for "fastest"**: `None` already means a state a setting can't express, and `set_setting` can't take it.
- **A separate method per automatic mode** (`set_frame_rate_auto()` and the like): grows the interface for each mode, where one value works through `set_setting`.

## Consequences

- A write that used to succeed silently can now raise `CommandRejected`, naming the change and the exposure it would have cut.
- Timing writes cost a few node reads more, and on the CM3 a rate fit.
- Moving `ExposureAuto`, `GainAuto` and white balance onto `AUTO` is #52.

## Amendments

*Amended 2026-12-04.* Under auto exposure the CM3's rate is switched off rather than left to the camera's automatic rate, and the throughput limit is a ceiling that preview may lower to keep a capture's auto-exposure reach (ADR 0009).
