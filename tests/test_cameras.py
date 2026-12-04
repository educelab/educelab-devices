import math
from collections.abc import Mapping
from datetime import UTC, datetime

import numpy as np
import pytest

from educelab.devices import DeviceInfo
from educelab.devices.cameras import (
    EXPOSURE_TIME,
    Auto,
    CameraFile,
    FileCamera,
    Frame,
    FrameCamera,
    PreviewFrame,
    PreviewGeometry,
    PreviewRegion,
    Setting,
    SettingValue,
)
from educelab.devices.errors import DeviceError, NotConnected, PreviewError


class StubCamera(FrameCamera):
    def __init__(self) -> None:
        super().__init__()
        self.values: dict[str, SettingValue | Auto] = {EXPOSURE_TIME: 0.01, "mode": "a"}
        self.writes: list[tuple[str, SettingValue | Auto]] = []
        self.preview_calls: list[tuple] = []
        self.fail_start = False
        self.fail_stop = False

    @property
    def info(self) -> DeviceInfo:
        return DeviceInfo(backend="test", model="StubCamera")

    def _open(self) -> None:
        pass

    def _close(self) -> None:
        pass

    def _settings(self) -> Mapping[str, Setting]:
        return {
            EXPOSURE_TIME: Setting(
                EXPOSURE_TIME, self.values[EXPOSURE_TIME], 1e-5, 1.0, unit="s"
            ),
            "mode": Setting("mode", self.values["mode"], choices=("a", "b")),
            "serial": Setting("serial", "123", read_only=True),
        }

    def _set_setting(self, name: str, value: SettingValue | Auto) -> None:
        self.writes.append((name, value))
        self.values[name] = value

    def _start_preview(
        self, region: PreviewRegion, max_size: int | None, min_size: int | None
    ) -> PreviewGeometry:
        self.preview_calls.append(("start", region, max_size, min_size))
        if self.fail_start:
            raise DeviceError("start failed")
        return PreviewGeometry(region, 4, 4)

    def _stop_preview(self) -> None:
        self.preview_calls.append(("stop",))
        if self.fail_stop:
            raise DeviceError("stop failed")

    def _preview_frame(self, not_before: datetime | None) -> PreviewFrame:
        self.preview_calls.append(("frame", not_before))
        assert self.preview is not None
        return PreviewFrame(
            np.zeros((4, 4), np.uint8), "Mono8", datetime.now(UTC), self.preview
        )

    def _capture_frame(self, not_before: datetime | None, timeout: float) -> Frame:
        self.capture_args = (not_before, timeout)
        return Frame(np.zeros((4, 4), np.uint16), "Mono16", datetime.now(UTC))


class StubFileCamera(FileCamera, StubCamera):
    def _capture_files(self) -> list[CameraFile]:
        return [CameraFile("DSC_0001.NEF", b"raw"), CameraFile("DSC_0001.JPG", b"jpg")]


@pytest.fixture
def camera():
    with StubCamera() as cam:
        yield cam


def test_set_setting_writes_valid_value(camera):
    camera.set_setting(EXPOSURE_TIME, 0.5)
    assert camera.setting(EXPOSURE_TIME).value == 0.5


def test_int_is_accepted_for_float_setting(camera):
    camera.set_setting(EXPOSURE_TIME, 1)
    assert camera.writes == [(EXPOSURE_TIME, 1)]
    assert isinstance(camera.writes[0][1], float)
    camera.set_setting(EXPOSURE_TIME, 0.5)


def test_numpy_scalars_are_written_as_python_numbers(camera):
    camera.set_setting(EXPOSURE_TIME, np.float32(0.5))
    assert type(camera.writes[-1][1]) is float
    assert type(Setting("iso", 100, 0, 6400).validate(np.int64(200))) is int


@pytest.mark.parametrize("value", [2.0, 0.0, float("nan")])
def test_out_of_range_setting_raises_without_writing(camera, value):
    with pytest.raises(ValueError):
        camera.set_setting(EXPOSURE_TIME, value)
    assert camera.writes == []


@pytest.mark.parametrize("value", ["fast", True])
def test_wrong_type_setting_raises(camera, value):
    with pytest.raises(TypeError):
        camera.set_setting(EXPOSURE_TIME, value)


def test_choice_setting_rejects_other_values(camera):
    camera.set_setting("mode", "b")
    with pytest.raises(ValueError, match="not a choice"):
        camera.set_setting("mode", "c")


