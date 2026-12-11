# 2026-11-19: CM3-U3-31S4C, three backends

The color Chameleon3 through all three drivers, side by side.

## Setup

This is the color Chameleon3 (`19299005`, listed by Aravis as `01267ABD`, firmware `1.12.3.00`) on the lab Mac, Python 3.12.15, Spinnaker 4.4.0.246 (its GenTL producer for `GenTLCamera`), Aravis 0.8.36, 2026-11-19, on a static scene. [V]

## Results

| | `SpinnakerCamera` | `AravisCamera` | `GenTLCamera` (FLIR's producer) |
|---|---|---|---|
| Hardware tests | 39 passed, 1 skipped | 38 passed, 1 skipped | 38 passed, 1 skipped |
| Every format, 60 frames at 2 ms | all 60/60 | all 60/60 | all 60/60 |
| 12-bit vs `Mono16 >> 4`, correlation | 0.997 | 0.9985–0.9987 | 0.9985 |
| Sensor mosaic (`PixelColorFilter`) in every format | `BayerRG` | `BayerRG` | `BayerRG` |
| Recording white balance per capture, auto `Continuous` / `Off` | 4.9 / 0.8 ms | 6.8–7.2 / 1.2 ms | 4.8 ms / not timed |
| Changing pixel format: the change, then the first fresh frame after asking | 0.13 s, 0.19–0.24 s | 0.14 s, 0.20–0.24 s | 0.13 s, 0.18–0.24 s |
| `link_recoveries` per open and close | about 1 | about 1 in 3 | about 1 |

Frame rates and MB/s matched to the digit on all three ([spinnaker.md](../../hardware/spinnaker.md#pixel-formats)). The YCbCr buffers came with the older `YUV` codes on all three. The preview move test passes, but Bayer previews correlate about 0.85 with their region, near its 0.8 bar ([spinnaker.md](../spinnaker/2026-11-19-cm3-u3-31s4c.md)).
