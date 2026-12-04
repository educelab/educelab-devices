"""``el-devices preview``: look at a camera's preview in a window.

A development tool for framing, focus and debugging preview. It needs OpenCV
(the ``[viewer]`` extra), and the subcommand isn't offered without it.
"""

import argparse
import importlib.util
import logging
import sys
import textwrap
import threading
import time
from typing import TYPE_CHECKING, Any

from educelab.devices.app import _macos
from educelab.devices.app._preview import positive_int
from educelab.devices.errors import DeviceError, FocusLimitReached, import_optional

if TYPE_CHECKING:
    import numpy as np
    import numpy.typing as npt

    from educelab.devices import DeviceInfo
    from educelab.devices.cameras import Camera, PreviewFrame
    from educelab.devices.cameras.simulated import SimulatedFocusDrive

logger = logging.getLogger(__name__)

BACKENDS = ("gphoto2", "aravis", "spinnaker", "gentl", "simulated")
TITLE = "el-devices preview"
SMALLEST = 0.02
# Input settles this long before the camera is asked for the new region.
SETTLE_S = 0.2
# How long the window handles the mouse and keys between redraws.
TICK_MS = 15
# Room left for the window's title bar, in points.
TITLE_BAR = 40
# What t cycles frame_rate through after AUTO, where the camera allows them.
FIXED_RATES = (10.0, 5.0, 2.0, 1.0)
# How often the overlay's exposure and rate are read from the camera.
TIMING_READ_S = 0.5
# OpenCV's macOS window reports scrolling in points; elsewhere, 120 a notch.
POINTS_PER_NOTCH = 40
WHEEL_PER_NOTCH = 120