def test_read_only_setting_raises(camera):
    with pytest.raises(ValueError, match="read-only"):
        camera.set_setting("serial", "456")


def test_unknown_setting_raises_key_error(camera):
    with pytest.raises(KeyError, match="iso"):
        camera.set_setting("iso", 100)
    with pytest.raises(KeyError):
        camera.setting("iso")


def test_settings_returns_every_setting(camera):
    assert set(camera.settings()) == {EXPOSURE_TIME, "mode", "serial"}


def test_camera_methods_need_open_device():
    cam = StubCamera()
    for call in (cam.settings, cam.preview_frame, cam.capture_frame):
        with pytest.raises(NotConnected):
            call()
    with pytest.raises(NotConnected):
        cam.set_setting(EXPOSURE_TIME, 0.1)


def test_capture_frame_returns_frame(camera):
    assert camera.capture_frame().pixels.shape == (4, 4)
    assert camera.capture_args == (None, camera.capture_timeout)


def test_capture_frame_passes_timeout_through(camera):
    camera.capture_frame(timeout=2.0)
    assert camera.capture_args == (None, 2.0)


def test_capture_frame_accepts_infinite_timeout(camera):
    camera.capture_frame(timeout=math.inf)
    assert camera.capture_args == (None, math.inf)


def test_capture_frame_rejects_nan_timeout(camera):
    with pytest.raises(ValueError, match="timeout"):
        camera.capture_frame(timeout=math.nan)


def test_capture_frame_passes_aware_datetime_through(camera):
    when = datetime(2026, 10, 15, tzinfo=UTC)
    camera.capture_frame(not_before=when)
    assert camera.capture_args == (when, camera.capture_timeout)


def test_capture_frame_rejects_float_not_before(camera):
    with pytest.raises(TypeError, match="datetime"):
        camera.capture_frame(not_before=1_700_000_000.0)


def test_capture_frame_rejects_naive_not_before(camera):
    with pytest.raises(ValueError, match="timezone-aware"):
        camera.capture_frame(not_before=datetime(2026, 10, 15))


def test_capture_files_returns_every_file():
    with StubFileCamera() as cam:
        assert [f.name for f in cam.capture_files()] == ["DSC_0001.NEF", "DSC_0001.JPG"]


def test_camera_file_save_keeps_camera_suffix(tmp_path):
    path = CameraFile("DSC_0001.NEF", b"raw").save(tmp_path, "scan_001")
    assert path == tmp_path / "scan_001.NEF"
    assert path.read_bytes() == b"raw"


def test_camera_file_save_refuses_to_overwrite(tmp_path):
    (tmp_path / "scan_001.NEF").write_bytes(b"original")
    with pytest.raises(FileExistsError, match="overwrite=True"):
        CameraFile("DSC_0001.NEF", b"new").save(tmp_path, "scan_001")
    assert (tmp_path / "scan_001.NEF").read_bytes() == b"original"


def test_camera_file_save_overwrites_when_asked(tmp_path):
    (tmp_path / "scan_001.NEF").write_bytes(b"original")
    CameraFile("DSC_0001.NEF", b"new").save(tmp_path, "scan_001", overwrite=True)
    assert (tmp_path / "scan_001.NEF").read_bytes() == b"new"


@pytest.mark.parametrize("stem", ["", "sub/scan", "../scan"])
def test_camera_file_save_rejects_path_stems(tmp_path, stem):
    with pytest.raises(ValueError):
        CameraFile("DSC_0001.NEF", b"raw").save(tmp_path, stem)


SHUTTER = Setting(EXPOSURE_TIME, 1 / 125, choices=(1 / 250, 1 / 125, 1 / 60, 1 / 30))
STEPPED = Setting(EXPOSURE_TIME, 0.001, 0.0002, 0.01, step=0.0002)
CONTINUOUS = Setting(EXPOSURE_TIME, 0.001, 0.0001, 0.01)


@pytest.mark.parametrize(
    ("value", "direction", "expected"),
    [
        (1 / 100, "nearest", 1 / 125),
        (1 / 70, "nearest", 1 / 60),
        (1 / 70, "down", 1 / 125),
        (1 / 100, "up", 1 / 60),
        (1 / 60, "down", 1 / 60),
        (1.0, "nearest", 1 / 30),
        (1e-6, "up", 1 / 250),
        (1e-6, "down", 1 / 250),
    ],
)
def test_nearest_choice(value, direction, expected):
    assert SHUTTER.nearest(value, direction) == expected


