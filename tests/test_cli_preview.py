import dataclasses
import sys
import time
from collections import deque

import numpy as np
import pytest

from educelab.devices.app import preview
from educelab.devices.app.cli import build_parser, main
from educelab.devices.app.preview import View, eight_bit, shown_pixels
from educelab.devices.cameras import (
    AUTO,
    EXPOSURE_TIME,
    FRAME_RATE,
    PIXEL_FORMAT,
    CameraFile,
)
from educelab.devices.cameras.simulated import SimulatedCamera, SimulatedFileCamera
from educelab.devices.errors import CommandRejected, DeviceError


class FakeOpenCV:
    """The parts of ``cv2`` the viewer uses, with scripted input.

    ``script`` holds what each ``waitKey()`` does, in order: a key to press,
    a function that sends mouse events through ``mouse``, or None for no
    input. After the script, ``waitKey()`` presses ``q``.
    """

    WINDOW_AUTOSIZE = COLOR_GRAY2BGR = INTER_AREA = FONT_HERSHEY_SIMPLEX = 0
    COLOR_RGB2BGR = INTER_NEAREST = 1
    EVENT_MOUSEMOVE, EVENT_LBUTTONDOWN, EVENT_LBUTTONUP = 0, 1, 4
    EVENT_MOUSEWHEEL, EVENT_MOUSEHWHEEL = 10, 11
    EVENT_FLAG_LBUTTON = 1
    IMREAD_COLOR = 1

    def __init__(self, *script):
        self.script = deque(script)
        self.shown = []
        self.decoded = []
        self.texts = []
        self.mouse = None

    def namedWindow(self, title, flags):
        pass

    def setMouseCallback(self, title, callback):
        self.mouse = callback

    def cvtColor(self, pixels, code):
        if code == self.COLOR_GRAY2BGR:
            return np.repeat(pixels[..., None], 3, axis=2)
        return pixels[..., ::-1]

    def resize(self, image, size, interpolation):
        rows = np.arange(size[1]) * image.shape[0] // size[1]
        columns = np.arange(size[0]) * image.shape[1] // size[0]
        return image[rows][:, columns].copy()

    def imdecode(self, data, flags):
        # Stands in for a decoder: only something that starts like a JPEG.
        self.decoded.append(bytes(data[:2]))
        if bytes(data[:2]) != b"\xff\xd8":
            return None
        return np.zeros((300, 450, 3), np.uint8)

    def putText(self, image, text, *args):
        self.texts.append(text)

    def rectangle(self, *args):
        pass

    def imshow(self, title, image):
        self.shown.append(image)

    def waitKey(self, delay):
        # As the real one does, so frames arrive between ticks.
        time.sleep(delay / 1000)
        step = self.script.popleft() if self.script else "q"
        if step is None:
            return -1
        if callable(step):
            step(self)
            return -1
        return ord(step)

    def destroyAllWindows(self):
        pass


@pytest.fixture
def opencv(monkeypatch):
    """Install a `FakeOpenCV` playing ``script``, and open ``camera`` in
    place of the simulated one."""
    monkeypatch.setattr(preview, "has_opencv", lambda: True)
    monkeypatch.setattr(preview, "SETTLE_S", 0.0)
    monkeypatch.setattr(preview, "TICK_MS", 1)
    # No real windows: leave macOS alone.
    for name in ("activate", "accept_first_clicks", "visible_screen_size"):
        monkeypatch.setattr(preview._macos, name, lambda: None)
    # Wait for each new region to show, so the scripts play out in step.
    ask = preview._Feed.ask
    monkeypatch.setattr(
        preview._Feed, "ask", lambda feed, r: (ask(feed, r), feed.caught_up.wait(5))
    )

    def install(*script, camera=None):
        fake = FakeOpenCV(*script)
        monkeypatch.setitem(sys.modules, "cv2", fake)
        if camera is not None:
            monkeypatch.setattr(preview, "_open", lambda args, focus=None: camera)
        return fake

    return install


