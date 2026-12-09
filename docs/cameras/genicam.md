# GenICam cameras

`SpinnakerCamera`, `AravisCamera` and `GenTLCamera` are all `GenICamCamera`s. GenICam is the standard that gives machine-vision cameras a common set of named features, so these three drivers share most of their behavior. `educelab.devices.cameras` exports `GenICamCamera` for type hints and `isinstance` checks.

This page lists what they have in common. Their exposure guarantees are in [Exposure](exposure.md), and running several together is in [Several cameras](multi-camera.md).

## Settings

Besides the canonical settings, GenICam cameras offer these, each only where the camera has the feature:

- `trigger`: `"Off"` or `"Software"`. With the software trigger, each capture fires a trigger.
- `throughput_limit` in MB/s, or `None` while the camera's limit is off.
- `frame_rate` in Hz, or `AUTO` (from `educelab.devices.cameras`), on the models whose rate behavior was verified ([Exposure](exposure.md)).
- The camera's auto modes, by their native names (`ExposureAuto`, `GainAuto`).
- The camera's on-board processing, by its native names ([below](#on-camera-processing)).
- On color cameras, white balance: `BalanceWhiteAuto` (`Off` or `Continuous`), with `balance_ratio_red` and `balance_ratio_blue`. The ratios are gains relative to green and are writable while `BalanceWhiteAuto` is `Off`.
- Read-only `current_throughput`, `resulting_frame_rate` and `link_speed`. `link_speed` is in MB/s: the camera's `DeviceLinkSpeed`, or the nominal rate of its USB speed (625 for USB 3, 60 for USB 2) on cameras that only name it.

Settings that a camera offers only in some pixel formats appear and disappear with `pixel_format`. White balance, for example, isn't in Mono formats. Frames record the white balance in their metadata, under the same names.

The sensor's mosaic is `camera.color_filter` in any format, or `None` on a mono sensor. A frame's `color_filter` names it only when the frame is in a Bayer format.

## On-camera processing

On-camera processing is offered where the camera has it, under the node names, each
only in the pixel formats that offer it: `GammaEnabled` and `Gamma`, `SharpnessEnabled`,
`SharpnessAuto` and `Sharpness`, `HueEnabled` and `Hue` (degrees), `SaturationEnabled`
and `Saturation` (%), `LUTEnable`, and `pgrDefectPixelCorrectionEnable`. A value is
read-only until its switch allows a write: `Gamma` needs `GammaEnabled`, `Hue` and
`Saturation` theirs, and `Sharpness` needs `SharpnessEnabled` on and `SharpnessAuto`
`Off`. Frames record each switch, and each value while its switch is on. A
`pixel_format` change doesn't reset them on the measured CM3s, but settings are read
from the camera each time, so read them again after one. While gamma or a LUT is on,
`black_level` is `None`. The LUT's table can't be set through the driver.

## Opening a camera

