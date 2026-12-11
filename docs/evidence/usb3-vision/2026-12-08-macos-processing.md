# 2026-12-08: processing, black level and chunks on macOS (camera-processing_20261207)

Hardware runs for on-camera processing, black level and chunk data, on all three backends.

## Setup

These runs used the lab Mac (Python 3.12.15, Aravis 0.8.36, Spinnaker 4.4.0.246 and its GenTL producer), with one camera per model: the CM3-U3-31S4C `01267ABD` (`19299005`), the CM3-U3-50S5M
`0135BAD4` (`20298452`) and the IDS, under room light and the lab lights. [V for each
point]

## Results

- **Whole Aravis suite on the 50S5M:** 47 of 48 passed. The one failure was a frame
    beginning after a write at the old exposure (see [spinnaker.md](../../hardware/spinnaker.md#chunk-data)).
- **The timing contract on the 31S4C ([#53](https://github.com/educelab/educelab-devices/issues/53))** passed, 8 of 8 in `Mono16` and in `RGB8`,
    once signal ratios left out pixels above 75 % of full scale. Its response flattens
    above about 80 %: four times the exposure read 3.28–3.80 times the signal there, and 4.02–4.09
    below, at 12.5 to 500 ms ([spinnaker.md](../../hardware/spinnaker.md#settings)).
- **Chunks, on every backend:** frames carry `black_level_source` `"chunk"` and the
    exposure and gain set, through Aravis (both CM3s), Spinnaker and GenTL (the 50S5M).
    GenTL's `ChunkAdapterU3V` with `size_filled` works. The IDS has no chunks, and reports
    `"node"`.
- **The exposure after a write:** set 5 ms, capture, set 50 ms, capture without `not_before`, 12 times.

    - All 12 frames were the one waiting from before the write, and reported 5 ms.
    - Their signal over a 50 ms frame's, per reported second, was 0.73–0.95 by camera, format and
        backend, steady within each run. A frame misreported by the other exposure would read
        0.1 or 10.
- **Processing switches** are recorded in frames on both CM3s, in the format with the
    most of them (the 31S4C's YCbCr, all six; the 50S5M's `Mono12Packed`, gamma,
    sharpening and defect correction). Turning gamma or the LUT on makes
    `black_level` `None`.
- **What recording processing costs a capture** is the metadata reads for processing and
    black level, median of 10:

    | Camera, backend, format | First capture after a write | Then |
    |---|---|---|
    | 50S5M, Aravis, `Mono12Packed` | 8.2 ms | 1.6 ms |
    | 31S4C, Aravis, `YCbCr422_8_CbYCrY` | 16.9 ms | 6.7 ms |
    | 50S5M, Spinnaker, `Mono12Packed` | 1.0 ms | 0.9 ms |
    | 50S5M, GenTL, `Mono12Packed` | 0.9 ms | 0.9 ms |

    That is small beside the capture: 168 ms for the 50S5M, 500 ms for the 31S4C at their
    exposures.

- **The CM3's `Sharpness` has no `<Inc>` through Aravis** ([How the drivers differ](../../hardware/usb3-vision.md#how-the-drivers-differ-from-aravis-and-gentl)).
    That broke `settings()` in every sharpening format until the driver took 1.