def spy(camera):
    """Record each preview ``camera`` is asked for."""
    asked = []
    start = camera.start_preview

    def start_preview(region=None, max_size=None, *, min_size=None):
        asked.append((region, min_size))
        return start(region, max_size, min_size=min_size)

    camera.start_preview = start_preview
    return asked


def test_the_subcommand_is_only_offered_with_opencv(monkeypatch, capsys):
    monkeypatch.setattr(preview, "has_opencv", lambda: False)
    with pytest.raises(SystemExit):
        build_parser().parse_args(["preview", "simulated"])
    assert "invalid choice: 'preview'" in capsys.readouterr().err
    monkeypatch.setattr(preview, "has_opencv", lambda: True)
    assert build_parser().parse_args(["preview", "simulated"]).backend == "simulated"


def test_has_opencv_is_false_when_it_cannot_be_found(monkeypatch):
    monkeypatch.setitem(sys.modules, "cv2", None)
    assert not preview.has_opencv()


def test_shows_the_whole_sensor_reduced_to_the_window(opencv):
    camera = SimulatedCamera()
    asked = spy(camera)
    fake = opencv(None, None, None, camera=camera)
    assert main(["preview", "simulated", "--window", "200", "--frames", "3"]) == 0
    assert asked == [(None, 200)]
    assert {image.shape for image in fake.shown} == {(150, 200, 3)}
    assert camera.preview is None


def test_keys_zoom_move_and_reset(opencv, capsys):
    camera = SimulatedCamera()
    asked = spy(camera)
    opencv("+", "-", "+", "d", "s", "r", "q", camera=camera)
    assert main(["preview", "simulated", "--window", "200"]) == 0
    regions = [region for region, _ in asked[1:]]
    assert regions[0] == pytest.approx((0.1, 0.1, 0.8, 0.8))
    assert regions[1] is None
    assert regions[2] == pytest.approx((0.1, 0.1, 0.8, 0.8))
    # Moves stop at the sensor's edge.
    assert regions[3] == pytest.approx((0.2, 0.1, 0.8, 0.8))
    assert regions[4] == pytest.approx((0.2, 0.2, 0.8, 0.8))
    assert regions[5] is None
    assert "PreviewGeometry" in capsys.readouterr().out


def test_a_region_smaller_than_the_window_is_enlarged_to_fill_it(opencv):
    camera = SimulatedCamera()
    asked = spy(camera)
    fake = opencv(*"++++++++", camera=camera)
    assert main(["preview", "simulated", "--window", "400"]) == 0
    # 0.17 of a 640-pixel sensor: about 107 pixels, shown 400 wide.
    assert asked[-1][0][2] == pytest.approx(0.8**8)
    assert max(fake.shown[-1].shape[:2]) == 400


def test_capture_stops_the_preview_and_resumes_it(opencv, capsys):
    camera = SimulatedCamera()
    asked = spy(camera)
    states = []
    capture = camera.capture_frame
    camera.capture_frame = lambda *a, **k: states.append(camera.preview) or capture()
    opencv("c", "x", "q", camera=camera)
    assert main(["preview", "simulated", "--window", "200"]) == 0
    assert states == [None]
    assert len(asked) == 2
    assert "captured 640x480 Mono8" in capsys.readouterr().out


def file_camera(*files):
    """A simulated file camera whose captures produce ``files``."""
    camera = SimulatedFileCamera()
    camera.capture_files = lambda: [CameraFile(name, data) for name, data in files]
    return camera


def test_capture_shows_a_jpeg_from_a_file_camera(opencv, capsys):
    camera = file_camera(("DSC_0001.NEF", b"raw"), ("DSC_0001.JPG", b"\xff\xd8jpeg"))
    fake = opencv("c", "x", "q", camera=camera)
    assert main(["preview", "simulated", "--window", "200"]) == 0
    out = capsys.readouterr().out
    assert "captured DSC_0001.NEF (0.0 MB), DSC_0001.JPG (0.0 MB)" in out
    # The JPEG, fitted to the window; the raw file is only named.
    assert fake.decoded == [b"\xff\xd8"]
    assert (133, 200, 3) in [image.shape for image in fake.shown]


