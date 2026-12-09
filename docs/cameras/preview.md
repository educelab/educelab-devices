# Live preview

Preview is a live view for framing a shot and judging focus. Every camera has it, as a state the camera is in ([ADR 0007](../adr/0007-preview-is-an-explicit-camera-state.md)). `start_preview()` enters the state, `stop_preview()` and `close()` leave it, and `camera.preview` is the current `PreviewGeometry`, or `None` when the camera isn't previewing.

This page covers what preview does, how each lab camera behaves, and how to build a viewer on it. To drive a lens while you watch, see [Focus](focus.md).

The lab cameras are named by model: the CM3-U3 cameras (FLIR), the IDS U3-36P (IDS) and the Nikon Z7 II (the Z7 II). The [hardware overview](../hardware/cameras/index.md) lists them.

Examples on this page assume an open `camera`:

```python
camera.start_preview()  # the whole sensor, every pixel
frame = camera.preview_frame()  # blocks for the next image
show(frame.pixels, frame.pixel_format)  # scale for display yourself
camera.stop_preview()
```

## Try it

`el-devices preview <backend>` shows a camera's preview in a window. Scroll to zoom, drag to move and press `c` to capture. `el-devices preview simulated` works without hardware. The viewer is a development tool that needs OpenCV (`pip install "educelab-devices[viewer]"`); the subcommand isn't listed without it.

## How preview works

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
  CM3, preview can reach an exposure as long as a capture's ([Exposure](exposure.md#auto-exposure)).
  Preview never runs the link above the `throughput_limit` set.
