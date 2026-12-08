# Using `educelab.devices`

A guide for consumers: the applications and scripts that import devices from this
package, whether that's a capture script, a Qt app, or a test. It covers how every device
behaves, whatever its hardware. Device-specific behavior is in the hardware docs
([`hardware/`](hardware/README.md)), and the reasons behind the design are in the ADRs
([`adr/`](https://github.com/educelab/educelab-devices/tree/main/docs/adr)).

The short version: a device is a blocking, thread-safe handle on a piece of hardware that
remembers only what it learned since `open()`. Most of what follows comes from that.

---

## 1. Facts that shape every call

1. **Every method blocks until the hardware is done.** For a stage move, "done" means
   the stage has arrived. There are no futures, coroutines, or Qt signals (ADR 0001). A
   consumer that needs a responsive UI calls devices from a worker thread.
2. **One call at a time per device.** Each device has a lock, and public methods take it,
   so calls from different threads run one after another instead of interleaving. The
   exceptions are `Stage.stop()` and `Stage.position()` (§4).
3. **Devices persist nothing.** No cached addresses, origins, or settings files. A device
   forgets everything it learned (homing, focus position) when it closes. If you want
   something remembered, your application owns that, along with the hazard of it going
   stale.
4. **Roles, not vendors.** Code against `Camera`, `Light`, `Stage`, `Hub`, `FocusDrive`, or `Printer`.
   One device can offer several roles. A driver either implements them in one class or
   hands out a second object for a role that shares the device's connection and lock:
   the Foldio360 is a `Stage`, and its built-in light is the `Light` at
   `Foldio360.halo`; a gphoto2 camera's lens focus is the `FocusDrive` at
   `camera.focus`. Such a role is opened and closed on its own. Opening it opens the
   device if needed, and closing it closes the device only if it was the one that opened
   it. Closing the device closes the role too.
5. **Positions are machine coordinates.** A stage reports what the hardware counts, not
   an origin you pinned (ADR 0003).

---

## 2. Lifecycle

```python
from educelab.devices.lights import SimulatedLight

light = SimulatedLight()  # stores configuration; no I/O
light.open()  # connects
try:
    light.set_level("uv", 0.5)
finally:
    light.close()
```

The context manager does exactly this:

```python
with SimulatedLight() as light:
    light.set_level("uv", 0.5)
```

Both forms are supported on purpose. A long-lived worker that connects on one event and
disconnects on another can't use a `with` block, so `open()` and `close()` are public and
**idempotent**. Calling `open()` on an open device does nothing, and so does `close()` on a
closed one. A closed device can be opened again.

- **Constructors never touch hardware.** You can build devices from a config file, pass
  them around, and open them later.
- **`close()` always leaves the device closed.** If disconnecting fails, the error is
  raised, but `is_open` is already `False`, so a retry of `open()` starts clean.
- **Calling a role method on a closed device raises `NotConnected`.**
- **`discover()` is a classmethod** that lists devices of that type attached to the host,
  as `DeviceInfo`s, without opening them. Drivers that can't enumerate return `[]`.
  `el-devices discover` runs every installed backend's `discover()`. A device that can
  only be identified by talking to it (the XLC2) also has `probe()`, which opens
  candidate ports and so resets the boards behind them. `discover()` never calls it, but
  opening an XLC2 by `serial_number=` does.
- **`info` identifies a device**: `backend`, `model`, and, where known, `address`,
  `serial_number`, `firmware_version` and `vendor`. Every camera reports `vendor` once
  open, if the hardware can say; most drivers fill in more once open. A camera's hardware
  doc says where its strings come from.

---

## 3. Blocking and timeouts

Long operations take a `timeout` in seconds. `None` means the device's default: for
stages, `Stage.move_timeout`; for frame cameras, `FrameCamera.capture_timeout`. Stages
that can predict a move's duration (the Foldio360 and the X-Carve) leave `move_timeout`
at `None` and derive each limit from the prediction; set `move_timeout` to use a fixed
limit instead. Pass `math.inf` to wait indefinitely. A device that
doesn't finish in time raises `DeviceTimeout`, which is also a `TimeoutError`.

Pass your own timeout when you know something the default doesn't, e.g. a heavy load
that accelerates slowly, or a test where you'd rather fail fast. Defaults are deliberately
loose: a false timeout on a healthy move is worse than a late one on a wedged move.

After a timeout, the hardware's state is suspect. A move that timed out may have stopped
partway, so read `position()` before assuming where the stage is.

---

## 4. Threading

Public methods are thread-safe and serialized by a per-device reentrant lock. Two threads
can share a device safely. They just take turns.

Two `Stage` methods don't take the lock, because they have to work *during* a move:

- **`stop()`** can be called from any thread while another thread is blocked in
  `move_to()`. The interrupted move raises `PositionError`.
- **`position()`** returns the last known position without waiting for a move to finish,
  so while the stage is moving the value may be slightly stale.

A driver may run its own threads or a private asyncio loop (e.g. for BLE). They never
appear in the public API.

---

## 5. Errors

There are two families, and they mean opposite things about who made the mistake.

**Your arguments**, checked before anything reaches the hardware, raise built-in
exceptions. These are bugs in the calling code, so don't catch them to paper over a
problem.

| Exception | Raised for |
|---|---|
| `KeyError` | An unknown channel ID, axis name, port, or setting name |
| `ValueError` | A value out of range: a light level outside 0.0–1.0, a setting outside its limits, a `set_color()` on a mono channel |
| `TypeError` | A value of the wrong type: a string level, a float step count, an image of a kind the printer doesn't take |

**The device or its connection** raises a `DeviceError` (in `educelab.devices.errors`):

| Exception | Means |
|---|---|
| `DeviceNotFound` | Nothing answered at the configured address |
| `NotConnected` | The device isn't open, or its connection was lost |
| `DeviceTimeout` | The device didn't respond or finish in time (also a `TimeoutError`) |
| `StreamStalled` | A free-running camera stopped sending frames (also a `DeviceTimeout`); `.counters` holds what it counted. See [A stalled stream](#a-stalled-stream) |
| `CommandRejected` | The device received a command and refused it |
| `DeviceBusy` | Another process holds the device, or it's busy with another operation |
| `PositionError` | A stage target is outside its axis's limits, the stage needs homing, or `stop()` interrupted a move |
| `FocusLimitReached` | A focus drive hit its near or far limit; `.limit` says which |
| `PrintError` | A printer had no media, or reported an error; `.printed` counts the images it confirmed first |

Catch `DeviceError` for "the hardware didn't cooperate". Error messages name the device
and, when there's a known remedy, say what to try.

**Missing SDKs** raise `ImportError` when you first use the backend, not when you import
the package. The message names the extra to install, e.g.
`pip install 'educelab-devices[serial]'`. Many backends need more than their extra
(vendor SDKs, udev rules, OS permissions), and a missing step often hides a device
without an error: the [setup guides](setup/index.md) cover each platform, and
`el-devices setup check` reports what a machine lacks.

---

## 6. Events

A few things happen without a method call, such as a connection dropping. Devices report
these to listeners:

```python
from educelab.devices import Disconnected


def on_event(event):
    if isinstance(event, Disconnected):
        print(f"{event.device!r} lost its connection: {event.reason}")


device.add_listener(on_event)
```

- Listeners receive a `DeviceEvent` subclass and can dispatch on its type.
- They may be called from a driver's internal thread, so return quickly. A Qt consumer
  re-emits the event as a signal.
- An exception in a listener is logged, not raised into the device.
- Adding a listener twice has no effect; removing one that was never added is harmless.

---

## 7. Logging

Every driver logs through `logging.getLogger(__name__)` under `educelab.devices`. Raw
protocol traffic is at `DEBUG`. Devices never `print`. To see traffic:

```python
import logging

logging.getLogger("educelab.devices").setLevel(logging.DEBUG)
```

or run `el-devices -v <command>`.

---

## 8. What the library deliberately doesn't do

Each of these is a decision, not an omission. If you need the behavior, it belongs in your
code.

| Not done | Why, and where it goes instead |
|---|---|
| Persist anything | A stored origin or address can go stale without anyone noticing. The code that persists it owns the warning. `CameraFile.save()` is the only file the library writes |
| Pin origins on stages | Stages use machine coordinates (ADR 0003). Offsets belong to the consumer |
| Home on connect | Homing moves hardware and is always an explicit `home()` |
| Decode raw camera files | Cameras return files exactly as produced (ADR 0002). Decode the bytes in memory if you need pixels |
| Guess at state the hardware can't report | A wrong guess (e.g. that a turntable was power-cycled because it reads 0) is worse than a documented habit. The hardware doc says what can't be detected |
| Retry commands | Whether a retry is safe depends on the device and on what the consumer is doing |
| Sequence a capture or manage a rig | Rigs and workflows belong to consumers |
| Offer framework wrappers | Qt or asyncio wrappers live in consumers until two of them need the same one (ADR 0001) |
| Lay out or convert images for printing | Printers take finished images of the kinds they list (ADR 0010). Draw text and QR codes, and threshold or dither, in your code, where you can see the result |

---

## 9. Roles at a glance

| Role | Methods |
|---|---|
| `Camera` | `settings()`, `setting(name)`, `set_setting(name, value)`, `start_preview(region=None, max_size=None)`, `stop_preview()`, `preview_frame(not_before=None) -> PreviewFrame` |
| `FrameCamera` | adds `capture_frame(not_before=None, timeout=None) -> Frame`; `not_before` (an aware `datetime`) rejects frames with an earlier `timestamp`, for free-running cameras. Which moment a camera timestamps varies; its hardware doc says |
| `FileCamera` | adds `capture_files() -> list[CameraFile]`; save with `CameraFile.save(dir, stem)`, which refuses to overwrite unless asked |
| `FocusDrive` | `step(n)` (positive = toward far), `drive_to_limit("near" \| "far")`, `focus_steps`, `last_limit` |
| `Light` | `channels`, `concurrency`, `set_level(id, 0.0–1.0)`, `set_color(id, (r, g, b))`, `level(id)`, `color(id)`, `all_off()` |
| `Stage` | `axes`, `move_to({axis: pos})`, `move_by({axis: offset})`, `jog(axis, ±1)`, `stop()`, `position()`, `speed()`, `set_speed(value)`, `home()`, `is_homed`, `can_home`, `requires_homing` |
| `Hub` | `ports`, `power_on(port)`, `power_off(port)`, `is_powered(port)`, `power_cycle(port)` |
| `Printer` | `capabilities`, `media() -> Media \| None`, `print(images, cut=CutMode.EACH)`; see [Printers](#printers) |

Units: seconds for time, millimetres for linear axes, degrees for rotary axes, and
fractions from 0.0 to 1.0 for light levels. Canonical camera settings (`exposure_time` in
seconds, `gain` in dB, `iso`, `aperture` as an f-number, `pixel_format`) mean the same thing
on every camera. Frame cameras also report their size in pixels through read-only canonical
settings: `width` and `height` for the frames a capture will return, so they're known before
the first capture, and `sensor_width` and `sensor_height` for the whole sensor, which can be
larger. Other settings use the camera's own names. Gain and ISO are both canonical but are
not interchangeable: converting between them needs a camera's base ISO, so each camera
exposes whichever it has natively. Features only one camera has so far, such as binning or
a DSLR's image size, also use native names.
A driver may instead give a device-specific feature a descriptive name and unit, if its
hardware doc maps the name to the native node and gives the conversion.

Numeric arguments can be Python numbers or numpy scalars (e.g. values from `np.linspace`).

Frames with more than 8 bits per value come as `uint16`, packed formats unpacked, with
the bits in the low end. `frame.metadata["bit_depth"]` is the format's depth, and
`frame.metadata["full_scale"]` the value a saturated pixel reads: any pixel at or above
it is clipped. They differ where the camera saturates below the format's top: a 10- or
12-bit format runs from 0 to 1023 or 4095, but the CM3's `Mono16` holds 12 bits at the
top and saturates at 65504.

`frame.metadata["black_level"]` is what a dark pixel reads in the frame's format, and
`black_level_source` where that came from; both are `None` when the camera doesn't know.
Subtract it before comparing signal: `pixels - black_level` is proportional to exposure
and gain. GenICam cameras read it from their `BlackLevel` node through a rule measured
for each model (`"chunk"` from the frame's chunk data, else `"node"`), so a model that
hasn't been through onboarding reports `None`.
It's the pedestal the camera adds, not a dark frame: the measured cameras add more at
high gain (a CM3 at 48 dB adds up to about 700 counts in `Mono16`), and a CM3's black
clamp makes long exposures at high gain unpredictable (see
[spinnaker.md](hardware/spinnaker.md#black-level)). YCbCr frames give the luma's.

Frames come in the camera's layout; the library never converts color:

- Mono and Bayer formats are `(height, width)`. A Bayer frame is the raw mosaic, and
  `frame.metadata["color_filter"]` names it (`"BayerRG"` and so on). In every other
  format it's `None`, so it says whether a frame needs demosaicing. Demosaic it yourself; with OpenCV, mind that its pattern names are
  shifted, so `"BayerRG"` is `cv2.COLOR_BayerBG2RGB`.
- `RGB8` is `(height, width, 3)` in R, G, B order.
- `YCbCr8_CbYCr` is `(height, width, 3)` in Cb, Y, Cr order, and `YCbCr422_8_CbYCrY` is
  `(height, width, 2)`: Y in channel 1, and Cb and Cr taking turns in channel 0, like
  OpenCV's `UYVY` (`cv2.COLOR_YUV2RGB_UYVY` converts it). Both use Y from 16 to 235.

On Windows before Python 3.13, `datetime.now()` and `time.time()` tick every 15.6 ms,
so a `not_before` taken from them can be up to 15.6 ms early, letting through a frame
exposed that much before the request. Python 3.13 and later don't have this problem.

### Preview

Preview is a state every camera has, for framing a shot and judging focus
([ADR 0007](adr/0007-preview-is-an-explicit-camera-state.md)). `start_preview()` enters
it, `stop_preview()` and `close()` leave it, and `camera.preview` is the current
`PreviewGeometry`, or `None`.

```python
camera.start_preview()  # the whole sensor, every pixel
frame = camera.preview_frame()  # blocks for the next image
show(frame.pixels, frame.pixel_format)  # scale for display yourself
camera.stop_preview()
```

- **Images are not converted.** `PreviewFrame.pixels` is at the camera's resolution
  and in its current pixel format, so a Mono16 camera previews in 16 bits. Scaling for
  a screen, zoom, pan, histograms and focus scores are the caller's.
  `frame.bit_depth` is the format's depth, `frame.full_scale` the value a saturated
  pixel reads, and `frame.black_level` and `frame.black_level_source` what a dark pixel
  reads and where that came from, as in a capture's metadata.
- **Zoom and pan on the host when you can.** A full-resolution preview of the whole
  sensor never touches the camera's geometry, so cropping it yourself is instant.
- **Ask for less to move less data.** `start_preview(region, max_size, min_size=...)`
  takes a `PreviewRegion` (or an `(x, y, width, height)` tuple) in fractions of the
  sensor, a cap on the longest side in pixels, and a floor. With `min_size` the camera
  reduces as far as it can while keeping at least that many pixels, so pass a view's
  size to get the nearest step above it; `max_size` alone gives the nearest step below
  its cap, which can be half. Use them for a viewfinder, thumbnails of several cameras
  on one link, or full-resolution pixels from a camera that only gives them zoomed
  (the Z7 II).
- **Each frame says what it shows.** `frame.geometry` is the region and size of that
  image, and `frame.timestamp` when it was taken. The region a camera applies lies
  within the one asked for, rounded to what it can deliver.
- **Each frame says how it compares with a capture.** `geometry.scale` is preview
  pixels per capture pixel: 1.0 shows every pixel a capture would have, 0.25 one in
  four each way, and above 1 the camera has enlarged it. `geometry.capture_size` is
  the capture's size in pixels that it's worked out from; on a body with selectable
  image sizes, the one selected. Both are `None` on a camera that doesn't say how
  large its captures are.
- **Changing a preview** is another `start_preview()` call. What it costs depends on
  the camera:

  | Change | GenICam cameras | Z7 II |
  |---|---|---|
  | Start | Immediate for the whole sensor | About 1 s |
  | Move a region of the same size | Immediate (a restart of 0.1–0.4 s on the IDS through IDS peak's GenTL producer) | About 0.5 s |
  | Change the region's size or `max_size` | Restart, 0.1–0.4 s | About 0.5 s, up to 0.8 s |
  | Stop | Restart if a region or `max_size` was used | 0.6 s |

- **Preview leaves the exposure alone.** A camera whose frame rate caps the exposure
  (the CM3) would speed up for a smaller image and shorten a long exposure, so the
  driver fits its frame rate to the exposure instead; where it can't, it crops whole
  frames on the host. With auto exposure on, the exposure is the camera's, and on a
  CM3 preview reaches as long a one as a capture ([exposure.md](exposure.md#auto-exposure)).
  Preview never runs the link above the `throughput_limit` set.
- **To build a preview into an application,** see [Building a live
  preview](preview.md): threading, when to ask the camera for a new region, display,
  capturing, and what each camera is like.
- **To look at a preview,** `el-devices preview <backend>` shows one in a window,
  with scroll to zoom, drag to move and `c` to capture. It's a development tool
  that needs OpenCV (`pip install "educelab-devices[viewer]"`); the subcommand
  isn't listed without it.
- **Captures refuse during preview**, with `PreviewError`. To capture, stop, capture
  and start again, and show the captured image meanwhile:

  ```python
  camera.stop_preview()
  frame = camera.capture_frame()
  camera.start_preview(region, max_size)
  ```

- **Settings can change during preview** and apply to the next images. `width` and
  `height` keep describing captures; the preview's size and region are in the
  `PreviewGeometry` that `start_preview()` returns and each frame's `geometry`.
- **`preview_frame(not_before=...)`** skips images from before a moment, such as the
  end of a focus step. A camera that can't time its frames raises `DeviceError`
  instead, as it does for `capture_frame()`.
- **On a gphoto2 body** the camera's own screens go blank while live view runs, and on
  the Z7 II they stay blank until `close()`, not `stop_preview()`.

### GenICam cameras

`SpinnakerCamera`, `AravisCamera` and `GenTLCamera` are all `GenICamCamera`s, which
`educelab.devices.cameras` exports for type hints and `isinstance` checks. Besides the
canonical settings they offer `TRIGGER` (`"Off"` or `"Software"`, where each capture
fires a software trigger), `THROUGHPUT_LIMIT` in MB/s (`None` while the camera's limit is
off), `FRAME_RATE` in Hz or `AUTO` on the models whose rate behavior was verified
([exposure.md](exposure.md)), the camera's auto modes by their native names (`ExposureAuto`, `GainAuto`), the
camera's on-board processing under its native names (below), white balance on color cameras as
`BalanceWhiteAuto` (`Off` or `Continuous`) with `balance_ratio_red` and
`balance_ratio_blue` (gains relative to green, writable while `BalanceWhiteAuto` is
`Off`), and
the read-only `current_throughput`, `resulting_frame_rate` and `link_speed`, each only
where the camera has the feature. `link_speed` is in MB/s: the camera's
`DeviceLinkSpeed`, or the nominal rate of its USB speed (625 for USB 3, 60 for USB 2)
on cameras that only name it. Settings that a camera offers only in some pixel formats
(white balance isn't in Mono formats) appear and disappear with `pixel_format`. Frames
record the white balance in their metadata, under the same names. The sensor's mosaic
is `camera.color_filter` in any format, or `None` on a mono sensor; a frame's
`color_filter` names it only when the frame is in a Bayer format.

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

Cameras open as they're found: the driver changes only what it must to stream (the
trigger and the region of interest, and a pixel format it can't shape) and turns on
chunk mode where the camera has it, and leaves everything else, including a color camera's on-camera processing, as the last program
set it. The `RGB8` and YCbCr formats are processed on the camera (sharpening, and
saturation, gamma or hue where they're on); only Bayer formats are what the sensor saw.
See [spinnaker.md](hardware/spinnaker.md#color).

In chunk mode each frame carries the exposure, gain and black level it was taken with,
and its metadata reports those rather than the settings. So the frame in flight when
`exposure_time` changes says what it really integrated, and is dated by it. Chunk mode
stays on after `close()`, like the trigger. Cameras without it (the IDS) report the
settings, and the driver guesses the in-flight frame's exposure
([exposure.md](exposure.md)).

`diagnostics()` returns counters for diagnosing a stream that stops sending, where the
camera and backend have them: the camera's `transmit_failures` and `link_recoveries`,
and, through GenTL, the stream's `frames_started`, `frames_delivered`, `underruns`,
`buffers_announced`, `buffers_queued` and `buffers_awaiting_delivery`. Keys differ
between cameras and backends, and a counter that can't be read is left out.

Frame timestamps are measured against `host_time()`, a fine-grained `time.time()`; use
it to time a capture against its frame.

A USB camera linked slower than USB 3 logs a warning at open, where it reports its USB
speed (`U3VCurrentSpeed`). Replug it; a USB 2 link can't carry what the camera sends.

#### Exposure

The exposure set is the exposure integrated, in every capture mode and in preview, or
the write raises `CommandRejected` and changes nothing. `exposure_time`'s range is true
for the camera's current state, so re-read it after a write that moves the frame period:
`pixel_format`, `throughput_limit`, `trigger` or `frame_rate`. See
[exposure.md](exposure.md).

#### Several cameras

Cap each camera's `throughput_limit` to share a USB link, idle cameras on their
software trigger, and fire `trigger()` on each camera before collecting frames for a
shot together. See [multi-camera.md](multi-camera.md).

#### A stalled stream

A free-running camera can stop sending frames while it's still acquiring. On the lab's
Windows rig, one of five CM3s on a shared hub did once, and stayed silent until it was
closed (`docs/hardware/usb3-vision.md`, Hazards). The cause wasn't found, and it couldn't
be made to happen again.

The capture then waits out its timeout and raises `StreamStalled`, a `DeviceTimeout`
whose message and `.counters` hold the camera's `diagnostics()` at that moment. A capture
that received any frame, even a stale or incomplete one, raises a plain `DeviceTimeout`
instead, and so does a software-triggered capture, where a lost trigger looks the same,
and one whose timeout is no longer than the exposure time. So does one with no frame
since a `throughput_limit` write: a CM3 sends nothing for many frame periods after its
limit is lowered, then carries on ([multi-camera.md](multi-camera.md)).
The driver doesn't retry (see section 8): whether a scan can wait for a recovery is the
app's call. Log the counters, then try these in order, each followed by a capture:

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
happened by itself is unknown. When one happens, record which step cleared it in
`usb3-vision.md`.

A frame's `metadata` holds:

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

### Focus drives

`focus_steps` counts steps from `last_limit`. A move that fails partway for any reason
other than reaching a limit (a timeout, a lost connection) leaves the lens somewhere
unknown, so both become `None` until the next `drive_to_limit()`.

### Hubs

`power_cycle()` turns the port back on even if the wait is interrupted (e.g. by Ctrl-C).

### Printers

A printer prints a batch of numpy images and returns once the printer says it's done.
Each image is one of the `ImageKind`s the printer lists in `capabilities.image_kinds`,
and every image in a batch is the same kind:

| Kind | Layout |
|---|---|
| `BILEVEL` | 2-D `bool`; `True` is ink |
| `GRAYSCALE` | 2-D `uint8`; 0 is black, 255 is no ink |
| `COLOR` | `uint8` of shape `(rows, columns, 3)`, RGB |

Rows run across the media and columns along it. Hold a label so the print reads left to
right: row 0 is at the top, and column 0 printed first. Row 0 is the top of the
printable area, not of the media, so an image shorter than `media().printable_height`
sits at the top. Read `media()` before laying out a label; it's read from the printer
each call, so it follows a swapped cassette, and it's `None` with nothing loaded.
`capabilities.resolution_dpi` converts millimetres to dots, across and along the media.

`cut` is `CutMode.EACH` (cut after every image) or `CutMode.END` (cut once, after the
last). A printer refuses a mode it doesn't list in `capabilities.cut_modes` rather than
approximate it, so the default `EACH` fails on a printer that can only cut at the end;
pass `cut` explicitly in code meant for any printer. How a printer achieves a mode, and
what it costs in media, is in its hardware doc.

Everything is checked before anything is sent: a bad image or cut raises `TypeError` or
`ValueError` and prints nothing. If the printer fails partway, `PrintError.printed`
says how many images it confirmed. At least that many came out, so a batch can be
resumed from `images[error.printed:]`, at the risk of a duplicate where the printer
confirms only whole batches. A `DeviceTimeout` or `NotConnected` partway carries no
count: how much printed is unknown, so check the output before resuming.

### Settings

Camera settings and a stage's `speed()` are `Setting`s. A `Setting` says what it accepts:

- `choices`: only these values (e.g. a DSLR's shutter speeds, as seconds).
- `minimum` and `maximum`: any value in range, when there are no choices.
- `step`: the hardware takes only `minimum + k * step` and rounds anything else itself.

A value is stored as the setting's own type, so an int written to a float setting such as
`exposure_time` reads back as a float.

A setting's `value` is `None` while the device is in a state the setting can't express as a
value, such as a DSLR at Bulb (`exposure_time`) or Auto ISO (`iso`). The setting is still
listed with what it accepts, and writing one of those values leaves that state. Code that
reads `.value` must handle `None`.

A setting with `accepts_auto` also takes `AUTO` (`educelab.devices.settings`, exported by
`educelab.devices.cameras`): the library chooses the value, as that setting documents,
and the setting reads `AUTO` while it does. It isn't an alias for a camera's own auto
mode. GenICam cameras' `frame_rate` is the first.

Code that searches for a value, like automatic exposure calibration, should use
`setting.nearest(value)` to get one the camera will keep exactly. It picks the closest
allowed value, breaking ties toward the lower one. `direction="down"` picks the largest
allowed value not above `value`, and `direction="up"` the smallest not below it. A value
outside the allowed range gives the closest allowed value at that end of the range.
With `strict=True`, a value more than half a step past either end raises `ValueError`
instead, for rounding a value someone typed without quietly replacing one far off.

A `Setting` is a snapshot. What one setting accepts can depend on others (maximum exposure
on frame rate, shutter speeds on the exposure mode), so read it again after changing
anything else.

### Light levels

`level(id)` and `color(id)` report the hardware's levels when the driver can read them.
Otherwise they report the last value set since `open()`, or `None` if nothing has been set.
`open()` doesn't change the lights, so reconnecting mid-session leaves them as they were.

`concurrency` says whether the channels can be lit together. On an `INDEPENDENT` light
each channel keeps its level. On an `EXCLUSIVE` light (MISHA) only one channel is lit at a
time: setting a channel above 0 turns the others off, and the getters report them as 0.
Setting an unlit channel to 0 changes nothing. Nothing raises either way, so check
`concurrency` before planning a capture that lights two channels at once.

### Stage speed, homing, and rotary axes

`speed()` is a `Setting` named `"speed"`, in mm/s if the stage has any linear axis and deg/s
if it is rotary only. Stages with fixed speeds (the Foldio360) list them as `choices`;
others (GRBL feed rates) give a range. `set_speed()` applies to later moves and jogs.

Positions are only as fine as the hardware counts them. A stage that counts whole degrees
(the Foldio360) rounds targets to the nearest degree and accepts a move that lands within
±1° of it, so compare its positions with that tolerance, not exactly. The stage's hardware
doc gives its resolution.


`can_home` says the stage has a hardware reference, such as limit switches, that `home()`
can find. `home()` raises `NotImplementedError` on stages without one. `requires_homing`
(which implies `can_home`) means the stage refuses to move until it has been homed on the
current connection.

`move_to()` is absolute. On a wrapping axis, 720° is the same position as 0°, so
`move_to({"theta": 720})` from 0 doesn't move, and repeating any `move_to()` does nothing.
Whole turns are relative moves: `move_by({"theta": 720})` turns twice. If you want
positions that count turns, use a rotary axis that doesn't wrap. Its position keeps
counting past 360, at the cost of losing the count on a reconnect or power cycle.

---

## 10. Developing without hardware

Every role has a simulated device in its subpackage: `SimulatedCamera`,
`SimulatedFileCamera`, and `SimulatedFocusDrive` in `cameras`, `SimulatedLight` in
`lights`, `SimulatedStage` in `stages`, `SimulatedHub` in `hubs`, and `SimulatedPrinter`
in `printers`. They behave like real devices: moves take time and can be stopped,
captures take the exposure time, and focus drives hit limits. They pass the same contract tests (`tests/contracts/`) as the real
drivers, so code that works against a simulation should work against the hardware.
`SimulatedPrinter` keeps each batch it prints in `printer.printed`, with its cut mode;
`load(media)` swaps the media, and `load(None)` empties it, so `print()` raises
`PrintError`. Its default takes bilevel images only, like the lab's label printer; pass
`capabilities=` to simulate a grayscale or colour printer.
`SimulatedFileCamera(bulb=True, auto_iso=True)` starts with `exposure_time` and `iso`
reading as `None`, like a DSLR at Bulb and Auto ISO. `SimulatedCamera(color=True)` acts
like a colour camera with a `BayerRG` mosaic: it also offers `RGB8`, `BayerRG8` and
`BayerRG16`, starts in `RGB8`, and offers `balance_ratio_red` and `balance_ratio_blue`,
which tint its frames. With `auto=True` it also offers `BalanceWhiteAuto`, starting at
`Continuous`, which evens its tint out. (A real colour camera may open in a Bayer format:
the CM3-U3-31S4C does.)
`SimulatedCamera(auto=True)` offers `ExposureAuto` and `GainAuto` (`Off` or `Continuous`)
under their GenICam names, starting at `Continuous`. While one is on, `exposure_time` or
`gain` is read-only and changes a little from frame to frame, as the frame metadata shows.
As on real cameras, exposure is adjusted first, so with both on, gain stays at its minimum;
turn `ExposureAuto` off to see gain move. `SimulatedCamera(sensor_size=(w, h))` reports a
sensor larger than its frames, like a camera that crops (the IDS U3-36P0XCP does).
Both simulated cameras take `pattern="chart"`, a test chart with detail down to single
pixels for checking previews by, and `focus=SimulatedFocusDrive(sharp_at=...)`, which
blurs the image by the lens's distance from sharp. `host_crop` previews a camera of
your own by cropping its frames, as the simulated ones do; see
[Building a live preview](preview.md#11-developing-off-the-rig).

`el-devices simulate` runs each one through a few operations, which is a quick way to
check an install.

---

## 11. Writing a driver

Subclass the role ABCs your hardware offers. The public methods are already written: they
take the lock, check the device is open, and validate arguments against what you declare
(`channels`, `axes`, `ports`, `Setting` ranges). They then call protected hooks that you
implement (`_open`, `_close`, `_set_level`, `_move_to`, and so on). Device-specific rules
(a wavelength table, an alarm state) go in your hooks.

A light's `concurrency` describes what the hardware does; the base class never turns other
channels off for you. Declare `EXCLUSIVE` only when lighting one channel already turns the
others off, and the base then records them as 0.

- If your driver records `stop()` requests (as a flag or event), clear them in
  `_motion_starting()`, which every move, homing, and jog calls first under the lock.
  Clearing them anywhere later can lose a stop that arrived while the move was starting.
- Import the vendor SDK lazily with `educelab.devices.errors.import_optional()`.
- Test protocol logic against a fake transport, and subclass the role's contract class
  from `tests/contracts/` with a `make_device` fixture.
- Record what you learn about the hardware in `docs/hardware/<model>.md`.

---

## Keeping this guide honest

Consumers depend on the behavior described here, so this guide is part of the package's
contract. Change a role or the `Device` base in a way a caller could notice (a new
method, a changed default, a different exception) and update this file in the same change.