Cameras open as they're found. The driver changes only what it must to stream: the
trigger, the region of interest, and a pixel format it can't shape. It also turns on
chunk mode where the camera has it. It leaves everything else, including a color camera's on-camera processing, as the last program
set it. The `RGB8` and YCbCr formats are processed on the camera (sharpening, and
saturation, gamma or hue where they're on); only Bayer formats are what the sensor saw.
See [Spinnaker cameras, Color](../hardware/spinnaker.md#color).

## Chunk data

In chunk mode each frame carries the exposure, gain and black level it was taken with,
and its metadata reports those rather than the settings. So the frame in flight when
`exposure_time` changes says what it really integrated, and is dated by it. Chunk mode
stays on after `close()`, like the trigger. Cameras without it (the IDS) report the
settings, and the driver guesses the in-flight frame's exposure
([Exposure](exposure.md)).

## Frame metadata

A frame's `metadata` holds these keys:

| Key | Meaning |
|---|---|
| `exposure_time`, `gain` | What the frame was taken with, in seconds and dB: from its chunk data where the camera sends it, else the settings; `None` if the camera has no such node |
| `bit_depth` | Bits per pixel value in the pixel format |
| `full_scale` | The value saturated pixels read, so clipping is `pixels >= full_scale`: `2**bit_depth - 1`, or less where the camera saturates lower (65504 for the CM3's `Mono16`) |
| `black_level` | What a dark pixel reads in the frame's format (3840 for a CM3's `Mono16` as it opens), or `None` if the camera doesn't know |
| `GammaEnabled`, `Gamma`, `SharpnessEnabled`, `SharpnessAuto`, `Sharpness`, `HueEnabled`, `Hue`, `SaturationEnabled`, `Saturation`, `LUTEnable`, `pgrDefectPixelCorrectionEnable` | On-camera processing, where the camera offers it in the frame's format: each switch, and each value while its switch is on |
| `black_level_source` | Where `black_level` came from: `"chunk"` (the frame's `BlackLevel` chunk) or `"node"` (the camera's `BlackLevel` setting), each through a rule measured for its model; `"simulated"`; or `None` |
| `device_timestamp_ns` | The camera's own timestamp counter, which marks the end of exposure; `frame.timestamp` is the start, in host time |
| `frame_id` | The camera's frame counter |
| `timestamp_source` | How `frame.timestamp` was found: `"latch"` (the camera's timestamp latch), `"arrival"` (when frames reach the host, about a millisecond less exact), `"trigger"` (the software trigger that exposed it), or `None` |
| `stale_frames` | Frames skipped for being older than `not_before` |
| `incomplete_frames` | Frames skipped for arriving incomplete |
| `retries` | `stale_frames + incomplete_frames` |
| `retriggers` | Software triggers fired again because no frame came |
| `missing_trailer` | The frame arrived without its trailer; it's used as complete, but flagged |
| `timestamp_remeasured` | Too many stale frames made the capture measure the timestamp offset again |

## Timing and USB links

Frame timestamps are measured against `host_time()`, a fine-grained `time.time()`; use
it to time a capture against its frame.

A USB camera linked slower than USB 3 logs a warning at open that reports its USB
speed (`U3VCurrentSpeed`). Replug it: a USB 2 link can't carry what the camera sends.

## Diagnostics

`diagnostics()` returns counters for diagnosing a stream that stops sending, where the
camera and backend have them: the camera's `transmit_failures` and `link_recoveries`,
and, through GenTL, the stream's `frames_started`, `frames_delivered`, `underruns`,
`buffers_announced`, `buffers_queued` and `buffers_awaiting_delivery`. Keys differ
between cameras and backends, and a counter that can't be read is left out.

## A stalled stream

A free-running camera can stop sending frames while it's still acquiring. On the lab's
Windows rig, one of five CM3s on a shared hub did once, and stayed silent until it was
closed ([USB3 Vision, Hazards](../hardware/usb3-vision.md#hazards)). The cause wasn't found, and it couldn't
be made to happen again.

The capture then waits out its timeout and raises `StreamStalled`, a `DeviceTimeout`
whose message and `.counters` hold the camera's `diagnostics()` at that moment. A plain
`DeviceTimeout` is raised instead when:

- the capture received any frame, even a stale or incomplete one;
- the capture is software-triggered, where a lost trigger looks the same;
- the timeout is no longer than the exposure time; or
- no frame has come since a `throughput_limit` write. A CM3 sends nothing for many frame
  periods after its limit is lowered, then carries on ([Several cameras](multi-camera.md)).

The driver doesn't retry (see [what the library deliberately doesn't do](../basics.md#what-the-library-deliberately-doesnt-do)). Whether a scan can wait for a recovery is the
app's call. Log the counters, then try these steps in order, capturing after each:

1. `camera.restart_acquisition()` stops and starts the stream, logging the counters before
   and after. Settings are kept. Frame IDs, and GenTL's stream counters, start again
   from 0.
2. `camera.close()` and `camera.open()`. Opening sets `trigger` back to `"Off"`, so
   apply your settings again.
3. Power-cycle the camera's hub port (`Hub.power_cycle(port)`), wait for it to come back
   (`open()` raises `DeviceNotFound` until it does), then open it and apply your
   settings: the camera starts from its defaults.
4. Give up and fail the scan, with the counters from each step.

```python
import logging

from educelab.devices.errors import StreamStalled

log = logging.getLogger(__name__)


def capture(camera, apply_settings):
    try:
        return camera.capture_frame()
    except StreamStalled as exc:
        log.warning("%s; restarting acquisition", exc)
    camera.restart_acquisition()
    try:
        return camera.capture_frame()
    except StreamStalled as exc:
        log.warning("%s; reopening the camera", exc)
    camera.close()
    camera.open()
    apply_settings(camera)
    return camera.capture_frame()  # a third StreamStalled goes to the caller
```

On the rig, step 1 cleared a stall forced by stopping a camera's acquisition behind the
driver's back, through GenTL and Spinnaker. Whether it clears a stall like the one that
happened by itself is unknown. If you find which step cleared one, please report it.