- **Captures refuse during preview**, with `PreviewError`. Stop the preview first; [Capturing from a preview](#6-capturing-from-a-preview) has the pattern.
- **Settings can change during preview** and apply to the next images. `width` and
  `height` keep describing captures; the preview's size and region are in the
  `PreviewGeometry` that `start_preview()` returns and each frame's `geometry`.
- **`preview_frame(not_before=...)`** skips images from before a moment, such as the
  end of a focus step. A camera that can't time its frames raises `DeviceError`
  instead, as it does for `capture_frame()`.
- **On a gphoto2 body** the camera's own screens go blank while live view runs, and on
  the Z7 II they stay blank until `close()`, not `stop_preview()`.

## Preview on each camera

| | CM3-U3-50S5M | IDS U3-36PxXCP | Nikon Z7 II |
|---|---|---|---|
| Whole view | 2448 × 2048 at 36 frames/s | 5136 × 3856 at 8 frames/s | A JPEG 1024 px wide |
| Full resolution | Any region | Any region | Zoomed only: regions up to 0.12 of the width in FX |
| Change the region | Move 4 ms, resize 0.1 s, then a frame or two | Move 6 ms, resize 0.3 s, then a frame or two (through IDS peak, a move is a restart, measured at 0.09 s) | About 0.5 s |
| Deeper formats | `Mono16` (12 bits) | `Mono10g40IDS` | No |
| Times its frames | Yes | Through Aravis; not through IDS peak | By arrival |

- **Z7 II:** the camera has three zoom levels and the driver picks the tightest that
  holds the region, then crops, so any region works and always shows all of what was
  asked for. Detail comes in steps: the whole view and any region wider than a quarter
  of it are cut from a 1024-pixel image, so a region a third of the width is about 340
  pixels across, and one just under a quarter is 1024. Ask with `min_size`: a
  `max_size` just under a frame's width costs half the pixels. Its screens go blank while live
  view runs and stay blank until `close()`. On macOS, `ptpcamerad` must be killed
  before opening ([setup](../setup/macos.md#gphoto2)).
- **GenICam cameras through Aravis:** the smallest regions run at 60 frames/s on the
  IDS. Drawing can't keep up with that; draw at the display's rate and let frames go.
- **Details and measurements** are in [USB3 Vision cameras](../hardware/usb3-vision.md#preview)
  and [gphoto2 cameras](../hardware/gphoto2-cameras.md).

## Building a preview into an application

This part is for developers whose application shows a camera's preview: a viewfinder for framing, a zoomed view for focusing, thumbnails of several cameras. It builds on the API above and comes from writing `el-devices preview` and running it on the lab's cameras.

`el-devices preview` is the reference: one file, [`app/preview.py`](https://github.com/educelab/educelab-devices/blob/main/src/educelab/devices/app/preview.py), with every pattern below in it. Run it against a camera before you write your own (`el-devices preview --help`).

### 1. Take frames on a worker thread

`preview_frame()` blocks until the camera has an image, and `start_preview()` blocks
while the camera changes: about 0.5 s on the Z7 II, up to 0.4 s on the others. Call
either from the UI thread and the UI stops for that long. A drag then lags by seconds.

So one thread per camera owns every preview call, and the UI thread only reads what it
publishes. This is a sketch: it omits imports (`threading`, `DeviceError`), starting and
stopping the thread, and `pause()`/`resume()`, which `_Feed` in the viewer has:

```python
class Feed:
    """Previews one camera on its own thread; the UI reads `frame`."""

    def __init__(self, camera, view_size):
        self.camera, self.view_size = camera, view_size
        self.frame = None  # the newest PreviewFrame
        self.error = None  # set if the camera fails
        self._asked = []  # at most one region waiting
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def ask(self, region):
        """Preview `region` from the next frame on; only the latest counts."""
        with self._lock:
            self._asked = [region]

    def _run(self):
        try:
            while not self._stop.is_set():
                with self._lock:
                    asked, self._asked = self._asked, []
                if asked:
                    self.camera.start_preview(asked[0], min_size=self.view_size)
                self.frame = self.camera.preview_frame()
        except DeviceError as exc:
            self.error = exc
```

- **Only the newest request matters.** A user who scrolls ten notches wants the last
  region, not ten camera changes. Keep one pending request and overwrite it.
- **Only the newest frame matters.** Publish the latest and let the UI take it when it
  redraws. Don't queue frames: a UI that falls behind should skip, not lag.
- **Hand errors to the UI thread** and stop the loop. Don't retry in the worker.
- **In Qt,** the worker is a `QThread` (or a plain thread) and the publish is a signal
  carrying the frame. Emit from the worker, connect queued, and drop a frame if the
  previous one hasn't been drawn. The devices themselves stay framework-free
  ([ADR 0001](../adr/0001-framework-free-blocking-device-apis.md)).

Devices are thread-safe, so the UI thread may still call the camera, e.g. to change a
setting. It takes turns with the worker: a setting written during a `preview_frame()`
waits for that frame.

### 2. Let input settle before asking the camera

Changing the region costs something on every camera ([the table above](#how-preview-works)). Scrolling and dragging produce dozens of regions a second.

- **Wait for input to stop**, about 0.2 s, before asking for the new region. Never ask
  while the mouse button is down.
- **Show what is pending.** Draw the outline of the requested region on the current
  image until a frame of the new region arrives. Otherwise the half second on the
  Z7 II reads as a hang.
- **Moves are cheaper than size changes** on GenICam cameras: a region of the same size
  only moves the camera's offsets, without a restart. A pan that keeps the zoom level is
  nearly free; a zoom is not.

### 3. Ask for what the widget can show

`start_preview(region, max_size, min_size=...)` reduces at the camera where it can, so
less data crosses the link. Cameras reduce in steps (GenICam decimation by 2, then
every n-th pixel on the host; the Z7 II's live-view sizes), so ask by the size you
need and let the driver find the step.

- **`min_size` is the widget's longest side in device pixels.** The camera reduces as
  far as it can while keeping at least that many, so the image is the nearest step at
  or above the widget, and the widget scales it down a little. A 1000-pixel view of a
  20 MP sensor gets about 1280 pixels across from the IDS, not 5136 or 852.
- **`max_size` is a hard cap**, for when data matters more than detail. The image is
  then the nearest step at or below it, which can be half the size: 1024 pixels into a
  cap of 880 gives 512. Use both to bound a view from both sides.
- **Zooming in is asking for a smaller region with the same `min_size`.** Once the
  region has fewer capture pixels than the widget, the camera sends every pixel and the
  preview is at full resolution (`scale` 1.0): that is the view for judging focus.
- **Enlarge without smoothing** when the region is smaller than the widget, so one
  sensor pixel is a visible square.
- **The other way to zoom** is to preview the whole sensor with neither size and crop
  on the host. Zoom and pan are then instant, but every frame is a full one: 8 frames/s
  and 20 MB each on the IDS. It suits a single camera and a short session.
- **Thumbnails** are `start_preview(max_size=200)` per camera. Five cameras on one USB 3
  link can't all send full frames at full rate; five thumbnails are a small load.

### 4. Trust the frame's geometry, not your request

A camera rounds the region to what it can deliver, and reports what it applied.

- **Map pointer positions through `frame.geometry.region`**, the region the image on
  screen shows, not the one you last asked for. They differ by rounding always, and by
  a whole zoom step while a change is pending.
- **Regions are fractions of what captures cover.** On the Z7 II that is the image area
  (FX, DX, 5:4, 1:1 or 16:9), not the sensor.
- **Show the scale.** `frame.geometry.scale` is preview pixels per capture pixel, so
  `f"{scale:.0%}"` is the familiar 25%, 100%, 200%. It tells the user whether the view
  is good enough to focus by: on the Z7 II it stays at 12% from the whole view down to
  a region a quarter of the width, then steps to 50%, 100% and 200%. It's `None` where
  a camera doesn't say how large its captures are. `geometry.capture_size` turns a
  region into capture pixels.
- **The applied region lies within the one asked for**, so it can be slightly smaller.
  The image size changes by a pixel or two between regions; don't resize the window to
  follow it.
- **Frames from before a change never arrive labelled as the new region.** The driver
  drops them, so `frame.geometry` is always the geometry that frame was taken with.

### 5. Display is yours

Preview images are not converted ([ADR 0007](../adr/0007-preview-is-an-explicit-camera-state.md)):
they come at the camera's bit depth and pixel format.

- **Scale by `frame.full_scale`**, the value saturated pixels read. It's below the
  format's range where the camera saturates lower: the CM3's `Mono16` holds 12 bits at
  the top, in steps of 16, and saturated pixels read 65504 (sharpening lifts a few to 65520). Treat
  `pixels >= frame.full_scale` as clipped. `frame.bit_depth` is the format's
  depth (16 there), as a capture's `metadata["bit_depth"]` is, and captures carry the
  same `metadata["full_scale"]`.
- **Scale to 8 bits for the screen only.** Keep the original for histograms, focus
  scores and clipping: a pixel at `full_scale` is clipped. Shifting right by
  `full_scale.bit_length() - 8` keeps the top 8 bits of either alignment; `eight_bit()`
  in the viewer does that.
- **gphoto2 bodies send `RGB8`** from a JPEG, already display-ready.
- **Bayer formats arrive raw**, as the mosaic the sensor saw. A reduced or cropped
  preview may not keep the mosaic `color_filter` names: the driver doesn't align its
  crops and strides to the 2 × 2 pattern. Show it as mono, or demosaic a whole-image
  preview yourself.

#### Color cameras: preview in `RGB8` or YCbCr

For a color preview, have the camera demosaic: select `RGB8` or `YCbCr422_8_CbYCrY` for
previewing, and the raw format for capturing.

```python
camera.set_setting("pixel_format", "YCbCr422_8_CbYCrY")  # or "RGB8"
camera.start_preview(region, min_size=view_size)
...  # show cv2.cvtColor(frame.pixels, cv2.COLOR_YUV2RGB_UYVY)
camera.stop_preview()
camera.set_setting("pixel_format", "BayerRG8")
camera.set_setting("throughput_limit", cap)  # a format change resets it
frame = camera.capture_frame()
```

- **It's the same image.** On the CM3-U3-31S4C, `RGB8` matches OpenCV's bilinear
  demosaic of the `BayerRG8` frame to within the noise, with the same white balance,
  and the YCbCr formats are `RGB8` encoded with Y from 16 to 235.
- **Only while the camera's processing is off.** The camera can also saturate,
  gamma-correct, hue-shift and sharpen `RGB8` and YCbCr, never Bayer. The driver opens
  a camera as it finds it, so check those settings (in SpinView) if colors look wrong.
  Sharpening is on by default, and mild.
- **YCbCr422 is the faster one:** about 31 frames/s of the whole 2048 × 1536 image
  against 21 for `RGB8` and 55.6 for `BayerRG8`. `RGB8` is 3 bytes a pixel, three times
  the link a Bayer format needs ([Sharing a USB link](../hardware/usb3-vision.md#sharing-a-usb-link)).
- **Switching costs about 0.2 s each way:** 0.13 s for the format change and the rest
  for the first new frame. Budget for it in a capture's round trip (section 6).
- **Compare them in `el-devices preview`:** `f` and `F` step through the camera's
  pixel formats while it previews, and the overlay names the one showing. A change
  during preview keeps the region and takes 0.15–0.21 s to the first new frame on the
  CM3-U3-31S4C. The viewer shows what the camera sends: `RGB8` in color, Bayer as its raw mosaic in grey, and YCbCr as its Y channel only, which the overlay marks "(Y only)".
- **To see exactly what the sensor delivers,** keep the Bayer format and demosaic it
  yourself: `cv2.COLOR_BayerBG2RGB` for the camera's `BayerRG` (OpenCV names a pattern
  by its second row).

### 6. Capturing from a preview

Captures raise `PreviewError` during preview. To take one:

```python
feed.pause()  # the worker lets go of the camera
camera.stop_preview()
frame = camera.capture_frame()  # or capture_files()
camera.start_preview(region, min_size=view_size)
feed.resume()
```

- **A capture is the whole sensor**, whatever region was previewed. Show the captured
  image while the preview restarts.
- **Budget for the round trip:** nothing on a GenICam camera previewing the whole
  sensor, a restart each way (0.1–0.4 s) if a region or `max_size` was in use, about
  0.2 s each way to switch a color camera's pixel format (section 5), and about 1.6 s
  on the Z7 II.
- **Pause the worker first.** Otherwise it calls `preview_frame()` on a camera that is
  no longer previewing. The `Feed` above leaves pausing out; `_Feed` in the viewer has
  it.

### 7. Focusing

- **Wait for the lens with `not_before`.** After a focus step,
  `preview_frame(not_before=datetime.now(UTC))` returns an image taken after the step.
  A focus score from an earlier image belongs to the previous position.
- **Not every camera can time its frames.** One that can't raises `DeviceError` for
  `not_before` (the IDS through IDS peak's GenTL producer). Check
  `camera.timestamp_source` on GenICam cameras, and fall back to discarding a couple of
  frames. gphoto2 bodies time by arrival, so `not_before` always works there.
- **Score at full resolution.** A reduced preview hides focus errors smaller than its
  reduction, so zoom until the region is under the widget's size (section 3).

### 8. Exposure and settings

- **Preview keeps the exposure as captures do** ([Exposure](exposure.md)). What you
  see is what a capture gets, unless auto exposure is on.
- **A smaller region can run faster.** On a GenICam camera the driver fits the frame
  rate to the exposure in every region, so with `frame_rate` at `AUTO` a short exposure
  speeds up as you zoom, and a long one is kept. A region the camera can't fit falls
  back to cropping the whole frame on the host.
- **Auto exposure reaches what a capture does.** With `frame_rate` at `AUTO`, a
  decimated CM3 preview lowers its throughput limit until auto exposure can go as long
  as in a capture, at about half the frame rate the limit would allow
  ([Exposure](exposure.md#auto-exposure)). At the limit's minimum it can't, and
  reaches about half; a preview with no `max_size` or `min_size` always matches. A
  held `frame_rate` keeps the limit and caps auto exposure at one period.
- **The throughput limit reads what preview uses.** During preview,
  `throughput_limit` can read lower than the one set; stopping puts it back.
- **Try it in `el-devices preview`:** `e` and `E` double and halve the exposure, `t`
  cycles `frame_rate` through `AUTO` and a few fixed rates, and the overlay shows the
  exposure asked for beside the one the camera kept.

### 9. When it goes wrong

- **`DeviceTimeout` and `StreamStalled`** from `preview_frame()` mean no image came.
  Stop the preview, tell the user, and offer to restart; `camera.diagnostics()` says
  more on GenICam cameras ([A stalled stream](genicam.md#a-stalled-stream)).
- **`close()` ends preview**, as does `stop_preview()`. Both put a camera's geometry
  back; a crash doesn't, but the next `open()` does.
- **Set a `capture_timeout` that fits a preview.** The default is loose, for captures;
  a viewfinder that hasn't had a frame in 3 s has a problem worth showing.

### 10. Developing off the rig

The simulated cameras can stand in for the lab's while a viewer is built and tested.

- **Use the test chart.** `SimulatedCamera(2448, 2048, pattern="chart")` renders a
  CM3-sized chart with detail down to single pixels: a Siemens star, bars 1, 2 and
  3 px wide each way, a 64-px grid, a step wedge, and a patch that clips. On it, a
  reduced preview shows aliasing in the bars, 100% shows each pixel, and the grid
  shows where a region landed. Frames carry noise, so a live view can be told from a
  frozen one. `el-devices preview simulated` shows it.
- **Focus against it.** Give the camera `focus=SimulatedFocusDrive(sharp_at=...)` and
  it blurs by the drive's distance from sharp, one pixel per `BLUR_STEPS_PER_PX` (25)
  steps, so a focus aid or sweep can be built before the hardware is free.
- **Preview a camera of your own** by cropping its frames with `host_crop` from
  `educelab.devices.cameras`: `host_crop(region, max_size, sensor=..., frame=...,
  min_size=...)` plans the crop, `.apply(frame)` makes each preview image, and
  `.geometry` is what `_start_preview()` returns. That is all the simulated cameras do.