CONTROLS = """\
controls, with the window focused:
  scroll, or + and -   zoom in and out, about the pointer
  drag, or w a s d     move the region
  r                    back to the whole sensor
  c                    stop, capture, and resume the preview
  f and F              next and previous pixel format
  e and E              double and halve the exposure
  t                    cycle frame_rate: AUTO, then fixed rates
  [ and ]              simulated: move the focus nearer or farther
  q or Esc             quit

The simulated camera is CM3-sized and shows a test chart, sharp at the focus
it starts at.
"""
# Focus steps per [ or ] on the simulated camera: a pixel of blur each.
FOCUS_KEY_STEPS = 25


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    if not has_opencv():
        return
    parser = subparsers.add_parser(
        "preview",
        help="show a camera's preview in a window, to zoom, move and capture",
        description=textwrap.fill(
            "Show a camera's preview in a window. The window never shows more "
            "than --window pixels on its longest side: a larger region is "
            "reduced by the camera or the driver, and a smaller one arrives at "
            "full resolution and is enlarged without smoothing. The overlay "
            "shows the region and size the camera reports, the frame rate, and "
            "the exposure asked for beside the one the camera kept.",
            78,
        ),
        epilog=CONTROLS,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("backend", choices=BACKENDS)
    parser.add_argument("--serial", help="which camera (default: the first found)")
    parser.add_argument("--port", help="gphoto2: libgphoto2 port, e.g. usb:020,007")
    parser.add_argument("--producer", help="gentl: the .cti file to use")
    parser.add_argument(
        "--window",
        type=positive_int,
        default=1024,
        metavar="PIXELS",
        help="the window's longest side (default: 1024, a Z7 II frame's width)",
    )
    parser.add_argument("--pixel-format", help="set this first, e.g. Mono16")
    parser.add_argument(
        "--frames", type=positive_int, metavar="N", help="quit after this many frames"
    )
    parser.set_defaults(func=run)


def has_opencv() -> bool:
    try:
        return importlib.util.find_spec("cv2") is not None
    except (ImportError, ValueError):
        return False


class View:
    """The square region asked for, in fractions of the sensor, and what
    scrolling and dragging do to it."""

    def __init__(self) -> None:
        self.region = (0.0, 0.0, 1.0)
        # What the image on screen shows, and its size in pixels.
        self.shown = (0.0, 0.0, 1.0, 1.0)
        self.size = (1, 1)
        self.pointer = (0, 0)
        self.dragging = False
        self.changed_at: float | None = None

    def set(self, x: float, y: float, side: float) -> None:
        side = min(max(side, SMALLEST), 1.0)
        region = (min(max(x, 0.0), 1.0 - side), min(max(y, 0.0), 1.0 - side), side)
        if region != self.region:
            self.region = region
            self.changed_at = time.perf_counter()

    def zoom(self, notches: float, at: tuple[int, int] | None = None) -> None:
        """Zoom in by ``notches`` of a scroll wheel, keeping the sensor point
        under the pixel ``at`` (the middle by default) where it is."""
        width, height = self.size
        at_x, at_y = (width / 2, height / 2) if at is None else at
        x, y, side = self.region
        shown_x, shown_y, shown_w, shown_h = self.shown
        point_x = shown_x + at_x / width * shown_w
        point_y = shown_y + at_y / height * shown_h
        new = min(max(side * 0.8 ** min(max(notches, -3.0), 3.0), SMALLEST), 1.0)
        scale = new / side
        self.set(point_x - (point_x - x) * scale, point_y - (point_y - y) * scale, new)

    def move(self, dx: float, dy: float) -> None:
        """Move by fractions of the region's own size."""
        x, y, side = self.region
        self.set(x + dx * side, y + dy * side, side)

    def drag_to(self, pointer: tuple[int, int]) -> None:
        width, height = self.size
        before, self.pointer = self.pointer, pointer
        if self.dragging:
            dx, dy = before[0] - pointer[0], before[1] - pointer[1]
            self.move(dx / width, dy / height)

    def settled(self) -> bool:
        """Whether a change is waiting and input has stopped for long enough."""
        if self.changed_at is None or self.dragging:
            return False
        return time.perf_counter() - self.changed_at >= SETTLE_S

    def request(self) -> tuple[float, float, float, float] | None:
        """The region to ask the camera for; None for the whole sensor."""
        x, y, side = self.region
        return None if side == 1.0 else (x, y, side, side)


def eight_bit(pixels: "npt.NDArray[Any]", full_scale: int) -> "npt.NDArray[np.uint8]":
    """``pixels`` scaled to 8 bits by the value they saturate at, for display
    only: the top 8 of the bits that ``full_scale`` uses."""
    import numpy as np

    if pixels.dtype == np.uint8:
        return pixels
    return (pixels >> max(full_scale.bit_length() - 8, 0)).astype(np.uint8)


def shown_pixels(pixels: "npt.NDArray[Any]", pixel_format: str) -> "npt.NDArray[Any]":
    """What the window shows of a frame: YCbCr frames' Y as grayscale, since
    the viewer doesn't convert color. Y is the second byte of each pixel in
    both YCbCr layouts the driver offers."""
    return pixels[..., 1] if pixel_format.startswith("YCbCr") else pixels


def shown_format(pixel_format: str) -> str:
    """The pixel format's name for the overlay, saying when the window shows
    only part of it."""
    return (
        f"{pixel_format} (Y only)" if pixel_format.startswith("YCbCr") else pixel_format
    )


def run(args: argparse.Namespace) -> int:
    cv2 = import_optional("cv2", extra="viewer")
    view = View()
    _macos.accept_first_clicks()
    limit = _window_limit()
    cv2.namedWindow(TITLE, cv2.WINDOW_AUTOSIZE)
    cv2.setMouseCallback(TITLE, _mouse_handler(cv2, view))
    focus = _simulated_focus() if args.backend == "simulated" else None
    with _open(args, focus) as camera:
        if args.pixel_format:
            camera.set_setting("pixel_format", args.pixel_format)
        # At least the window's pixels, reduced no further: the nearest step
        # above it, which the window then scales down.
        camera.start_preview(min_size=args.window)
        feed = _Feed(camera, args.window)
        feed.start()
        activated = False
        drawn: tuple[Any, ...] = ()
        asked: float | None = None
        rate_tried: Any = None
        try:
            while args.frames is None or feed.count < args.frames:
                if feed.error is not None:
                    raise feed.error
                frame = feed.frame
                if frame is None:
                    time.sleep(TICK_MS / 1000)
                    continue
                if view.settled():
                    view.changed_at = None
                    logger.debug("asking for %s", view.request())
                    feed.ask(view.request())
                outlined = view.changed_at is not None or not feed.caught_up.is_set()
                # Ticks outrun frames: draw only when the frame or outline changes.
                if drawn[:1] != (frame,):
                    shown = frame.geometry.region
                    view.shown = (shown.x, shown.y, shown.width, shown.height)
                    pixels = eight_bit(
                        shown_pixels(frame.pixels, frame.pixel_format),
                        frame.full_scale,
                    )
                    labelled = _fit(cv2, pixels, args.window, limit)
                    view.size = (labelled.shape[1], labelled.shape[0])
                    height, width = frame.pixels.shape[:2]
                    _label(
                        cv2,
                        labelled,
                        f"{camera!r}",
                        f"region x {shown.x:.3f} y {shown.y:.3f} "
                        f"w {shown.width:.3f} h {shown.height:.3f}",
                        f"{width}x{height} {shown_format(frame.pixel_format)}, "
                        f"{_percent(frame.geometry.scale)}"
                        f"{feed.rate:.1f} frames/s, last change {feed.took:.2f} s",
                        *_timing_line(feed.timing, asked),
                    )
                    drawn = (frame, labelled, None)
                if outlined or drawn[2] != view.region:
                    image = drawn[1]
                    if outlined:
                        image = image.copy()
                        _outline(cv2, image, view)
                    cv2.imshow(TITLE, image)
                    drawn = (frame, drawn[1], view.region if not outlined else None)
                if not activated:
                    activated = True
                    _macos.activate()
                key = cv2.waitKey(TICK_MS) & 0xFF
                if key in (ord("q"), 27):
                    break
                if key in (ord("+"), ord("=")):
                    view.zoom(1)
                elif key in (ord("-"), ord("_")):
                    view.zoom(-1)
                elif key == ord("r"):
                    view.set(0.0, 0.0, 1.0)
                elif key in (ord("a"), ord("d")):
                    view.move(-0.25 if key == ord("a") else 0.25, 0.0)
                elif key in (ord("w"), ord("s")):
                    view.move(0.0, -0.25 if key == ord("w") else 0.25)
                elif key == ord("c"):
                    feed.pause()
                    _capture(cv2, camera, args.window, limit)
                    camera.start_preview(view.request(), min_size=args.window)
                    feed.resume()
                elif key in (ord("f"), ord("F")):
                    feed.pause()
                    try:
                        _next_format(camera, 1 if key == ord("f") else -1)
                    finally:
                        feed.resume()
                elif key in (ord("e"), ord("E")):
                    feed.pause()
                    try:
                        stepped = _step_exposure(
                            camera, 2.0 if key == ord("e") else 0.5
                        )
                        asked = asked if stepped is None else stepped
                    finally:
                        feed.resume()
                elif key == ord("t"):
                    feed.pause()
                    try:
                        rate_tried = _next_rate(camera, rate_tried)
                    finally:
                        feed.resume()
                elif key in (ord("["), ord("]")) and focus is not None:
                    step = FOCUS_KEY_STEPS if key == ord("]") else -FOCUS_KEY_STEPS
                    try:
                        focus.step(step)
                    except FocusLimitReached as exc:
                        print(f"focus at its {exc} limit")
        finally:
            feed.stop()
        camera.stop_preview()
    if focus is not None:
        focus.close()
    cv2.destroyAllWindows()
    return 0


def _next_format(camera: "Camera", step: int) -> None:
    """Switch to the pixel format ``step`` places on in the camera's choices,
    saying what happened. A refused change leaves the preview as it was."""
    from educelab.devices.cameras import PIXEL_FORMAT

    setting = camera.settings().get(PIXEL_FORMAT)
    choices = list(setting.choices or ()) if setting is not None else []
    if setting is None or setting.read_only or len(choices) < 2:
        print(f"{camera!r} offers no other pixel format")
        return
    at = choices.index(setting.value) if setting.value in choices else -step
    chosen = choices[(at + step) % len(choices)]
    try:
        camera.set_setting(PIXEL_FORMAT, chosen)
    except DeviceError as exc:
        print(f"pixel format {chosen} refused: {exc}")
        return
    print(f"pixel format {chosen}")


def _seconds(value: Any) -> str:
    return f"{value:g} s" if isinstance(value, float | int) else str(value)


def _hertz(value: Any) -> str:
    from educelab.devices.cameras import Auto

    if isinstance(value, Auto):
        return "AUTO"
    return f"{value:g} Hz" if isinstance(value, float | int) else str(value)


def _step_exposure(camera: "Camera", factor: float) -> float | None:
    """Multiply the exposure by ``factor``, within its range, saying what the
    camera kept. Returns the exposure asked for, or None if it wasn't set."""
    from educelab.devices.cameras import EXPOSURE_TIME

    setting = camera.settings().get(EXPOSURE_TIME)
    if setting is None or setting.read_only or not isinstance(setting.value, float):
        print(f"{camera!r} offers no exposure_time to change")
        return None
    wanted = setting.value * factor
    if setting.maximum is not None:
        wanted = min(wanted, setting.maximum)
    if setting.minimum is not None:
        wanted = max(wanted, setting.minimum)
    wanted = float(setting.nearest(wanted))
    try:
        camera.set_setting(EXPOSURE_TIME, wanted)
    except (DeviceError, ValueError) as exc:
        print(f"exposure {_seconds(wanted)} refused: {exc}")
        return None
    kept = camera.setting(EXPOSURE_TIME).value
    print(f"exposure {_seconds(wanted)} asked, {_seconds(kept)} kept")
    return wanted


def _next_rate(camera: "Camera", tried: Any) -> Any:
    """Hold the rate after ``tried`` (or after the current one) in the cycle
    of `AUTO` and `FIXED_RATES`, saying what happened. Returns the one tried,
    so a refusal doesn't keep the cycle on it."""
    from educelab.devices.cameras import AUTO, FRAME_RATE, Auto

    setting = camera.settings().get(FRAME_RATE)
    if setting is None or setting.read_only:
        print(f"{camera!r} offers no frame_rate")
        return None
    low = setting.minimum or 0.0
    high = setting.maximum or float("inf")
    cycle: list[float | Auto] = [AUTO, *(r for r in FIXED_RATES if low <= r <= high)]
    after = setting.value if tried is None else tried
    step = cycle.index(after) + 1 if after in cycle else 1
    chosen = cycle[step % len(cycle)]
    try:
        camera.set_setting(FRAME_RATE, chosen)
    except (DeviceError, ValueError) as exc:
        print(f"frame_rate {_hertz(chosen)} refused: {exc}")
        return chosen
    print(f"frame_rate {_hertz(chosen)}")
    return chosen


def _read_timing(camera: "Camera") -> dict[str, Any]:
    """The exposure, frame_rate and resulting rate, of those the camera has."""
    from educelab.devices.cameras import EXPOSURE_TIME, FRAME_RATE

    found = {}
    for name in (EXPOSURE_TIME, FRAME_RATE, "resulting_frame_rate"):
        try:
            found[name] = camera.setting(name).value
        except (KeyError, DeviceError):
            pass
    return found


def _timing_line(timing: dict[str, Any], asked: float | None) -> list[str]:
    """The overlay's line for ``timing``: the exposure asked for (the one
    kept, until the viewer asks) and kept, frame_rate, and the resulting rate."""
    from educelab.devices.cameras import EXPOSURE_TIME, FRAME_RATE

    kept = timing.get(EXPOSURE_TIME)
    if kept is None:
        return []
    shown = asked if asked is not None else kept
    parts = [f"exposure {_seconds(shown)} asked, {_seconds(kept)} kept"]
    if FRAME_RATE in timing:
        parts.append(f"frame_rate {_hertz(timing[FRAME_RATE])}")
    resulting = timing.get("resulting_frame_rate")
    if isinstance(resulting, float | int):
        parts.append(f"resulting {resulting:.2f} frames/s")
    return ["; ".join(parts)]


class _Feed:
    """Takes preview frames on its own thread.

    The window only handles the mouse and keys between frames, so waiting on
    a camera in the same thread makes dragging lag by seconds.
    """

    def __init__(self, camera: "Camera", min_size: int) -> None:
        self._camera = camera
        self._min_size = min_size
        self._lock = threading.Lock()
        self._asked: list[tuple[float, float, float, float] | None] = []
        self._running = threading.Event()
        self._running.set()
        self._parked = threading.Event()
        self._stopping = False
        self._thread = threading.Thread(target=self._run, name="preview", daemon=True)
        # Set once a frame of the last region asked for has arrived.
        self.caught_up = threading.Event()
        self.caught_up.set()
        self.frame: PreviewFrame | None = None
        self.count = 0
        self.rate = 0.0
        self.took = 0.0
        # The exposure and rate settings, read on this thread every so often.
        self.timing: dict[str, Any] = {}
        self._timing_read_at = 0.0
        self.error: Exception | None = None

    def start(self) -> None:
        self._thread.start()

    def ask(self, region: tuple[float, float, float, float] | None) -> None:
        """Preview ``region`` from the next frame on; only the latest counts."""
        with self._lock:
            self._asked = [region]
            self.caught_up.clear()

    def pause(self) -> None:
        """Return once the thread has let go of the camera."""
        self._running.clear()
        self._parked.wait()

    def resume(self) -> None:
        self._timing_read_at = 0.0
        self._parked.clear()
        self._running.set()

    def stop(self) -> None:
        self._stopping = True
        self._running.set()
        self._thread.join()

    def _run(self) -> None:
        times: list[float] = []
        try:
            while not self._stopping:
                if not self._running.is_set():
                    self._parked.set()
                    self._running.wait()
                    continue
                with self._lock:
                    asked, self._asked = self._asked, []
                if asked:
                    started = time.perf_counter()
                    geometry = self._camera.start_preview(
                        asked[0], min_size=self._min_size
                    )
                    self.took = time.perf_counter() - started
                    print(f"{geometry} in {self.took:.2f} s")
                frame = self._camera.preview_frame()
                now = time.perf_counter()
                if now - self._timing_read_at >= TIMING_READ_S:
                    self.timing = _read_timing(self._camera)
                    self._timing_read_at = now
                times = [*times[-29:], time.perf_counter()]
                with self._lock:
                    self.frame = frame
                    self.count += 1
                    if len(times) > 1:
                        self.rate = (len(times) - 1) / (times[-1] - times[0])
                    if not self._asked:
                        self.caught_up.set()
        except Exception as exc:  # noqa: BLE001
            # Handed to the window's thread, which raises it.
            self.error = exc
        finally:
            self.caught_up.set()
            self._parked.set()


def _percent(scale: float | None) -> str:
    """A preview's scale for the overlay, e.g. ``"12% of capture, "``."""
    if scale is None:
        return ""
    digits = 1 if scale < 0.1 else 0
    return f"{scale:.{digits}%} of capture, "


def _simulated_focus() -> "SimulatedFocusDrive":
    from educelab.devices.cameras.simulated import SimulatedFocusDrive

    drive = SimulatedFocusDrive()
    drive.open()
    return drive


def _open(
    args: argparse.Namespace, focus: "SimulatedFocusDrive | None" = None
) -> "Camera":
    backend = args.backend
    if backend == "gphoto2":
        from educelab.devices.cameras.gphoto2 import GPhoto2Camera

        return GPhoto2Camera(args.port)
    if backend == "simulated":
        from educelab.devices.cameras.simulated import SimulatedCamera

        return SimulatedCamera(2448, 2048, pattern="chart", focus=focus)
    if backend == "spinnaker":
        from educelab.devices.cameras.spinnaker import SpinnakerCamera

        return SpinnakerCamera(_serial(args, SpinnakerCamera.discover()))
    from educelab.devices.app.genicam import _driver

    discover, make = _driver(backend, args.producer)
    return make(_serial(args, discover()))


def _serial(args: argparse.Namespace, found: "list[DeviceInfo]") -> str:
    if args.serial:
        return str(args.serial)
    first = next((i.serial_number for i in found if i.serial_number), None)
    if first is None:
        sys.exit(f"el-devices: {args.backend} found no cameras")
    return first


def _mouse_handler(cv2: Any, view: View) -> Any:
    def handle(event: int, x: int, y: int, flags: int, _: object) -> None:
        if event != cv2.EVENT_MOUSEMOVE or flags:
            logger.debug("mouse event %d at (%d, %d), flags %#x", event, x, y, flags)
        if event == cv2.EVENT_MOUSEHWHEEL:
            return
        if event == cv2.EVENT_MOUSEWHEEL:
            if sys.platform == "darwin":
                # OpenCV's Cocoa window passes the scroll amount as y, in
                # place of the pointer's position.
                if y:
                    view.zoom(y / POINTS_PER_NOTCH, view.pointer)
            else:
                # Elsewhere it is the signed high half of the flags.
                delta = (flags >> 16) & 0xFFFF
                delta -= 0x10000 if delta >= 0x8000 else 0
                view.zoom(delta / WHEEL_PER_NOTCH, (x, y))
            return
        held = bool(flags & cv2.EVENT_FLAG_LBUTTON)
        if event == cv2.EVENT_LBUTTONUP:
            view.drag_to((x, y))
            held = False
        elif event == cv2.EVENT_LBUTTONDOWN:
            held = True
        elif event != cv2.EVENT_MOUSEMOVE:
            return
        # A move says whether the button is down, so a press or release that
        # never arrives doesn't leave the drag stuck. A drag starts where it
        # is first seen, wherever the pointer was before.
        if held and not view.dragging:
            view.pointer = (x, y)
        if held != view.dragging:
            logger.debug("drag %s at %s, region %s", held, (x, y), view.region)
        view.dragging = held
        view.drag_to((x, y))

    return handle


def _window_limit() -> tuple[int, int] | None:
    """The largest image a window can show whole, where that's known.

    OpenCV's macOS window halves an image that doesn't fit the screen, and
    draws it badly, so the viewer stays within the screen itself.
    """
    screen = _macos.visible_screen_size()
    if screen is None:
        return None
    return screen[0], screen[1] - TITLE_BAR


def _fit(
    cv2: Any,
    pixels: "npt.NDArray[np.uint8]",
    window: int,
    limit: tuple[int, int] | None = None,
) -> Any:
    """A BGR image for the window, ``window`` pixels on its longest side, or
    smaller to stay within ``limit``."""
    code = cv2.COLOR_GRAY2BGR if pixels.ndim == 2 else cv2.COLOR_RGB2BGR
    # Resized first: the colour conversion then runs on fewer pixels.
    return cv2.cvtColor(_resize(cv2, pixels, window, limit), code)


def _resize(cv2: Any, image: Any, window: int, limit: tuple[int, int] | None) -> Any:
    height, width = image.shape[:2]
    scale = window / max(width, height)
    if limit is not None:
        scale = min(scale, limit[0] / width, limit[1] / height)
    size = (max(round(width * scale), 1), max(round(height * scale), 1))
    # Enlarged pixels stay sharp, to judge focus by.
    smoothing = cv2.INTER_AREA if scale < 1 else cv2.INTER_NEAREST
    return cv2.resize(image, size, interpolation=smoothing)


def _label(cv2: Any, image: Any, *lines: str) -> None:
    font, size = cv2.FONT_HERSHEY_SIMPLEX, 0.55
    for row, text in enumerate(lines):
        x, y = 8, 22 + 22 * row
        # A dark edge from shifted copies: a thicker stroke would also be
        # wider in OpenCV 5, and no longer line up.
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (1, 1)):
            cv2.putText(image, text, (x + dx, y + dy), font, size, (0, 0, 0), 1)
        cv2.putText(image, text, (x, y), font, size, (255, 255, 255), 1)


