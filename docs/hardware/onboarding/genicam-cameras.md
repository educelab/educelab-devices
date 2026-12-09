# Onboarding a GenICam camera model

Run this for every new GenICam camera model (Spinnaker, Aravis or GenTL) before a rig
relies on it. Each step ends in something recorded in the model's doc,
`docs/hardware/<model>.md` (a row in [README.md](../README.md)'s index), marked
**verified**, **assumed** or **unknown** as the README describes, with the firmware and
date. A step that can't be run is recorded as **unknown**, with what would settle it.

Work in a still, dim scene under steady light (the XLC2, not daylight), with auto
exposure and gain off. `el-devices genicam` captures and reports; the probe in the
`cm3-exposure_20261120` track's `probe/` folder measures exposure limits and signal.

1. **Pixel formats and packing.** List `pixel_format`'s choices, and capture one frame
   in each. Done when each format is recorded as shaped by the driver or not, with its
   bit depth and alignment (Mono16 left- or right-aligned, how a packed format unpacks),
   checked against a known level.
2. **Saturation.** Overexpose in each deep format. Done when `full_scale` (the value
   saturated pixels read, e.g. 65504 for the CM3's Mono16) is recorded per format and
   matches what the driver reports.
3. **Gain units and steps.** Write gains across the range and read them back. Done when
   the unit (dB or a linear factor), range, and the values the camera keeps are
   recorded, and signal follows gain (a 6 dB step doubles it).
4. **Throughput ranges.** For each format, read `throughput_limit`'s range and step, and
   stream two cameras on one link. Done when each format's range is recorded, with
   whether the limit counts bytes or bits, whether a format change resets it, and the
   largest share that streams without incomplete frames beside another camera.
5. **Trigger response and timestamps.** Switch `trigger` both ways and capture on each.
   Done when the switch times, the trigger-to-frame turnaround, whether the first
   trigger is missed, the timestamp source (latch or arrival), and which moment the
   device timestamp marks are recorded.
6. **Frame-rate behavior.** For each rate mode the camera has, and under the trigger,
   read `exposure_time`'s maximum after each of: a format change, a smaller region,
   a throughput limit, and a trigger switch. Done when every write that moves the
   ceiling is recorded with its numbers, and every silent cut (the node reading less
   than written, or signal less than expected) is found. Only then add the model to
   `RATE_MODELS` (`cameras/_timing.py`), so it offers `frame_rate`. The driver handles
   two kinds of rate: SFNC's automatic mode with an enable switch (the CM3s), and a
   rate the camera lowers itself and never raises (IDS cameras); a model with neither
   needs driver work first.
7. **Black level.** Cap the lens and capture dark frames in each format at 0 dB, then
   at a high gain and a long exposure. Done when the rule from the `BlackLevel` node to
   a dark pixel's counts is recorded per format (the CM3's is a % of 4096 codes, the
   IDS's counts), with how it moves with gain, exposure and binning, and whether gamma
   or a LUT moves it. Only then add the model to `_BLACK_LEVEL_RULES`
   (`cameras/_genicam.py`); until then frames report `black_level` as `None`.
8. **Chunk data.** Open the camera and capture: the driver turns chunk mode on where
   the camera has it. Done when it's recorded whether each backend reads the
   `ExposureTime`, `Gain`, `BlackLevel` and `Timestamp` chunks (frames report
   `black_level_source` `"chunk"`), whether `ChunkModeActive` writes while acquiring,
   and what it costs in frame rate. A model without chunks keeps the driver's guess at
   a frame in flight at an exposure change ([exposure.md](../../cameras/exposure.md)).
9. **The hardware tests.** Run `pytest -m hardware` for each backend the model is used
   through, with the timing contract (`tests/contracts/genicam_timing.py`). Done when
   every test passes, or each failure is explained in the doc and filed as an issue.
