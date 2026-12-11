# 2026-11-09: GenTL stall runs on Windows, five cameras

The stall of one free-running camera, and 100 more runs trying to bring it back.

## Setup

These runs followed the stall probed under [GenTL on macOS](2026-10-22-macos-gentl.md). They used the Windows rig (`DESKTOP-Q940IU7`, Python 3.12.10, genicam 1.6.0, FLIR's GenTL producer) with five CM3-U3-50S5M on one Acroname hub. Each run was `el-devices genicam --backend gentl --pixel-format Mono8 --exposure min --throughput-limit 80 --frames 100`. [V] for each point below:

## Results

- **The stall.** In one of eight runs on 0.4.0, `20305113` delivered 3 frames, then none. 97 captures timed out at 5 s each, about 8 minutes, with no incomplete frames from any camera.

    - The other four captured 100/100 at 80.4 MB/s each, 322 MB/s together.
    - A new process a minute later opened the camera fine.
    - Before those runs it had enumerated at USB 2 and been replugged.
- **No stall in 90 more runs** with the stream counters in the report: 80 through GenTL (`20305113` opened last in 10, first in 70, including 10 with the order forced by `--serial`) and 10 through Spinnaker.

    - Every camera captured 100/100 in every run, with `link_speed` 625 MB/s and no transmit failures, link recoveries or underruns.
    - At the original rate of 1 in 8, 80 clean GenTL runs would happen about once in 40,000 tries, so something about the first session mattered.
- **Not the host's buffers.** Every announced buffer was queued again after each run, and the producer's received rate (`frames_started`) matched the frame-ID rate within 0.3 frames/s. See [Buffer events](2026-11-09-macos-gentl-buffer-events.md) for why `grab()`'s buffer handling can't lose one.
- **The link carried 286–345 MB/s** through GenTL and 331–341 MB/s through Spinnaker, short of the 402 MB/s the caps allow. Which cameras got less moved between runs. See [Sharing a USB link](../../hardware/usb3-vision.md#sharing-a-usb-link).
- **With `StreamStalled` and `restart_acquisition()`** (`20305113`, both backends): `force-stall.py` executed `AcquisitionStop` behind the driver's back.

    - One more frame arrived. The next capture raised `StreamStalled` after its 2 s timeout, carrying the counters.
    - Through Spinnaker the message is Spinnaker's own ("Failed waiting for EventData on NEW_BUFFER_DATA event", GenTL error -1011).
    - `restart_acquisition()` then brought frames back: 10 of 10, with frame IDs and GenTL's stream counters starting again from 0.
- **Ten more runs on that code** at 80 MB/s, in the original order (`20305113` last): all ok, 321.7–326.4 MB/s together. `20305122` and `20298479` were squeezed to 43–52 MB/s. **Ten at 64 MB/s:** all ok, every camera at 65.3 MB/s in every run.
- **The same at Mono16**, ten runs each: all ok at both caps. At 80 MB/s: 250 ms all-camera median, `20298452` and `20305113` at 40.2 MB/s. At 64 MB/s (60.288): 333 ms, every camera at 60.3 MB/s.
- **Logs** are on the lab's PNY drive: `gentl-stall/`, `gentl-stall-re/`, `gentl-stall-p3/`, `gentl-stall-mono16/` and `hw-logs/force-stall-*.txt`. The scripts are in `conductor/tracks/_archive/gentl-stall_20261109/`.
