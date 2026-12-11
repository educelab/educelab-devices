# 2026-11-09: GenTL buffer events on macOS (#32)

How FLIR's producer hands out buffers and counts link events, probed for the stall in [issue #32](https://github.com/educelab/educelab-devices/issues/32).

## Setup

- Host: macOS 27.0.1, Spinnaker 4.4.0.246 and its GenTL producer, Python 3.13, genicam 1.6.0.
- Camera: CM3-U3-50S5M `20305122` (and `20305113` for the link nodes); the report ran on all five.

## Results

- **`EventManagerNewBuffer.buffer` is a new wrapper on every read**, even read twice without an update, and is never the object `announce_buffer` returned.

    - Each wrapper stays bound to its own buffer. Four wrappers held across later updates kept their contexts (2, 3, 0, 1) and frame IDs (34–37).
    - Requeueing a wrapper returns its buffer to the input pool. Compare buffers by `context`, never by identity.
- **`NewestOnly` leaves at most one frame waiting** (`num_awaiting_delivery` 1, one event queued), however long the host waits. In 30 grabs 250 ms apart, `grab()` never found an older frame to requeue, and all four buffers were queued again after each.
- **Holding every buffer starves the stream.** With all four held, no event came in 1 s, and `num_underrun` stayed 0.
- **Link nodes.**

    - There is no `DeviceLinkSpeed` or `DeviceLinkCurrentThroughput`. The camera names its speed in `U3VCurrentSpeed` (SuperSpeed on `20305122` and `20305113`), and the producer's device node map in `DeviceCurrentSpeed`. `link_speed` reads the former as 625 MB/s.
    - `DeviceMaxThroughput` is 180.864 MB/s.
    - The camera also counts `TransmitFailureCount` (0 on both, reset by `TransmitFailureCountReset`) and `USB3LinkRecoveryCount` (6 and 1). `20305122`'s count rose from 5 to 6 between two opens a minute apart, so it may count reconnects as well as errors.
- **The report, five cameras** (`el-devices genicam --backend gentl --pixel-format Mono8 --exposure min --throughput-limit 80 --frames 100`, twice): 100/100 from every camera, no stall.

    - The producer's received rate (`frames_started` over the run) matched the frame-ID streaming rate on every camera (for example 8.7 and 8.8, 15.0 and 15.0 frames/s). Frame IDs therefore count every frame sent through this producer.
    - `USB3LinkRecoveryCount` rose by one at each open (`20305122`: 6, 7, 8) and never during a run. Only a rise during a run points at the link.
    - `underruns` and `transmit_failures` stayed 0.
    - `frames_delivered` can exceed the captures (199 for 100), since the core discards stale frames.
- **Stream counters.** `num_started` follows the frame ID (frame 7 at 8 started), so it counts every frame the producer received, including those `NewestOnly` discarded. `num_delivered` counts only frames handed to the host.

Loading the producer makes genicam print five lines such as "GenTL producer does not implement DSGetNumFlows" to stderr, one for each optional GenTL 1.6 function the producer lacks. They are harmless. The driver logs them at debug level instead of letting them reach the console.