def test_nearest_breaks_ties_toward_the_lower_value():
    setting = Setting("iso", 100, choices=(100, 200))
    assert setting.nearest(150) == 100


@pytest.mark.parametrize(
    ("value", "direction", "expected"),
    [
        (0.00125, "nearest", 0.0012),
        (0.00131, "nearest", 0.0014),
        (0.0013, "nearest", 0.0012),
        (0.0013, "down", 0.0012),
        (0.00121, "up", 0.0014),
        (0.0012, "up", 0.0012),
        (0.5, "nearest", 0.01),
        (0.0, "nearest", 0.0002),
    ],
)
def test_nearest_step(value, direction, expected):
    assert STEPPED.nearest(value, direction) == pytest.approx(expected)


def test_nearest_continuous_clamps_to_range():
    assert CONTINUOUS.nearest(0.005) == 0.005
    assert CONTINUOUS.nearest(1.0) == 0.01
    assert CONTINUOUS.nearest(0.0, "down") == 0.0001


def test_nearest_result_is_accepted_by_validate():
    for value in (0.00031, 0.0099999, 0.5):
        STEPPED.validate(STEPPED.nearest(value))


def test_nearest_needs_a_numeric_setting():
    with pytest.raises(TypeError):
        Setting("mode", "a", choices=("a", "b")).nearest(1.0)


def test_nearest_rejects_unknown_direction():
    with pytest.raises(ValueError):
        CONTINUOUS.nearest(0.005, "sideways")  # type: ignore[arg-type]


def test_nearest_clamps_to_the_last_step_below_an_off_grid_maximum():
    setting = Setting("s", 0.0, minimum=0, maximum=10, step=3)
    assert setting.nearest(11) == 9
    assert setting.nearest(9.5, "up") == 9


@pytest.mark.parametrize(
    ("setting", "low", "low_step", "high", "high_step"),
    [
        (SHUTTER, 1 / 250, 1 / 125 - 1 / 250, 1 / 30, 1 / 30 - 1 / 60),
        (STEPPED, 0.0002, 0.0002, 0.01, 0.0002),
        (CONTINUOUS, 0.0001, 0.0, 0.01, 0.0),
    ],
)
def test_strict_nearest_refuses_more_than_half_a_step_past_either_end(
    setting, low, low_step, high, high_step
):
    assert setting.nearest(low - low_step / 2, strict=True) == pytest.approx(low)
    assert setting.nearest(high + high_step / 2, strict=True) == pytest.approx(high)
    with pytest.raises(ValueError, match="outside"):
        setting.nearest(low - low_step * 0.6 - 1e-9, strict=True)
    with pytest.raises(ValueError, match="outside"):
        setting.nearest(high + high_step * 0.6 + 1e-9, strict=True)


def test_strict_nearest_says_what_the_setting_takes():
    gain = Setting("gain", 0.0, choices=(0.0, 6.0206, 12.0412, 18.0618), unit="dB")
    with pytest.raises(ValueError, match="gain 30 dB is outside 0 to 18.06 dB"):
        gain.nearest(30, strict=True)


def test_strict_nearest_checks_only_the_ends_a_setting_has():
    open_top = Setting("s", 0.0, minimum=0.0, step=1.0)
    assert open_top.nearest(1e6, strict=True) == 1e6
    with pytest.raises(ValueError, match="s -1 is below 0"):
        open_top.nearest(-1, strict=True)


@pytest.mark.parametrize(
    "setting",
    [
        Setting("gain", 0.0, choices=(0.0, 6.0206, 12.0412), unit="dB"),
        Setting("gain", 0.0, minimum=0.0, maximum=18.0, unit="dB"),
    ],
)
def test_strict_nearest_refuses_nan(setting):
    with pytest.raises(ValueError, match="NaN"):
        setting.nearest(math.nan, strict=True)


def test_setting_without_a_value_still_offers_its_choices():
    bulb = Setting(EXPOSURE_TIME, None, choices=(1 / 250, 1 / 60, 1.0), unit="s")
    assert bulb.nearest(0.02) == 1 / 60
    assert bulb.validate(1 / 60) == 1 / 60


def test_setting_without_a_value_or_choices_takes_numbers_as_floats():
    unknown = Setting(EXPOSURE_TIME, None, 0.0, 10.0, unit="s")
    assert unknown.validate(2) == 2.0
    assert isinstance(unknown.validate(2), float)
    with pytest.raises(TypeError):
        unknown.validate("Bulb")