def test_capture_only_names_files_it_cannot_show(opencv, capsys):
    camera = file_camera(("DSC_0001.NEF", b"raw"))
    fake = opencv("c", "x", "q", camera=camera)
    assert main(["preview", "simulated", "--window", "200"]) == 0
    assert "captured DSC_0001.NEF" in capsys.readouterr().out
    assert fake.decoded == []


def test_a_jpeg_that_will_not_decode_is_only_named(opencv, capsys):
    camera = file_camera(("DSC_0001.JPG", b"not a jpeg"))
    fake = opencv("c", "x", "q", camera=camera)
    assert main(["preview", "simulated", "--window", "200"]) == 0
    assert "captured DSC_0001.JPG" in capsys.readouterr().out
    assert (133, 200, 3) in [image.shape for image in fake.shown]


def test_scrolling_zooms_about_the_pointer_on_windows_and_linux(opencv, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    camera = SimulatedCamera()
    asked = spy(camera)

    def scroll(cv2):
        cv2.mouse(cv2.EVENT_MOUSEWHEEL, 150, 30, 120 << 16, None)

    opencv(scroll, "q", camera=camera)
    assert main(["preview", "simulated", "--window", "200"]) == 0
    # The point under the pointer, (0.75, 0.2) of the sensor, stays there.
    assert asked[1][0] == pytest.approx((0.15, 0.04, 0.8, 0.8))


def test_scrolling_on_macos_reads_the_amount_from_y(opencv, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    camera = SimulatedCamera()
    asked = spy(camera)

    def scroll(cv2):
        cv2.mouse(cv2.EVENT_MOUSEMOVE, 150, 30, 0, None)
        cv2.mouse(cv2.EVENT_MOUSEHWHEEL, 9, 0, 0, None)
        cv2.mouse(cv2.EVENT_MOUSEWHEEL, 0, preview.POINTS_PER_NOTCH, 0, None)

    opencv(scroll, "q", camera=camera)
    assert main(["preview", "simulated", "--window", "200"]) == 0
    assert asked[1][0] == pytest.approx((0.15, 0.04, 0.8, 0.8))


def test_dragging_moves_the_region_once_the_button_is_up(opencv):
    camera = SimulatedCamera()
    asked = spy(camera)

    def press(cv2):
        cv2.mouse(cv2.EVENT_LBUTTONDOWN, 100, 75, 1, None)
        cv2.mouse(cv2.EVENT_MOUSEMOVE, 60, 75, 1, None)

    def release(cv2):
        cv2.mouse(cv2.EVENT_LBUTTONUP, 60, 75, 1, None)

    opencv("+", "+", press, "x", release, "q", camera=camera)
    assert main(["preview", "simulated", "--window", "200"]) == 0
    regions = [region for region, _ in asked[1:]]
    # Nothing is asked of the camera while the button is down.
    assert len(regions) == 3
    assert regions[2][0] > regions[1][0] and regions[2][1] == regions[1][1]


def test_a_view_stays_on_the_sensor_and_no_smaller_than_its_limit():
    view = View()
    view.zoom(100)
    assert view.region[2] == pytest.approx(0.512)
    for _ in range(40):
        view.zoom(3)
    assert view.region[2] == preview.SMALLEST
    view.move(1000, 1000)
    x, y, side = view.region
    assert x + side == pytest.approx(1.0) and y + side == pytest.approx(1.0)
    view.zoom(-100)
    view.zoom(-100)
    for _ in range(20):
        view.zoom(-3)
    assert view.region == (0.0, 0.0, 1.0)
    assert view.request() is None


def test_a_view_waits_for_input_to_settle(monkeypatch):
    view = View()
    assert not view.settled()
    view.zoom(1)
    assert not view.settled()
    monkeypatch.setattr(preview, "SETTLE_S", 0.0)
    assert view.settled()
    view.dragging = True
    assert not view.settled()


@pytest.mark.parametrize(
    ("value", "full_scale", "expected"),
    [
        (0x8000, 65535, 128),
        (512, 1023, 128),
        (2048, 4095, 128),
        # The CM3's 12 bits held at the top of Mono16.
        (0x8000, 65504, 128),
        (65504, 65504, 255),
    ],
)
def test_deeper_formats_are_scaled_to_eight_bits(value, full_scale, expected):
    shown = eight_bit(np.full((2, 3), value, np.uint16), full_scale)
    assert shown.dtype == np.uint8 and (shown == expected).all()


def test_eight_bit_pixels_are_shown_as_they_are():
    pixels = np.arange(6, dtype=np.uint8).reshape(2, 3)
    assert eight_bit(pixels, 255) is pixels


def test_a_camera_error_ends_the_viewer_with_its_message(opencv, capsys):
    camera = SimulatedCamera()
    opencv(None, None, camera=camera)

    def fail(**kwargs):
        raise DeviceError("the camera went away")

    camera.preview_frame = fail
    assert main(["preview", "simulated", "--window", "200", "--frames", "5"]) == 1
    assert "the camera went away" in capsys.readouterr().err


def test_frames_keep_coming_while_the_window_waits_and_each_is_drawn_once(opencv):
    camera = SimulatedCamera()
    fake = opencv(*[None] * 5000, camera=camera)
    assert main(["preview", "simulated", "--window", "200", "--frames", "5"]) == 0
    ticks = 5000 - len(fake.script)
    # Every frame drawn, and no frame drawn on more than one tick.
    assert 4 <= len(fake.shown) <= 6 < ticks


def test_a_drag_works_without_its_press_or_release_arriving(opencv):
    camera = SimulatedCamera()
    asked = spy(camera)

    def drag(cv2):
        # Moves with the button down, then one with it up; no press, no release.
        cv2.mouse(cv2.EVENT_MOUSEMOVE, 100, 75, 1, None)
        cv2.mouse(cv2.EVENT_MOUSEMOVE, 60, 75, 1, None)
        cv2.mouse(cv2.EVENT_MOUSEMOVE, 60, 75, 0, None)

    def wander(cv2):
        cv2.mouse(cv2.EVENT_MOUSEMOVE, 10, 10, 0, None)

    opencv("+", "+", drag, wander, "q", camera=camera)
    assert main(["preview", "simulated", "--window", "200"]) == 0
    regions = [region for region, _ in asked[1:]]
    assert len(regions) == 3
    # 40 of 200 pixels: a fifth of the region's 0.64, and only that.
    assert regions[2][0] - regions[1][0] == pytest.approx(0.2 * 0.64)
    assert regions[2][1] == regions[1][1]


def test_the_image_is_kept_within_the_screen(opencv, monkeypatch):
    # A 640x480 image would be 1000x750, taller than this screen has room for.
    monkeypatch.setattr(preview._macos, "visible_screen_size", lambda: (1500, 640))
    fake = opencv(None, None, camera=SimulatedCamera())
    assert main(["preview", "simulated", "--frames", "2"]) == 0
    height, width = fake.shown[-1].shape[:2]
    assert height == 640 - preview.TITLE_BAR
    assert width == round(height * 640 / 480)


def test_macos_helpers_do_nothing_elsewhere(monkeypatch):
    from educelab.devices.app import _macos

    monkeypatch.setattr(sys, "platform", "linux")
    assert _macos.visible_screen_size() is None
    assert _macos.activate() is None
    assert _macos.accept_first_clicks() is None


@pytest.mark.parametrize(
    ("scale", "text"),
    [
        (None, ""),
        (0.124, "12% of capture, "),
        (1.0, "100% of capture, "),
        (2.0, "200% of capture, "),
        (0.05, "5.0% of capture, "),
    ],
)
def test_the_overlay_gives_the_scale_as_a_percentage(scale, text):
    assert preview._percent(scale) == text


def test_the_simulated_camera_shows_a_chart_whose_focus_keys_move(monkeypatch):
    monkeypatch.setattr(preview, "has_opencv", lambda: True)
    monkeypatch.setattr(preview, "TICK_MS", 1)
    for name in ("activate", "accept_first_clicks", "visible_screen_size"):
        monkeypatch.setattr(preview._macos, name, lambda: None)
    monkeypatch.setitem(sys.modules, "cv2", FakeOpenCV("]", "]", "[", "q"))
    opened = []
    real_open = preview._open

    def spied(args, focus=None):
        camera = real_open(args, focus)
        opened.append((camera, focus))
        steps = focus.step
        focus.moves = []
        focus.step = lambda n: (focus.moves.append(n), steps(n))[1]
        return camera

    monkeypatch.setattr(preview, "_open", spied)
    assert main(["preview", "simulated", "--window", "300"]) == 0
    ((camera, focus),) = opened
    assert camera.info.model == "SimulatedCamera"
    assert camera._width == 2448
    assert camera._scene._pattern == "chart"
    step = preview.FOCUS_KEY_STEPS
    assert focus.moves == [step, step, -step]
    assert not focus.is_open


def test_the_overlay_says_a_ycbcr_frame_shows_only_y(opencv):
    camera = SimulatedCamera()
    frame = camera.preview_frame
    camera.preview_frame = lambda *a, **k: dataclasses.replace(
        frame(*a, **k),
        pixels=np.zeros((*frame(*a, **k).pixels.shape, 2), np.uint8),
        pixel_format="YCbCr422_8_CbYCrY",
    )
    fake = opencv(None, None, "q", camera=camera)
    assert main(["preview", "simulated", "--window", "200"]) == 0
    assert any("YCbCr422_8_CbYCrY (Y only)" in text for text in fake.texts)


def test_the_overlay_names_other_formats_plainly(opencv):
    fake = opencv(None, "q", camera=SimulatedCamera())
    assert main(["preview", "simulated", "--window", "200"]) == 0
    assert any(" Mono8, " in text for text in fake.texts)
    assert not any("only" in text for text in fake.texts)


def test_ycbcr_frames_show_their_luma():
    full = np.arange(2 * 4 * 3, dtype=np.uint8).reshape(2, 4, 3)
    np.testing.assert_array_equal(shown_pixels(full, "YCbCr8_CbYCr"), full[..., 1])
    shared = full[..., :2]
    assert shown_pixels(shared, "YCbCr422_8_CbYCrY").shape == (2, 4)
    assert shown_pixels(full, "RGB8") is full


def test_f_steps_through_the_pixel_formats(opencv, capsys):
    with SimulatedCamera(color=True) as probe:
        formats = probe.setting(PIXEL_FORMAT).choices
    camera = SimulatedCamera(color=True)
    seen = []
    write = camera.set_setting
    camera.set_setting = lambda name, value: (seen.append(value), write(name, value))
    opencv("f", None, "f", None, "F", None, "F", None, "F", "q", camera=camera)
    assert main(["preview", "simulated", "--window", "200"]) == 0
    start = formats.index("RGB8")
    steps = [1, 2, 1, 0, -1]
    assert seen == [formats[(start + s) % len(formats)] for s in steps]
    out = capsys.readouterr().out
    assert f"pixel format {formats[start + 1]}" in out


def test_f_says_when_a_camera_has_no_other_format(opencv, capsys):
    camera = file_camera()
    opencv("f", "q", camera=camera)
    assert main(["preview", "simulated", "--window", "200"]) == 0
    assert "no other pixel format" in capsys.readouterr().out


def test_a_refused_format_is_reported_and_the_preview_goes_on(opencv, capsys):
    camera = SimulatedCamera(color=True)

    def refuse(name, value):
        raise CommandRejected(f"{name} {value} refused")

    camera.set_setting = refuse
    opencv("f", None, "q", camera=camera)
    assert main(["preview", "simulated", "--window", "200"]) == 0
    assert "refused" in capsys.readouterr().out


# --- Exposure and frame rate --------------------------------------------------------


def cm3():
    from educelab.devices.cameras import GenICamCamera
    from fakes.genicam import FakeBackend, cm3_50s5m
    from fakes.timing import CM3_50S5M_TIMING

    fake = cm3_50s5m("20298452", timing=CM3_50S5M_TIMING, auto=False)
    return GenICamCamera("20298452", FakeBackend([fake]))


def test_e_and_E_step_the_exposure_up_and_down(opencv, capsys):
    camera = SimulatedCamera()
    opencv("e", None, "e", None, "E", None, "q", camera=camera)
    assert main(["preview", "simulated", "--window", "200"]) == 0
    out = capsys.readouterr().out
    assert "exposure 0.02 s" in out
    assert "exposure 0.04 s" in out
    assert out.rstrip().splitlines()[-1].startswith("exposure 0.02 s")


def test_a_refused_exposure_is_reported_and_the_preview_goes_on(opencv, capsys):
    camera = SimulatedCamera()
    write = camera.set_setting

    def refuse(name, value):
        if name == EXPOSURE_TIME:
            raise CommandRejected("the camera would cut the exposure")
        write(name, value)

    camera.set_setting = refuse
    opencv("e", None, "q", camera=camera)
    assert main(["preview", "simulated", "--window", "200"]) == 0
    assert "cut the exposure" in capsys.readouterr().out


def test_t_cycles_the_frame_rate_through_fixed_rates_and_back_to_auto(opencv, capsys):
    camera = cm3()
    seen = []
    write = camera.set_setting
    camera.set_setting = lambda name, value: (
        seen.append((name, value)),
        write(name, value),
    )
    presses = ["t", None] * (len(preview.FIXED_RATES) + 1)
    opencv(*presses, "q", camera=camera)
    assert main(["preview", "aravis", "--window", "200"]) == 0
    rates = [value for name, value in seen if name == FRAME_RATE]
    assert rates == [*preview.FIXED_RATES, AUTO]
    assert "frame_rate AUTO" in capsys.readouterr().out


def test_t_says_when_a_camera_offers_no_frame_rate(opencv, capsys):
    opencv("t", "q", camera=SimulatedCamera())
    assert main(["preview", "simulated", "--window", "200"]) == 0
    assert "offers no frame_rate" in capsys.readouterr().out


def test_the_overlay_shows_the_exposure_asked_and_kept_and_the_rate(opencv):
    fake = opencv("e", *([None] * 40), "q", camera=cm3())
    assert main(["preview", "aravis", "--window", "200"]) == 0
    timing = [t for t in fake.texts if t.startswith("exposure ")]
    assert timing, fake.texts
    assert "asked" in timing[-1] and "kept" in timing[-1]
    assert "frame_rate AUTO" in timing[-1]
    assert "resulting" in timing[-1]


def test_a_refused_rate_doesnt_keep_t_on_it(opencv, capsys):
    camera = cm3()
    camera.open()
    camera.set_setting(EXPOSURE_TIME, 0.6)
    opencv("t", None, "t", None, "t", None, "t", None, "q", camera=camera)
    assert main(["preview", "aravis", "--window", "200"]) == 0
    out = capsys.readouterr().out
    assert "frame_rate 10 Hz refused" in out
    assert "frame_rate 2 Hz refused" in out
    assert out.rstrip().splitlines()[-1] == "frame_rate 1 Hz"


def test_t_goes_to_auto_when_no_fixed_rate_fits(capsys):
    from educelab.devices.settings import Setting

    class Slow:
        written = None

        def settings(self):
            rate = Setting(FRAME_RATE, 0.4, minimum=0.1, maximum=0.5, accepts_auto=True)
            return {FRAME_RATE: rate}

        def set_setting(self, name, value):
            self.written = value

    camera = Slow()
    assert preview._next_rate(camera, None) is AUTO
    assert camera.written is AUTO
