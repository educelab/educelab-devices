# Onboarding a GenICam camera model

Run this checklist for every new GenICam camera model (Spinnaker, Aravis or GenTL) before a rig relies on it. Allow a session of bench work: most steps need captures and some need two cameras.

Each step ends in something you record in the model's doc, `docs/hardware/<model>.md` (the models are indexed in the [hardware README](../README.md)). Mark each finding **verified**, **assumed** or **unknown** as the README describes, with the firmware and the date. If you can't run a step, record it as **unknown**, with what would settle it.

## Before you start

- Work in a still, dim scene under steady light (the [XLC2](../xlc2.md), not daylight), with auto exposure and gain off.
- `el-devices genicam` captures frames and reports on them. `el-devices genicam --backend <backend> --frames 0` lists the cameras with their serials and the model string each reports (`DeviceModelName`).
- The probe at `conductor/tracks/_archive/cm3-exposure_20261120/probe/probe.py` measures exposure limits and signal. Run it as `python conductor/tracks/_archive/cm3-exposure_20261120/probe/probe.py nodes --serial <serial>`; its docstring lists the other checks.
- Keep a running log of findings as you go, then write them into `docs/hardware/<model>.md`.

## Steps

1. **Pixel formats and packing.** List the choices of `pixel_format`, and capture one frame in each.

    - Record: whether the driver shapes each format, its bit depth and its alignment (Mono16 left- or right-aligned, how a packed format unpacks), checked against a known level.
2. **Saturation.** Overexpose in each deep format.

    - Record: `full_scale` per format (the value saturated pixels read, for example 65504 for the CM3's Mono16), and that it matches what the driver reports.
    - If the camera saturates below the format's top, add a `(model, pixel_format)` entry to `_SATURATION` (`cameras/_genicam.py`). Without one, the driver assumes the top.
3. **Gain units and steps.** Write gains across the range and read them back.

    - Record: the unit (dB or a linear factor), the range, and the values the camera keeps. Check that signal follows gain (a 6 dB step doubles it).
4. **Throughput ranges.** For each format, read the range and step of `throughput_limit`, and stream two cameras on one link.

    - Record: each format's range; whether the limit counts bytes or bits; whether a format change resets it; and the largest share that streams without incomplete frames beside another camera.
5. **Trigger response and timestamps.** Switch `trigger` both ways and capture on each.

    - Record: the switch times; the trigger-to-frame turnaround; whether the first trigger is missed; the timestamp source (latch or arrival); and which moment the device timestamp marks.
6. **Frame-rate behavior.** For each rate mode the camera has, and under the trigger, read the maximum of `exposure_time` after each of these: a format change, a smaller region, a throughput limit, and a trigger switch.

    - Record: every write that moves the ceiling, with its numbers. Find every silent cut (the node reading less than you wrote, or less signal than expected).
    - Then add the model to `RATE_MODELS` (`cameras/_timing.py`), so it offers `frame_rate`. The key is the model string the camera reports (`DeviceModelName`, as `el-devices genicam --frames 0` lists it).
    - The driver handles two kinds of rate. One is SFNC's automatic mode: the camera needs `AcquisitionFrameRateAuto`, `AcquisitionFrameRate` and an enable node (`AcquisitionFrameRateEnabled` or `AcquisitionFrameRateEnable`), as the CM3s have. The other is a rate the camera lowers itself and never raises, which the driver assumes for IDS cameras (`DeviceVendorName`). A model with neither needs driver work first.
7. **Black level.** Cap the lens and capture dark frames in each format at 0 dB, then at a high gain and a long exposure.

    - Record, per format: the rule from the `BlackLevel` node to a dark pixel's counts (the CM3's is a percentage of 4096 codes, the IDS's is counts); how it moves with gain, exposure and binning; and whether gamma or a lookup table (LUT) moves it.
    - Then add the model, keyed by its model string, to `_BLACK_LEVEL_RULES` (`cameras/_genicam.py`) with `"percent"` (the node is a percentage of 4096 codes) or `"counts"` (the node is counts of the current format). Until then, frames report `black_level` as `None`.
8. **Chunk data.** Open the camera and capture. The driver turns chunk mode on where the camera has it.

    - Record: whether each backend reads the `ExposureTime`, `Gain`, `BlackLevel` and `Timestamp` chunks (frames then report `black_level_source` `"chunk"`); whether `ChunkModeActive` writes while acquiring; and what chunk mode costs in frame rate.
    - A model without chunks keeps the driver's guess at a frame in flight at an exposure change ([exposure.md](../../cameras/exposure.md)).
9. **The hardware tests.** Run `pytest -m hardware` for each backend the model is used through, with the timing contract (`tests/contracts/genicam_timing.py`). The tests are `tests/test_aravis_hardware.py`, `tests/test_gentl_hardware.py` and `tests/test_spinnaker_hardware.py`. Set the camera's serial in `ARAVIS_SERIAL`, `GENTL_SERIAL` or `SPINNAKER_SERIAL`, or the first camera found is used.

    - Done when every test passes, or you have explained each failure in the doc and filed it as an issue.