def test_setting_without_a_value_names_the_type_it_takes():
    unknown = Setting(EXPOSURE_TIME, None, 0.0, 10.0, unit="s")
    with pytest.raises(TypeError, match="takes float, not str"):
        unknown.validate("Bulb")


def test_nearest_needs_numeric_choices_when_there_is_no_value():
    with pytest.raises(TypeError):
        Setting("mode", None, choices=("a", "b")).nearest(1.0)


def test_start_preview_passes_the_validated_request(camera):
    camera.start_preview((0.5, 0.5, 0.5, 0.5), max_size=None)
    camera.start_preview(max_size=300, min_size=200)
    assert camera.preview_calls == [
        ("start", PreviewRegion(0.5, 0.5, 0.5, 0.5), None, None),
        ("start", PreviewRegion(), 300, 200),
    ]


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        ({"min_size": 0}, ValueError),
        ({"min_size": 1.5}, TypeError),
        ({"min_size": True}, TypeError),
        ({"min_size": 400, "max_size": 300}, ValueError),
    ],
)
def test_an_invalid_min_size_leaves_preview_as_it_was(camera, kwargs, error):
    geometry = camera.start_preview()
    with pytest.raises(error, match="min_size"):
        camera.start_preview(**kwargs)
    assert camera.preview == geometry
    assert len(camera.preview_calls) == 1


def test_a_preview_frame_without_a_depth_takes_it_from_its_pixels():
    geometry = PreviewGeometry(PreviewRegion(), 2, 2)
    stamp = datetime.now(UTC)
    deep = PreviewFrame(np.zeros((2, 2), np.uint16), "Mono16", stamp, geometry)
    assert (deep.bit_depth, deep.full_scale) == (16, 65535)
    shallow = PreviewFrame(np.zeros((2, 2), np.uint8), "Mono8", stamp, geometry)
    assert (shallow.bit_depth, shallow.full_scale) == (8, 255)
    given = PreviewFrame(
        np.zeros((2, 2), np.uint16), "Mono16", stamp, geometry, 16, 65504
    )
    assert given.full_scale == 65504


def test_preview_frame_passes_not_before_through(camera):
    camera.start_preview()
    ready = datetime.now(UTC)
    camera.preview_frame(not_before=ready)
    assert camera.preview_calls[-1] == ("frame", ready)


def test_failed_start_ends_preview(camera):
    camera.start_preview()
    camera.fail_start = True
    with pytest.raises(DeviceError, match="start failed"):
        camera.start_preview(max_size=10)
    assert camera.preview is None
    assert camera.preview_calls[-1] == ("stop",)


def test_failed_stop_still_ends_preview_and_raises(camera):
    camera.start_preview()
    camera.fail_stop = True
    with pytest.raises(DeviceError, match="stop failed"):
        camera.stop_preview()
    assert camera.preview is None


def test_close_stops_preview_before_closing(caplog):
    camera = StubCamera()
    camera.open()
    camera.start_preview()
    camera.fail_stop = True
    camera.close()
    assert not camera.is_open
    assert camera.preview is None
    assert camera.preview_calls[-1] == ("stop",)
    assert "stopping preview failed" in caplog.text


def test_close_without_preview_does_not_stop_it():
    camera = StubCamera()
    with camera:
        pass
    assert camera.preview_calls == []


def test_preview_needs_open_camera():
    camera = StubCamera()
    assert camera.preview is None
    with pytest.raises(NotConnected):
        camera.start_preview()
    with pytest.raises(NotConnected):
        camera.preview_frame()


def test_capture_during_preview_raises_without_capturing(camera):
    camera.start_preview()
    with pytest.raises(PreviewError, match="stop_preview"):
        camera.capture_frame()
    assert not hasattr(camera, "capture_args")


def test_a_capture_after_a_failed_stop_tries_the_stop_again(camera):
    camera.start_preview()
    camera.fail_stop = True
    with pytest.raises(DeviceError):
        camera.stop_preview()
    assert camera.preview is None
    # Still failing: the capture raises rather than capture with preview's state.
    with pytest.raises(DeviceError):
        camera.capture_frame()
    camera.fail_stop = False
    camera.capture_frame()
    assert camera.preview_calls[-2:] == [("stop",), ("stop",)]
    # Once stopped, captures don't stop again.
    camera.capture_frame()
    assert camera.preview_calls[-1] == ("stop",)
    assert camera.preview_calls.count(("stop",)) == 3