def _outline(cv2: Any, image: Any, view: View) -> None:
    """Draw the region asked for on an image that still shows another."""
    height, width = image.shape[:2]
    shown_x, shown_y, shown_w, shown_h = view.shown
    x, y, side = view.region
    corners = [
        (
            round((corner_x - shown_x) / shown_w * width),
            round((corner_y - shown_y) / shown_h * height),
        )
        for corner_x, corner_y in ((x, y), (x + side, y + side))
    ]
    cv2.rectangle(image, corners[0], corners[1], (0, 220, 255), 1)


def _capture(
    cv2: Any, camera: "Camera", window: int, limit: tuple[int, int] | None = None
) -> None:
    """Stop the preview, capture, and show or name what came."""
    import numpy as np

    from educelab.devices.cameras import FileCamera, FrameCamera

    camera.stop_preview()
    started = time.perf_counter()
    if isinstance(camera, FrameCamera):
        frame = camera.capture_frame()
        full = int(
            frame.metadata.get("full_scale", 2 ** (8 * frame.pixels.itemsize) - 1)
        )
        pixels = shown_pixels(frame.pixels, frame.pixel_format)
        image = _fit(cv2, eight_bit(pixels, full), window, limit)
        height, width = frame.pixels.shape[:2]
        what = f"captured {width}x{height} {shown_format(frame.pixel_format)}"
    else:
        assert isinstance(camera, FileCamera)
        files = camera.capture_files()
        what = "captured " + ", ".join(
            f"{file.name} ({len(file.data) / 1e6:.1f} MB)" for file in files
        )
        # A JPEG can be shown; a raw file is only named (ADR 0002).
        decoded = None
        for file in files:
            if file.suffix.lower() in (".jpg", ".jpeg"):
                data = np.frombuffer(file.data, np.uint8)
                decoded = cv2.imdecode(data, cv2.IMREAD_COLOR)
                break
        if decoded is None:
            image = np.zeros((window * 2 // 3, window, 3), np.uint8)
        else:
            image = _resize(cv2, decoded, window, limit)
    elapsed = time.perf_counter() - started
    print(f"{what} in {elapsed:.2f} s")
    _label(cv2, image, what, f"{elapsed:.2f} s; any key resumes the preview")
    cv2.imshow(TITLE, image)
    cv2.waitKey(0)
