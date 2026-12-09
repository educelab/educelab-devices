# IDS U3-36P0XCP-M-GL (uEye XCP, USB3 Vision)

This is the lab's first USB3 Vision camera that isn't a FLIR. Two generic GenICam drivers run it: `AravisCamera` (`educelab.devices.cameras.aravis`) and `GenTLCamera` (`educelab.devices.cameras.gentl`). [usb3-vision.md](usb3-vision.md) explains how they work and what they add on top of Aravis and GenTL. The [setup guides](../setup/index.md) install their libraries. This page covers the camera itself.

We observed everything here on one unit (serial `4110091493`, firmware `3.90.27889`). We used the lab Mac (macOS 27, arm64) through Aravis 0.8.36 on 2026-10-22, unless marked otherwise. The [README](README.md#how-sure-we-are) explains what **verified**, **assumed** and **unknown** mean.

## Start here

1. Plug the camera into a USB 3 port. It doesn't work on USB 2.0 ([Transport](#transport)).
2. Run the [manual check](#manual-check) to confirm the camera works on your machine.
3. Pick the backend for your platform: Aravis on macOS, GenTL on Windows, either on Linux ([Transport](#transport)).
4. Never set `TLParamsLocked` ([Hazards](#hazards)). If the camera stops streaming, power-cycle it ([State and recovery](#state-and-recovery)).
5. Expect a few limits: gain comes in fixed steps ([Nodes](#nodes)), there are two pixel formats ([Pixel formats](#pixel-formats)), and frames are dated by arrival unless you use software trigger ([Timestamps](#timestamps)). Long exposures need care ([Frame rate](#frame-rate)).

## Identity

- **Model.** IDS sells it as the U3-36P0XCP-M-GL (monochrome, glass lid). The camera reports its model as `U3-36PxXCP-M` and its vendor as `IDS Imaging Development Systems GmbH`. Verified.
- **Firmware.** This unit runs `3.90.27889`, read from `DeviceFirmwareVersion` (the driver's `info.firmware_version`). Verified.
    - IDS lists uEye+ firmware 3.94 with IDS peak 26.06, from its manual pages. Assumed.
    - We found no changelog, and the lab has chosen not to update.
    - Updating needs IDS peak's tools, which run on Linux and Windows only.
- **On the host.** The USB vendor ID is `1409`. Aravis's device ID is `IDS Imaging Development Systems GmbH-1409f4fb04e5-4110091493`. Aravis and the driver both report serial number `4110091493`, the same serial the camera's `DeviceSerialNumber` gives. Verified.
- **Sensor.** The sensor is 5136 × 3856 pixels (`SensorWidth`, `SensorHeight`, equal to `WidthMax`, `HeightMax`). Frames come out at 5112 × 3840. As found, `Width` and `Height` crop the sensor at `OffsetX` = `OffsetY` = 8. Verified (size and shutter).
    - The shutter is rolling: `SensorShutterMode = Rolling`, the only entry. `SensorOperationMode = Default`.
    - You can read the sensor model from the `SensorInformation` node. We haven't recorded it yet.

## Hazards

- **Never set `TLParamsLocked`.** With it set to 1, the camera streams nothing through Aravis until you power-cycle it, even after you clear the flag. The driver leaves it alone, as Aravis's own tools do. Verified.
- **Aravis's USB mode.** The driver uses async mode everywhere. Verified; see [usb3-vision.md](usb3-vision.md#hazards).
    - In sync mode on Linux, frames arrive incomplete.
    - In async mode on macOS, closing the camera once hung forever (in `arv_uv_stream_finalize`). The next session then got only `missing-packets` frames until a power cycle.
    - The driver now waits for an async stream to go quiet before dropping it. After that, 10 open/capture/close cycles and the hardware tests (23 passed, 2 skipped, 2026-10-29) closed cleanly.
- **Bandwidth.** Cap the FLIR cameras' throughput when they share a link with this camera. With five uncapped CM3-U3-50S5M cameras on one hub, this camera got only `size-mismatch` frames. The link carried about 5 × 181 MB/s plus 162 MB/s on one USB 3 upstream link. Verified.
- **Occasional `size-mismatch` frames** (2 of 22 and 4 of 25 frames, in two runs) with only this camera streaming. The cause is **unknown**. The driver drops them as incomplete and takes the next frame.
- **At 280 MB/s or more beside another streaming camera**, nearly every frame is `size-mismatch`. With one CM3-U3-50S5M free-running at 80 on the same hub, 240 MB/s was clean. See [usb3-vision.md](usb3-vision.md#sharing-a-usb-link). Verified 2026-11-23.
- **Exposure writes clamp silently.** The camera accepts an out-of-range `ExposureTime` and clamps it ([Nodes](#nodes)). The driver checks ranges itself, so callers get `ValueError`. Verified.
- **Switching to software trigger silently cuts a long exposure** to about 0.6–0.7 s ([Frame rate](#frame-rate)). The camera makes the cut, so the driver's range check doesn't catch it. Verified 2026-11-23.

## Manual check

The commands below list the cameras, then capture free-running, with software trigger and in 10-bit. The last line runs the hardware tests. Dated runs are below in [Last run](#last-run).

```bash
el-devices genicam --backend aravis --frames 0                 # list cameras
el-devices genicam --backend aravis --serial 4110091493 --frames 20
el-devices genicam --backend aravis --serial 4110091493 --frames 20 \
    --trigger software --exposure 0.005
el-devices genicam --backend aravis --serial 4110091493 --frames 10 \
    --pixel-format Mono10g40IDS                                # 10-bit pixels
ARAVIS_SERIAL=4110091493 pytest -m hardware tests/test_aravis_hardware.py -s
```

### Rig check steps

1. Plug the camera into a USB 3 port (on the rig, Acroname port 6). If it was left wedged, power-cycle it first: `el-devices hub cycle 6`.
2. `el-devices genicam --backend aravis --frames 0` lists it as `4110091493  U3-36PxXCP-M`.
3. Free-running, 20 frames: every frame is captured, with `timestamp offset ... from frame arrivals`.
4. Software trigger, 20 frames: every frame is captured and dated by its trigger. Median capture is about 130 ms, and at most one trigger fires again.
5. Mono10g40IDS, 10 frames: `10-bit pixels`, about 6.7 frames/s.
6. The hardware tests pass: 20 passed, 1 skipped. The multi-camera tests are deselected or skipped when this is the only camera of its model.

## Nodes

This table shows which camera settings the driver reaches and which are missing. Verified with `arv-tool-0.8 -n <id> features` and the hardware tests.

| Setting | Node | On this camera |
|---|---|---|
| `exposure_time` | `ExposureTime` (µs) | Present. Up to 1.999 s at a throughput limit of 162 MB/s or less, less above it (see [Frame rate](#frame-rate)). The camera accepts an out-of-range write and clamps it (asked for less than the minimum, it read 31.7 µs). |
| `ExposureAuto` | none | **Missing.** The driver leaves the setting out. |
| `gain` | `Gain` (factor) | A linear factor, 1 to 8.042 (the node calls it "an amplification factor applied to all pixel values"; the datasheet says "8x"). The camera has only **49 gains**, and rounds a written factor **down** to one of them: steps of 1/16 from 1 to 2, 1/8 from 2 to 4, and 1/4 from 4 to 8.0. 8.0 (18.06 dB) is the top: 8.042, the node's maximum, reads back 8.0. The node reports no increment. Verified 2026-11-04 by writing factors on a grid finer than each step (1/64, 1/32, 1/16) and reading them back; none rounded up. The driver's `gain` offers the 49 as `choices`, in dB (0 to 18.06 dB), and writes each as its exact factor. Use `setting.nearest()` to pick one; `el-devices genicam --gain` rounds to the nearest itself. No `GainAuto`. Verified, 2026-11-04: 395 nm read 0.831 at 971 ms and factor 5, and 0.334 at 1999 ms and factor 1, against 0.342 predicted linearly. |
| `pixel_format` | `PixelFormat` | Mono8 and `Mono10g40IDS` only. Other entries are listed as "Not available". See [Pixel formats](#pixel-formats). |
| `width`, `height` | `Width`, `Height` | 5112 × 3840, matching captured frames. The nodes are writable (`Width` 648 to 5124 in steps of 12, `Height` 2 to 3848 in steps of 2), but the driver reports them read-only and leaves the ROI (region of interest) as found. ROI, binning and decimation behavior: [usb3-vision.md](usb3-vision.md#geometry-roi-binning-decimation). |
| `sensor_width`, `sensor_height` | `SensorWidth`, `SensorHeight` | 5136 × 3856. |
| `throughput_limit` | `DeviceLinkThroughputLimit` | 108 to 300 MB/s in 2 MB/s steps in Mono8 (2026-10-22 and 2026-11-04); pgs-scan saw a 136 MB/s minimum, probably in Mono10g40IDS, so the minimum depends on the pixel format. 162 MB/s as found. `DeviceLinkSpeed` is 500 MB/s. See [Frame rate](#frame-rate). |
| `resulting_frame_rate` | `AcquisitionFrameRate` | The camera has no `AcquisitionResultingFrameRate`, so the driver reports `AcquisitionFrameRate`, read-only. That is the camera's cap, not a measured rate: under a trigger, frames come only as fast as the triggers. See [Frame rate](#frame-rate). |
| `frame_rate` | `AcquisitionFrameRate` | `AUTO` (as it opens) keeps the rate at its maximum, which the camera lowers to fit the exposure; a number is held and caps `exposure_time` at one period. Read-only under a trigger. See [Frame rate](#frame-rate). |
| `trigger` | `TriggerSelector`, `TriggerMode`, `TriggerSource`, `TriggerSoftware` | `FrameStart` (used) and `ExposureStart`; sources `Software` and `Line0`. |
| timestamps | `Timestamp`, `TimestampLatch` | **Missing.** See [Timestamps](#timestamps). |
| `SharpnessEnabled` | none | **Missing**, with no gamma or lookup table either. See "No on-camera processing" after this table. |

Other nodes worth knowing:

- `TLParamsLocked` (see [Hazards](#hazards)).
- `TransferControlMode`: read-only, `Automatic`.
- `DeviceClockFrequency`: 171,666,666 Hz, with `DeviceClockSelector = Sensor`.
- `TestPattern`: `Off`, `ColorBar` or `White`.

Event timestamps exist only for errors, dropped events, a test event and the UART. They don't exist for exposure or frame start. There is no chunk data.

**No on-camera processing.** None of the camera's 193 nodes is sharpening, gamma, a lookup table, denoising or edge enhancement, so frames come off the sensor without them. The CM3-U3-50S5M differs: it sharpens `Mono16` (spinnaker.md, On-camera processing). Verified: we read the camera's GenICam XML through Aravis (`4110091493`, 2026-11-16). IDS peak's producer should give the same description, but we haven't checked.

The processing-related nodes this camera does have:

- `BlackLevel`: 0.0, writable (see [Black level](#black-level)). `BlackLevelAuto` is fixed at `ContinuousWithOffset`, its only entry, and `BlackLevelSelector` is read-only.
- `DeviceOpticalFilterType`: `GL`, which describes the glass lid.
- `PixelColorFilter`: `None`.

## Black level

`BlackLevel` is in counts of the current pixel format (its XML unit is `DN`). `BlackLevelSelector` follows the format. In Mono8 it is `Offset8Bit` (0 to 255.75 in steps of 0.25). In `Mono10g40IDS` it is `Offset10Bit` (0 to 1023 in steps of 1).

The driver reports it as frame metadata `black_level` (source `"node"`): the `BlackLevel` node for the current format, rounded down.

- **Dark frames** (lens capped, shortest exposure, gain 1): the median is `BlackLevel` rounded down. In Mono8, 63.75 read 63 and 255.75 read 255. In Mono10, 63 and 255 read 63 and 255.
- **At 0, frames clip.** Mono8 reads 0 and Mono10 reads 1, from 38 µs to 100 ms. At gain 8 (18 dB) the means were 0.2 and 2.2.
- **It doesn't follow gain or exposure.** In `Mono10g40IDS` at 511.5, the median stayed 511 from 0 to 18 dB and from 100 ms to 1.5 s. Only the spread grew (±0.8 to ±9.9). In Mono8 at 127.875, it read 127–128 at every gain.
- **Binning doesn't sum it.** With 2 × 2 binning, the median was still 511.
- **There's no clamp node.** `BlackLevelAuto` reads `ContinuousWithOffset` and isn't writable, even with acquisition stopped. `BlackLevel` stays writable.
- **No masked pixels.** A room-light frame at the shortest exposure has no edge rows or columns that differ from the rest.
- **There is no chunk data** (see [Nodes](#nodes)). The driver leaves chunk mode alone, and frames report the settings. A frame in flight at an exposure change is dated by the driver's guess ([exposure.md](../cameras/exposure.md)).

Verified 2026-12-08 (`4110091493`, Aravis, lens capped, alone on the link; probe `camera-processing_20261207`).

**Binning through Aravis needs acquisition stopped.** `BinningHorizontal` and `BinningVertical` are writable while acquiring, but after such a write every frame is `size-mismatch`. Written with acquisition stopped, 2 × 2 binning streamed cleanly at 108, 136 and 162 MB/s in both formats. `BinningHorizontalMode` and `BinningVerticalMode` offer only `Sum`, and writing `Sum` to them is refused (`write_memory error`). Verified 2026-12-08.

## Pixel formats

- **Mono8.** 5112 × 3840. The payload is 19,630,080 bytes. Verified.
- **Mono10g40IDS.** IDS's own 10-bit packed format, code `0x4000000F`. It is outside the PFNC (the GenICam pixel-format naming standard), and IDS calls it preliminary. The payload is 24,537,600 bytes, 1.25 times Mono8's. Verified.
    - Each group of 5 bytes holds 4 pixels. Bytes 0–3 are their upper 8 bits. Byte 4 holds their low 2 bits: pixel 0 in bits 0–1, pixel 1 in bits 2–3, and so on.
    - We checked the layout two ways. On the `ColorBar` test pattern, the decoded values shifted down 2 bits equal the Mono8 frame on every pixel. The pattern has only levels 0 and 255, so this checks the upper bits only.
    - For the low bits, we decoded a live scene with all 24 orders of the 2-bit pairs. This order gave the smoothest image (mean row difference 4.59, against 4.77 for the next best and 5.09 for the worst).
    - The driver unpacks it to `uint16` with values 0–1023, and frames carry `metadata["bit_depth"] = 10`. The top 6 bits of each value are zero.
- **Writes only without a stream.** The camera refuses `PixelFormat` writes ("USB3Vision write_memory error", write-protect) while an Aravis stream exists, even with acquisition stopped. The same goes for `TriggerMode`. Verified.
    - Aravis enables the stream channel when it creates a stream. It disables the channel only when the stream thread stops or the stream is finalized.
    - So the Aravis driver has a stream only while acquiring, and settings that need the camera stopped go through `_acquisition_paused()`.

## Timestamps

The camera has **no timestamp latch**, so the driver can't read the device clock on demand. Instead it times frames by their arrival (`timestamp_source = "arrival"`).

The driver takes the offset between host and device time as the smallest gap between two times over the last 20 frames (`ARRIVAL_SAMPLES`). The first is the frame's arrival on the host (Aravis's system timestamp, taken when the frame's leader packet arrives). The second is its device timestamp. Verified:

- Offset spread over 5 remeasurements was 1.8 ms in one run and 0.46 ms in another. With a latch, the CM3-U3-50S5M gets 2–30 µs.
- Arrival minus stamp moved between +0.5 and −1.1 ms over 10 frames as the window settled, at 5 ms exposure.
- So frame times relative to the device clock are good to about ±2 ms.

**In trigger mode, the leader comes before the exposure.** The camera sends a frame's leader, carrying its device timestamp, about 1 ms after the previous frame's trailer. It sends it as soon as it is ready for the next frame, before the trigger that exposes it. The pixel data follows when a trigger is accepted. So a triggered frame's stamp and arrival mark when the camera became ready, not when it exposed. Verified with Aravis's packet log (`Aravis.debug_enable("sp:3")`).

- The driver dates such frames by the **first software trigger fired after the leader arrived** (`metadata["timestamp_source"] = "trigger"`). That trigger is the one that exposed the frame. The timestamp is the host time just before the trigger, which is when the exposure begins, give or take the trigger latency.
- If the camera ignores that trigger and the driver fires again, the ignored trigger dates the frame. It is early by the retry interval (exposure plus three turnarounds, about 0.4 s), but still after `not_before`.
- Before the driver did this, arrival timing dated every triggered frame before its trigger. Each capture dropped its first frame as stale and fired again (about 660 ms a capture). The frame kept was dated about 270 ms before its exposure.
- `TriggerSelector = ExposureStart` doesn't help: with it, the camera delivered frames without being triggered.

**Free-running, the stamp also comes early, so timestamps are early.** Verified, 2026-10-22, Mono8 at the 162 MB/s limit:

- A free-running frame finishes arriving one frame period after its leader, at every exposure tried. That was 199.8 ms at 5 and 100 ms exposure (period 200 ms), and 300.9 ms at 300 ms exposure (period 301 ms).
- Triggered, a frame finishes 124.6 ms after its exposure ends, at 5, 100 and 300 ms exposure alike. That is readout plus transfer.
- So a free-running frame's exposure starts about (exposure + 124.6 ms) before it finishes arriving. The driver dates it at the leader minus the exposure. The timestamp is early by the frame period minus about 125 ms: 75 ms at 5 ms exposure, 176 ms at 300 ms. This assumes readout and transfer take as long free-running as triggered.
- The link can't send a frame faster than about 121 ms per Mono8 frame at 162 MB/s. So the period never falls much below 125 ms, and a timestamp is at most a few milliseconds late.
- Free-running frames therefore only look older than they are. `not_before` never takes a stale frame, but it drops more fresh ones, and timestamps are off by tens of milliseconds.
- For accurate timestamps on this camera, use software trigger. Where the trigger falls in the rolling-shutter exposure (first row or last) is still **unknown**. A light switched at a known host time would settle it.
- The hardware test `test_device_timestamp_against_buffer_arrival` prints the arrival-minus-stamp gaps.

## Software trigger

- **Turnaround.** A software trigger's frame arrives about 130 ms after the trigger, for a 19.6 MB Mono8 frame at 162 MB/s. That is 5 ms of exposure, then the transfer. Switching to software trigger took 0.22–0.38 s. Verified.
- **Busy just after a frame.** The camera ignores a trigger fired within about 3 ms of a frame arriving. All of 12 tries at 0–2.5 ms were ignored. Of 36 tries at 3–50 ms, only one was (at 4.5 ms). Verified.
    - The driver waits until 10 ms after the last frame before firing (`_TRIGGER_SETTLE_S`).
    - Before that wait, 9 of 20 back-to-back captures needed a second trigger. After it, none of 20 did.
- **Capture rate.** 20 triggered captures through `el-devices genicam` took a median 132 ms each. One trigger fired again in 20, and there were no stale frames. Verified.
- **Switching.** `set_setting("trigger", ...)` took 323–327 ms to `"Software"` and 96–99 ms to `"Off"`, at 240 MB/s. Verified 2026-11-23. The switch to `"Software"` broke down like this:
    - Stopping acquisition: 185–212 ms (about twice the CM3's).
    - Node writes: 2–8 ms.
    - Starting: 9 ms.
    - Priming: 109 ms.
- **Exposure is the same either way.** At 20 ms, triggered and free-running frames, and frames after switching between them, read within 0.1 % of each other. Verified 2026-11-23.

## Frame rate

Verified 2026-11-04 with `arv-tool-0.8` on macOS and through the driver on Asahi Linux (reported from pgs-scan's PGS Spectral work).

- **The camera slows itself down and stays slow.** IDS's node docs for `ExposureTime` and `AcquisitionFrameRate` say: "If you increase ExposureTime and its new value is not applicable with the value of AcquisitionFrameRate, the frame rate will be reduced automatically. If you decrease ExposureTime again, the frame rate stays low and must be manually increased to the desired value." Measured:

    | Step | `AcquisitionFrameRate` |
    |---|---|
    | Start, 15 ms | 4.99971 Hz (max 7.987) |
    | `ExposureTime` = 1.9 s | 0.526 Hz (max 0.526) |
    | `ExposureTime` = 100 ms | **0.526 Hz** (max back to 7.987) |
    | `AcquisitionFrameRate` = 7.98 | 7.979 Hz: accepted |

    So after one long exposure, every later frame took about 2 s, whatever its exposure, and PGS Spectral's captures timed out. Writing a rate above the current maximum is refused (`USB3Vision write_memory error`).
- **What the driver does with `frame_rate = AUTO`.** `AUTO` is how the camera opens. The driver raises `AcquisitionFrameRate` to its maximum at open, and after every write that can move the rate: `exposure_time`, `pixel_format`, `throughput_limit` and `trigger`. A failed raise is logged as a warning, and the write still succeeds. Verified 2026-11-04 on macOS through the driver:
    - Open raised 4.99971 Hz to 7.987.
    - A 1.9 s exposure dropped it to 0.526.
    - Setting 0.1 s raised it back to 7.987, and `not_before` captures then took 0.25 s each.
- **A fixed `frame_rate`.** The driver writes it instead, and it caps `exposure_time` at one period. A held rate allows an exposure of one period less 1.0 ms. The camera needs that much past the exposure per frame, which the driver learns from the rate it raises to. Until a long exposure has been seen, its estimate is conservative. The camera takes the rate write while acquiring.
- **Writes that would cut the exposure are refused.** This covers a switch to `"Software"` over the triggered ceiling, or a throughput limit whose ceiling is lower. The driver undoes the write and raises `CommandRejected` (cm3-exposure_20261120; [exposure.md](../cameras/exposure.md)). Verified through Aravis by the timing contract and a hands-on preview check, 2026-11-24 to 2026-12-03.
- **Exposure steps.** The camera keeps 0.1 ms as 95.1 µs, rounding to its exposure step. Over a 4× exposure step, it reads 3.77–3.86× the signal at every level tried, so it is slightly nonlinear (2026-11-24).
- **The throughput limit trades frame rate against the longest exposure.** A full Mono8 frame is 19.6 MB, so 162 MB/s caps the camera at about 8 frames/s, not the datasheet's 14. With Mono10g40IDS:

    | Throughput limit | Frame rate range | `ExposureTime` maximum |
    |---|---|---|
    | 136 MB/s (min) | 0.323–5.4 Hz | 1.999 s (a 5 s write is refused) |
    | 162 MB/s (as found) | 0.385–6.4 Hz | 1.999 s |
    | 300 MB/s (max) | 0.699–11.55 Hz | 1.431 s |

    Above about 162 MB/s, the sensor timing scales with the link rate. A higher limit raises the frame-rate floor and lowers the longest exposure. At or below 162 MB/s, 1.999 s is a hard cap, and a lower limit only slows frames. The datasheet's 1144 ms maximum is out of date: image levels scale linearly up to 1.999 s.
- **A too-long write at 300 MB/s is ignored silently.** Through arv-tool, writing 1.999 s at 300 MB/s left the old exposure in place with no error. The driver's own range check refuses it with `ValueError`, since `ExposureTime`'s range already shows the 1.431 s maximum.
- For long exposures (for example narrowband UV), leave the limit at 162 MB/s or below. Exposure range matters more there than frame rate.
- **Software trigger lowers the ceiling to about 0.6–0.7 s.** Verified 2026-11-23, Aravis, Mono8. So an exposure over about 0.6 s needs free-running.
    - Under `"Software"`, `ExposureTime`'s maximum fell to 0.698 s at 240 MB/s, 0.659 s at 162 and 0.597 s at 108.
    - `AcquisitionFrameRate`'s maximum fell with it (11.74 to 9.33 Hz at 240).
    - A 1.5 s exposure set free-running read 0.659 s after the switch, with no error, and frames carried 0.659 s.
    - Writing 1.5 s back was refused (`USB3Vision write_memory error`), even with acquisition stopped, and so were rate writes.
    - Back at `"Off"`, the 2 s ceiling and the old rate range returned.
    - The cut comes from the camera. Through raw Aravis with no stream, `TriggerMode = On` cut the maximum to the same values with either `TriggerSelector`, and lowering the rate first changed nothing. IDS documents the rate under trigger as a read-only maximum trigger frequency.
    - By signal, a triggered frame with 1.5 s asked matched free-running 0.659 s to 1.000. Free-running 1.5 s read 2.0× that.
    - The `LongExposure` user set in the uEye+ description file isn't implemented on this model (only `Default`, `UserSet0`, `UserSet1`), and loading it fails. Verified 2026-11-24.
- **No rate mode.** `AcquisitionFrameRateAuto` and `AcquisitionFrameRateEnabled` don't exist, and `AcquisitionFrameRateTargetEnable` reads false. Height and decimation raise the rate's maximum but not the rate ([usb3-vision.md](usb3-vision.md#geometry-roi-binning-decimation)). A 40 ms exposure was kept by signal through half height and a tenth. Verified 2026-11-23.

## State and recovery

- **A wedged camera needs a power cycle.** It streams nothing, or only `missing-packets` frames, until you power-cycle it. On the lab rig it is on Acroname port 6: `el-devices hub cycle 6`. Verified. Two things wedged it:
    - `TLParamsLocked = 1`. Clearing the flag doesn't help.
    - A session closed in Aravis's async USB mode on macOS, before the driver waited for an async stream to go quiet.
- **Busy detection works.** When a second process opens the camera, the open fails with `LIBUSB_ERROR_ACCESS`, and the driver reports `DeviceBusy`. Verified.
- **Reopening after a failed session** failed with `LIBUSB_ERROR_ACCESS` in the first session. A buffer left in a failed test's traceback kept the stream and the USB interface open. We found this on the CM3-U3-50S5M and fixed it in the driver. Verified.

## Timing

- **Free-running.** At the 162 MB/s throughput limit, Mono10g40IDS streamed 6.7 frames/s, the limit divided by the frame size. Mono8 should manage about 8 frames/s (assumed, by the same arithmetic).
- **`not_before` captures.** 300 Mono8 captures met 300 stale frames, at 3.2 captures per second. Verified.
- **The stream keeps only the newest frame.** After a 1 s pause, the frame taken was exposed 13 ms before the call in one run and 278 ms in another. Verified.
- **Opening.** With no timestamp latch, open times one complete frame to get a first offset, and later frames refine it. Through GenTL, which reports no arrival times, open skips that frame and sets no offset.
- **Reading and writing one setting.** Verified (Aravis, 4110091493, median of 20 for `exposure_time`, 2026-11-05; `GenICamHardwareTests.test_time_to_read_and_write_one_setting`).
    - `settings()` takes about 35 ms.
    - Each setting is now a descriptor that reads only its own nodes. `setting()` went from 35.1 to 3.3 ms, and `set_setting()` from 139.4 to 11.1 ms.

## Transport

- **Aravis** works on macOS, and on Linux in async USB mode (22 passed, 2 skipped on Fedora). In sync mode it got only incomplete frames; see [Aravis on Linux](#aravis-on-linux). IDS's GenTL producer, part of IDS peak, has no macOS build, so on the lab Mac Aravis is the only option. Verified (no macOS build, per IDS's readmes).
- **GenTL** through IDS peak's producer works, untimed, on Linux and on Windows. See [usb3-vision.md](usb3-vision.md#backends).
    - Linux uses `ids_u3vgentl.cti` ([GenTL on Linux](#gentl-on-linux)).
    - Windows uses `ids_u3vgentlk.cti` (17 passed, 7 skipped, 2026-10-23; see [Last run](#last-run)).
    - IDS's producer opens only IDS cameras. On Windows, IDS's kernel driver claims the camera, so Aravis can't open it there.
- **GenTL can't date frames.** genicam's buffers carry no host arrival time, and this camera has no timestamp latch, so `GenTLCamera` can't relate frames to host time. It refuses `not_before` on this camera. Verified on Linux: every `not_before` capture was refused.
- **USB 3 only.** IDS's readme says uEye XCP models don't work on USB 2.0. Assumed (IDS readme). A USB 2 link also failed; see [GenTL on Linux](#gentl-on-linux).
- **Linux needs more usbfs memory.** Raise it with `usbfs_memory_mb=1000`. One Mono8 frame is 19.6 MB, more than the kernel's 16 MB default. At the default, CM3-U3-50S5Ms got only incomplete frames on Fedora, and 1000 fixed it (verified, [usb3-vision.md](usb3-vision.md#usbfs-memory)). On this camera it's assumed. Setup steps: [Fedora](../setup/fedora.md#machine-prep), [Ubuntu](../setup/ubuntu.md#machine-prep).

### GenTL on Linux

Setup: Fedora on an Apple Silicon Mac (Asahi Linux, arm64), IDS peak 26.06.2's `ids_u3vgentl.cti` (archive install), Python 3.14.8, genicam 1.6.0, 2026-10-22. [V for each point below, on this unit]

- **Rerun with the hardware tests that allow for it: 17 passed, 7 skipped** (the timing checks, plus no `ExposureAuto`). 300 captures without `not_before` ran at 7.0 per second with no incomplete frames.
- **Over USB 3 (5000M in `lsusb -t`), it works, untimed.** 12 of 23 hardware tests passed, 1 skipped.
    - Every failure was the driver refusing `not_before`, because through GenTL this camera's frames can't be timed (see [Transport](#transport)).
    - Captures without `not_before`, settings, pixel formats, the throughput limit, reopening and busy detection all worked.
    - The hardware tests now skip timing checks for a camera that can't be timed, and check the refusal instead.
- **Over USB 2 it fails badly.** The first runs went through a USB 2 A-to-C adapter. Aravis reported `USB 2.10 (Low bandwidth)`, and its stream completed none of 218 frames.
    - Through GenTL, only 6 of 23 tests passed.
    - The control channel fell out of step (`ListenFailed with 'Input/Output Error'`, `ListenUnexpected command id 0x4356`, `unexpected request id 100<>101`), grabs timed out, and finally the camera disappeared.
    - IDS says uEye XCP cameras don't work on USB 2.0. Check the link with `lsusb -t`: 480M is USB 2, 5000M is USB 3.
- **Discovery** reports model `U3-36PxXCP-M`, serial `4110091493` and address `1409f4fb04e5 U3-36PxXCP-M`. genapi refuses an out-of-range exposure ("must be greater than or equal 31.712621").

### Aravis on Linux

Setup: the same machine and link, Aravis 0.8 built from source. [V, 2026-10-22]

With the driver in sync USB mode, as it then was everywhere, only discovery passed. Opening timed out: every frame arrived incomplete while the driver waited for one complete frame to time the camera's arrivals. `arv-camera-test-0.8` then showed the cause. In sync mode it reported six or more errors, while in async mode the camera streamed cleanly. The driver now uses async mode everywhere (on macOS since 2026-10-29).

Rerun in async mode: 22 of 23 hardware tests passed, 2 skipped (no `ExposureAuto`; the refusal test, since Aravis times this camera). [V for each point below]

- The arrival-timed offset spread over 5 measurements was 0.99 ms.
- The 20 triggered captures needed no second trigger. Exposures began 1.6–1.7 ms after the request (9.9 ms for the first, with the settle wait).
- 300 `not_before` captures met 300 stale frames, at 2.5 captures per second, as on the Mac. After a 1 s pause, the frame taken was exposed 278 ms before the call.
- Both pixel formats captured. The camera clamped an out-of-range exposure write to 31.7 µs, as on the Mac.

## Last run


2026-11-24, macOS (arm64), Python 3.12, Aravis 0.8.36, Mono8: the software-trigger ceiling checked through raw Aravis and by signal, as in [Frame rate](#frame-rate). The camera was left at 162 MB/s, 15 ms, trigger `"Off"`.

2026-11-23, macOS (arm64), Python 3.12, Aravis 0.8.36, Mono8, with four CM3-U3-50S5M on the same hub: the exposure-integrity probe (`conductor/tracks/_archive/cm3-exposure_20261120/probe/`, runs `160416` and `160710`), as in [Frame rate](#frame-rate), [Software trigger](#software-trigger) and [Hazards](#hazards). The camera was left at 162 MB/s and 15 ms.

2026-11-04, macOS 27 (arm64), Python 3.12.15, Aravis 0.8.36, Mono8 at 162 MB/s, through `AravisCamera` (a script, not the hardware tests): the frame-rate raise, as in [Frame rate](#frame-rate), and `gain` as 49 dB choices, each of which read back exactly; 6.0 dB was refused, and `el-devices genicam --gain 6` set 6.02 dB. `tests/test_aravis_hardware.py`: 24 passed, 2 skipped. The camera was left at 15 ms, 4.99971 Hz, factor 1, as found.

2026-10-29, macOS 27 (arm64), Python 3.14.8, Aravis 0.8.36 (Homebrew), firmware `3.90.27889`, async USB mode (the driver's first macOS run in it): `tests/test_aravis_hardware.py` 23 passed, 2 skipped. Ten open/capture/close cycles, alternating Mono10g40IDS and Mono8, each closed in 0.22–0.28 s, with no hang and no incomplete frame in the next session. The five CM3-U3-50S5M on the same hub were idle.

2026-10-29, macOS 27 (arm64), Python 3.12.15, Aravis 0.8.36, sync USB mode (before the switch to async): `test_settings_the_camera_offers` and `test_frame_size_matches_a_frame` passed, with the sizes in [Nodes](#nodes). The rest of the suite wasn't rerun.

2026-10-23, Fedora (the second lab machine), Python 3.14.8, Aravis from source, async USB mode with the wait before a stream is dropped: `tests/test_aravis_hardware.py` 22 passed, 2 skipped. The arrival-timed offset spread was 0.92 ms. 300 `not_before` captures met 300 stale frames, at 2.5 captures per second. Switching to software trigger took 0.30 s, with a 139 ms turnaround, and the 20 triggered exposures began 2–10 ms after the request, none needing a second trigger.

2026-10-23, Windows, Python 3.12.10, IDS peak's `ids_u3vgentlk.cti`, firmware `3.90.27889`: `tests/test_gentl_hardware.py` 17 passed, 7 skipped, the same as on Linux. Mono10g40IDS decoded to 10 bits. The IDS GigE Vision producer and Spinnaker's producer loaded beside it without trouble.

2026-10-22, Fedora on Asahi Linux (arm64), Python 3.14.8, firmware `3.90.27889`, over USB 3:

- `tests/test_aravis_hardware.py` (Aravis 0.8 from source, async USB mode): 22 passed, 2 skipped.
- `tests/test_gentl_hardware.py` (IDS peak 26.06.2's `ids_u3vgentl.cti`): 17 passed, 7 skipped, the timing checks among them, since GenTL can't time this camera's frames.

2026-10-22, macOS 27 (arm64), Python 3.12, Aravis 0.8.36, firmware `3.90.27889`:

- `tests/test_aravis_hardware.py`: 20 passed, 1 skipped, 2 deselected (multi-camera), with all 20 triggered captures needing no second trigger.
- `el-devices genicam`: free-running Mono10g40IDS 10/10 at 6.7 frames/s; software trigger 20/20, median 132 ms, one trigger fired again, two `size-mismatch` frames dropped.
- History: the first session passed 8 of 23 hardware tests. The fixes that followed (stream only while acquiring, `TLParamsLocked` left alone, sync USB mode (async since 2026-10-29), arrival timing, Mono10g40IDS, dating triggered frames by their trigger, the trigger settle time) are recorded on this page and in [usb3-vision.md](usb3-vision.md#hardware-runs).
