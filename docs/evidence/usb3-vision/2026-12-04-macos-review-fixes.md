# 2026-12-04: review fixes on macOS (cm3-exposure_20261120)

Hardware checks of the [#55](https://github.com/educelab/educelab-devices/issues/55) review fixes.

## Setup

- As [2026-12-03](2026-12-03-macos-timing.md), with a dimmer scene (gain 0, Mono8).
- Camera: CM3-U3-50S5M `0135D4E2` (`20305122`) through Aravis.

## Results

- **A refused limit write is undone.** With `frame_rate` held at 30, `throughput_limit =
    40` was refused ("would leave frame_rate 30.0 unheld; left at 180.864").

    - The limit read 180.864 again, frames came every 33.35 ms, and three were lost to the write and
        its undo.
    - The CM3 has no `DeviceLinkThroughputLimitMode` through Aravis. Undoing a
        write that switched the limit on is therefore tested only on the fake.
- **Only a lowered limit changes how a timeout reads.** Of 16 writes, the 8 that
    lowered the limit marked a timeout before the next frame as the limit's doing. The
    8 that raised it didn't.
- **The frame already begun arrives before the silence.**

    - After a lowered limit at a 5 ms
        exposure, the first frame had ended 2–4 ms before the write returned. The next came
        325 ms later at 50 MB/s, and 3 s later at 5 MB/s ([spinnaker.md](../../hardware/spinnaker.md#hazards)).
    - That first frame cleared the mark, so a capture timing out in the silence raised
        `StreamStalled` (6 of 6).
    - Fixed: the mark now stays until a frame that began after
        the write arrives. The same captures raised `DeviceTimeout` naming the limit
        (5 of 5). Captures still deliver the frame already begun; only the error changed.
- **A timeout shorter than the frame period still reads as a stall.** At 5 MB/s a frame
    takes about 1 s to send, and a capture with a 0.5 s timeout raised `StreamStalled`
    between healthy frames. Only the exposure is compared with the timeout ([#57](https://github.com/educelab/educelab-devices/issues/57)).
