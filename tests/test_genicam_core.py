"""The shared GenICam camera core, tested against the in-memory fake backend."""

import logging
import math
import pickle
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import ClassVar

import numpy as np
import pytest

from contracts import FrameCameraContract
from educelab.devices import DeviceInfo
from educelab.devices.cameras import (
    EXPOSURE_TIME,
    FRAME_RATE,
    GAIN,
    HEIGHT,
    PIXEL_FORMAT,
    SENSOR_HEIGHT,
    SENSOR_WIDTH,
    THROUGHPUT_LIMIT,
    TRIGGER,
    WIDTH,
    GenICamCamera,
    PreviewRegion,
    _genicam,
)
from educelab.devices.cameras._genicam import BufferStatus
from educelab.devices.errors import (
    CommandRejected,
    DeviceBusy,
    DeviceError,
    DeviceNotFound,
    DeviceTimeout,
    NotConnected,
    StreamStalled,
)
from fakes.genicam import (
    SCENE,
    FakeBackend,
    FakeCamera,
    FakeCameraError,
    FakeFrame,
    FrameSpec,
    cm3_31s4c,
    cm3_50s5m,
    ids_u3_36p,
)
from fakes.timing import CM3_50S5M_TIMING

MONO = "4108000001"
# The CM3's on-camera processing settings (spinnaker.md, Color).
PROCESSING = (
    "GammaEnabled",
    "Gamma",
    "SharpnessEnabled",
    "SharpnessAuto",
    "Sharpness",
    "HueEnabled",
    "Hue",
    "SaturationEnabled",
    "Saturation",
    "LUTEnable",
    "pgrDefectPixelCorrectionEnable",
)
COLOR = "4108000002"
MB = 1_000_000


@pytest.fixture
def backend():
    return FakeBackend(
        [
            FakeCamera(MONO, "U3-36P0XCP-M"),
            FakeCamera(COLOR, "U3-36P0XCP-C", color=True),
        ]
    )


@pytest.fixture
def fake(backend):
    """The fake hardware behind the mono camera."""
    return backend.cameras[0]


@pytest.fixture
def camera(backend):
    with GenICamCamera(MONO, backend) as camera:
        yield camera


def connection(backend):
    return backend.connections[-1]


def only(*cameras, **options):
    """A backend with one camera, built with ``options``."""
    return FakeBackend([FakeCamera(MONO, **options), *cameras])


def assert_released(backend):
    assert all(not c.opened and not c.streaming for c in backend.cameras)
    assert all(c.held == [] for c in backend.cameras)


def stale(fake, age=1.0):
    """A frame already waiting in a buffer, exposed ``age`` seconds ago."""
    return FrameSpec(timestamp_ns=fake.device_time_ns() - round(age * 1e9))


# --- Open and close -----------------------------------------------------------


def test_constructor_does_not_touch_the_backend(backend, fake):
    GenICamCamera(MONO, backend)
    assert fake.open_calls == 0


def test_open_opens_the_camera(camera, fake):
    assert fake.opened
    assert fake.open_calls == 1


def test_close_lets_go_of_the_camera(backend, fake):
    camera = GenICamCamera(MONO, backend)
    camera.open()
    camera.close()
    assert_released(backend)


def test_reopening_opens_again(backend, fake):
    camera = GenICamCamera(MONO, backend)
    with camera:
        pass
    with camera:
        assert fake.opened
    assert fake.open_calls == 2


def test_unknown_serial_raises_device_not_found_naming_what_is_attached(backend):
    with pytest.raises(DeviceNotFound, match=f"{MONO}.*{COLOR}"):
        GenICamCamera("99999999", backend).open()


def test_camera_held_elsewhere_raises_device_busy(backend, fake):
    fake.busy = True
    camera = GenICamCamera(MONO, backend)
    with pytest.raises(DeviceBusy, match=MONO) as info:
        camera.open()
    assert not camera.is_open
    assert info.value.__context__ is None


def test_failed_configuration_releases_everything(backend, fake):
    fake.failures["write AcquisitionMode"] = FakeCameraError("access", "nope")
    camera = GenICamCamera(MONO, backend)
    with pytest.raises(DeviceError, match="AcquisitionMode"):
        camera.open()
    assert not camera.is_open
    assert_released(backend)


def test_unplugged_camera_fails_to_open(backend, fake):
    fake.attached = False
    with pytest.raises(DeviceNotFound):
        GenICamCamera(MONO, backend).open()


def test_close_after_unplugging_still_lets_go(backend, fake):
    camera = GenICamCamera(MONO, backend)
    camera.open()
    fake.attached = False
    camera.close()
    assert not camera.is_open
    assert not fake.opened


def test_close_raises_if_stopping_acquisition_fails(backend, fake):
    camera = GenICamCamera(MONO, backend)
    camera.open()
    fake.failures["stop"] = FakeCameraError("state", "stream stuck")
    with pytest.raises(DeviceError, match="stream stuck"):
        camera.close()
    assert not camera.is_open


# --- Timestamp offset ---------------------------------------------------------


def test_open_measures_the_timestamp_offset(camera, fake):
    assert fake.latch_calls == _genicam.TIMESTAMP_SAMPLES
    assert camera.timestamp_offset == pytest.approx(fake.device_epoch, abs=0.01)
    assert camera.timestamp_node == "Timestamp"


def test_timestamp_offset_can_be_remeasured(camera, fake):
    fake.device_epoch += 2.0
    camera.measure_timestamp_offset()
    assert camera.timestamp_offset == pytest.approx(fake.device_epoch, abs=0.01)


def test_older_timestamp_node_is_used_as_a_fallback():
    backend = only(timestamp_node="TimestampLatchValue")
    with GenICamCamera(MONO, backend) as camera:
        assert camera.timestamp_node == "TimestampLatchValue"
        expected = backend.cameras[0].device_epoch
        assert camera.timestamp_offset == pytest.approx(expected, abs=0.01)


def test_a_camera_that_cannot_latch_has_no_offset():
    with GenICamCamera(MONO, only(without=["TimestampLatch"])) as camera:
        assert camera.timestamp_offset is None
        frame = camera.capture_frame()
        with pytest.raises(DeviceError, match="latch"):
            camera.capture_frame(not_before=datetime.now(UTC))
    assert frame.timestamp.tzinfo is not None


LATENCY = 0.0008


def arrival_only(**options):
    """A backend whose camera can't latch, but whose frames carry arrival times."""
    return only(without=["TimestampLatch"], arrival_latency=LATENCY, **options)


def test_without_a_latch_the_offset_comes_from_frame_arrivals():
    backend = arrival_only()
    with GenICamCamera(MONO, backend) as camera:
        expected = backend.cameras[0].device_epoch + LATENCY
        assert camera.timestamp_offset == pytest.approx(expected, abs=1e-6)
        assert camera.timestamp_source == "arrival"


def test_a_latched_camera_reports_its_source(camera):
    assert camera.timestamp_source == "latch"
    assert camera.capture_frame().metadata["timestamp_source"] == "latch"


def test_not_before_works_from_frame_arrivals():
    with GenICamCamera(MONO, arrival_only()) as camera:
        request = datetime.now(UTC)
        frame = camera.capture_frame(not_before=request)
    assert frame.timestamp >= request
    assert frame.metadata["timestamp_source"] == "arrival"


def test_stale_frames_are_dropped_by_arrival_time():
    backend = arrival_only()
    fake = backend.cameras[0]
    with GenICamCamera(MONO, backend) as camera:
        fake.queue_frames(stale(fake), stale(fake, 0.5))
        request = datetime.now(UTC)
        frame = camera.capture_frame(not_before=request)
    assert frame.metadata["stale_frames"] == 2
    assert frame.timestamp >= request


def test_a_slow_arrival_does_not_skew_the_offset():
    # The fastest recent arrival is the best estimate of the offset.
    backend = arrival_only()
    fake = backend.cameras[0]
    with GenICamCamera(MONO, backend) as camera:
        fake.arrival_latency = 0.5
        camera.capture_frame()
        expected = fake.device_epoch + LATENCY
        assert camera.timestamp_offset == pytest.approx(expected, abs=1e-6)


def test_remeasuring_from_arrivals_follows_a_jump():
    backend = arrival_only()
    fake = backend.cameras[0]
    with GenICamCamera(MONO, backend) as camera:
        fake.device_epoch += 2.0
        camera.measure_timestamp_offset()
        expected = fake.device_epoch + LATENCY
        assert camera.timestamp_offset == pytest.approx(expected, abs=1e-6)


def test_triggered_frames_stamped_before_their_trigger_are_dated_by_it():
    # The IDS U3-36PxXCP stamps a frame when it's ready for it, before the
    # trigger that exposes it (ids-u3-36p0xcp.md, Timestamps).
    backend = arrival_only(ready_after=0.001)
    with GenICamCamera(MONO, backend) as camera:
        camera.set_setting(TRIGGER, "Software")
        time.sleep(0.01)
        # The host clock, not datetime.now(): on Windows before Python 3.13 that
        # ticks every 15.6 ms, so done could read earlier than the trigger.
        request = datetime.fromtimestamp(_genicam.host_time(), UTC)
        frame = camera.capture_frame(not_before=request)
        done = datetime.fromtimestamp(_genicam.host_time(), UTC)
    assert frame.metadata["stale_frames"] == 0
    assert frame.metadata["retriggers"] == 0
    assert request <= frame.timestamp <= done
    assert frame.metadata["timestamp_source"] == "trigger"


def test_triggers_wait_for_a_camera_busy_just_after_a_frame():
    # The IDS U3-36PxXCP ignores triggers for about 3 ms after a frame.
    backend = only(busy_after_frame=0.005)
    fake = backend.cameras[0]
    with GenICamCamera(MONO, backend) as camera:
        camera.set_setting(TRIGGER, "Software")
        frames = [camera.capture_frame() for _ in range(3)]
    assert fake.ignored_while_busy == 0
    assert all(f.metadata["retriggers"] == 0 for f in frames)


def test_a_frame_stamped_before_an_older_trigger_is_still_stale(monkeypatch):
    backend = arrival_only(ready_after=0.001)
    with GenICamCamera(MONO, backend) as camera:
        camera.set_setting(TRIGGER, "Software")
        time.sleep(0.01)
        camera.trigger()
        time.sleep(0.01)
        request = datetime.now(UTC)
        # Its frame is still on the way, so discarding waiting frames misses it.
        monkeypatch.setattr(camera, "_discard_waiting_frames", lambda: None)
        frame = camera.capture_frame(not_before=request)
    assert frame.metadata["stale_frames"] == 1
    assert frame.timestamp >= request


def test_with_neither_a_latch_nor_arrivals_there_is_no_source():
    with GenICamCamera(MONO, only(without=["TimestampLatch"])) as camera:
        assert camera.timestamp_source is None
        assert camera.capture_frame().metadata["timestamp_source"] is None


def test_with_neither_a_latch_nor_arrivals_open_grabs_nothing():
    # Grabbing would only learn there are no arrival times, after waiting for
    # a frame a camera that isn't streaming never sends.
    backend = only(without=["TimestampLatch"])
    with GenICamCamera(MONO, backend):
        assert connection(backend).grab_timeouts == []


# --- Identity -----------------------------------------------------------------


def test_info_before_open_names_the_serial(backend):
    info = GenICamCamera(MONO, backend).info
    assert info.backend == "fake"
    assert info.serial_number == MONO


def test_info_after_open_has_model_and_firmware(camera):
    assert camera.info == DeviceInfo(
        "fake",
        "U3-36P0XCP-M",
        serial_number=MONO,
        firmware_version="1.0.0",
        vendor="IDS Imaging",
    )


def test_a_vendor_that_cant_be_read_doesnt_stop_open(backend, fake):
    fake.failures["read DeviceVendorName"] = FakeCameraError("access", "nope")
    with GenICamCamera(MONO, backend) as camera:
        assert camera.info.vendor is None
        assert camera.info.model == "U3-36P0XCP-M"


def test_info_after_open_reports_the_cameras_own_serial(backend, fake):
    # E.g. Aravis lists FLIR cameras by USB serial, but the camera knows its own.
    fake.set("DeviceSerialNumber", "20298452")
    camera = GenICamCamera(MONO, backend)
    assert camera.info.serial_number == MONO
    with camera:
        assert camera.info.serial_number == "20298452"
    assert camera.info.serial_number == "20298452"
    assert MONO in repr(camera)


def test_info_keeps_the_given_serial_if_the_camera_has_none():
    with GenICamCamera(MONO, only(without=["DeviceSerialNumber"])) as camera:
        assert camera.info.serial_number == MONO


def test_repr_names_the_serial(backend):
    assert MONO in repr(GenICamCamera(MONO, backend))


# --- Settings -----------------------------------------------------------------


def test_settings_cover_exposure_gain_format_auto_modes_and_throughput(camera):
    assert set(camera.settings()) == {
        EXPOSURE_TIME,
        "ExposureAuto",
        GAIN,
        "GainAuto",
        PIXEL_FORMAT,
        WIDTH,
        HEIGHT,
        SENSOR_WIDTH,
        SENSOR_HEIGHT,
        THROUGHPUT_LIMIT,
        TRIGGER,
        "current_throughput",
        "resulting_frame_rate",
        "link_speed",
    }


# The nodes each setting needs. Reading or writing one setting reads nothing else.
SETTING_NODES = {
    EXPOSURE_TIME: {"ExposureTime"},
    "ExposureAuto": {"ExposureAuto"},
    GAIN: {"Gain"},
    "GainAuto": {"GainAuto"},
    PIXEL_FORMAT: {"PixelFormat"},
    WIDTH: {"Width"},
    HEIGHT: {"Height"},
    SENSOR_WIDTH: {"SensorWidth"},
    SENSOR_HEIGHT: {"SensorHeight"},
    THROUGHPUT_LIMIT: {"DeviceLinkThroughputLimit", "DeviceLinkThroughputLimitMode"},
    TRIGGER: {"TriggerMode", "TriggerSource", "TriggerSelector"},
    "current_throughput": {"DeviceLinkCurrentThroughput"},
    "resulting_frame_rate": {"AcquisitionResultingFrameRate", "AcquisitionFrameRate"},
    "link_speed": {"DeviceLinkSpeed", "U3VCurrentSpeed"},
}

# A write that can move the frame period is followed by a timing check: it reads
# the exposure back and, on a camera whose rate the driver sets, the trigger mode
# and the rate. One that pauses acquisition also reads the exposure to wait out.
TIMED = {"ExposureTime", "TriggerMode", "AcquisitionFrameRate"}
WRITE_NODES = {
    EXPOSURE_TIME: TIMED,
    "ExposureAuto": TIMED,
    PIXEL_FORMAT: TIMED,
    THROUGHPUT_LIMIT: TIMED,
    TRIGGER: TIMED,
}


@pytest.fixture(params=["sfnc", "ids"])
def any_camera(request, backend):
    camera = ids_camera() if request.param == "ids" else GenICamCamera(MONO, backend)
    with camera:
        camera.set_setting("ExposureAuto", "Off")
        camera.set_setting("GainAuto", "Off")
        yield camera


def test_every_setting_has_its_nodes_listed(any_camera):
    assert set(any_camera.settings()) <= set(SETTING_NODES)


@pytest.mark.parametrize("name", SETTING_NODES)
def test_one_setting_equals_its_entry_in_all_settings(any_camera, name):
    every = any_camera.settings()
    if name not in every:
        with pytest.raises(KeyError):
            any_camera.setting(name)
    else:
        assert any_camera.setting(name) == every[name]


@pytest.mark.parametrize("name", SETTING_NODES)
def test_reading_one_setting_reads_only_its_nodes(any_camera, name):
    if name not in any_camera.settings():
        pytest.skip(f"no {name}")
    reads = connection(any_camera._backend).node_reads
    reads.clear()
    any_camera.setting(name)
    assert set(reads) <= SETTING_NODES[name]


@pytest.mark.parametrize(
    "name",
    [
        n
        for n in SETTING_NODES
        if n not in (WIDTH, HEIGHT, SENSOR_WIDTH, SENSOR_HEIGHT)
        and n not in ("current_throughput", "resulting_frame_rate", "link_speed")
    ],
)
def test_writing_one_setting_reads_only_its_nodes(any_camera, name):
    if name not in any_camera.settings():
        pytest.skip(f"no {name}")
    current = any_camera.setting(name)
    value = "Software" if name == TRIGGER else current.value
    if value is None:
        value = current.minimum
    reads = connection(any_camera._backend).node_reads
    reads.clear()
    any_camera.set_setting(name, value)
    assert set(reads) <= SETTING_NODES[name] | WRITE_NODES.get(name, set())


def test_exposure_time_is_in_seconds(camera):
    exposure = camera.setting(EXPOSURE_TIME)
    assert exposure.value == pytest.approx(0.01)
    assert exposure.minimum == pytest.approx(6e-6)
    assert exposure.maximum == pytest.approx(30.0)
    assert exposure.unit == "s"


def test_exposure_time_is_read_only_while_auto_exposure_runs(camera):
    assert camera.setting("ExposureAuto").value == "Continuous"
    assert camera.setting(EXPOSURE_TIME).read_only
    with pytest.raises(ValueError, match="read-only"):
        camera.set_setting(EXPOSURE_TIME, 0.02)


def test_exposure_time_is_written_in_microseconds(camera, fake):
    camera.set_setting("ExposureAuto", "Off")
    camera.set_setting(EXPOSURE_TIME, 0.02)
    assert fake.get("ExposureTime") == pytest.approx(20_000.0)
    assert camera.setting(EXPOSURE_TIME).value == pytest.approx(0.02)


def test_stopping_and_closing_pass_the_exposure_time(backend):
    # A backend may wait for the frame being exposed before dropping its stream.
    with GenICamCamera(MONO, backend) as camera:
        camera.set_setting("ExposureAuto", "Off")
        camera.set_setting(EXPOSURE_TIME, 0.02)
        camera.set_setting(PIXEL_FORMAT, "Mono16")
        conn = connection(backend)
        assert conn.stop_exposure_times[-1] == pytest.approx(0.02)
        camera.set_setting(EXPOSURE_TIME, 0.03)
    assert conn.stop_exposure_times[-1] == pytest.approx(0.03)


def test_the_first_start_is_given_the_exposure_time(backend, fake):
    # So a start that fails at open waits out a long exposure before giving up.
    fake.set("ExposureAuto", "Off")
    fake.set("ExposureTime", 250_000.0)
    with GenICamCamera(MONO, backend):
        assert connection(backend).start_exposure_times[0] == pytest.approx(0.25)


def test_a_failed_exposure_read_does_not_block_a_paused_write(camera, backend, fake):
    fake.failures["read ExposureTime"] = FakeCameraError("io", "link busy")
    camera.set_setting(PIXEL_FORMAT, "Mono16")
    assert fake.get("PixelFormat") == "Mono16"
    assert connection(backend).stop_exposure_times[-1] == 0.0


def test_close_lets_go_even_if_the_exposure_read_raises_anything(backend, monkeypatch):
    camera = GenICamCamera(MONO, backend)
    camera.open()

    def unplugged(name):
        raise RuntimeError("raw library error")

    monkeypatch.setattr(connection(backend), "is_readable", unplugged)
    camera.close()
    assert connection(backend).closed
    assert_released(backend)


def test_a_connection_that_does_not_drain_is_not_asked_for_the_exposure(
    camera, backend
):
    conn = connection(backend)
    conn.drains_on_stop = False
    conn.node_reads.clear()
    camera.set_setting(PIXEL_FORMAT, "Mono16")
    camera.close()
    assert conn.stop_exposure_times[-2:] == [0.0, 0.0]


def test_exposure_time_limits_survive_the_unit_conversion(camera, fake):
    camera.set_setting("ExposureAuto", "Off")
    for limit in ("minimum", "maximum"):
        camera.set_setting(EXPOSURE_TIME, getattr(camera.setting(EXPOSURE_TIME), limit))
    assert fake.get("ExposureTime") == fake.range("ExposureTime")[1]


def test_gain_is_in_decibels(camera, fake):
    gain = camera.setting(GAIN)
    assert (gain.minimum, gain.maximum, gain.unit) == (0.0, 47.99, "dB")
    camera.set_setting("GainAuto", "Off")
    camera.set_setting(GAIN, 12)
    assert fake.get("Gain") == 12.0
    assert camera.setting(GAIN).value == 12.0


IDS = "IDS Imaging Development Systems GmbH"


def ids_camera(**options):
    """An open camera behaving as the IDS U3-36PxXCP's nodes do."""
    options = {"vendor": IDS, "auto": False, "ids_nodes": True, **options}
    return GenICamCamera(MONO, only(**options))


def test_a_linear_gain_offers_the_decibels_of_each_factor_the_camera_keeps():
    with ids_camera() as camera:
        gain = camera.setting(GAIN)
        assert gain.unit == "dB"
        assert gain.value == 0.0
        factors = [10 ** (db / 20) for db in gain.choices]
        assert len(factors) == 49
        assert factors[:3] == pytest.approx([1, 1.0625, 1.125])
        assert factors[16:18] == pytest.approx([2, 2.125])
        assert factors[32:34] == pytest.approx([4, 4.25])
        assert factors[-1] == pytest.approx(8.0)


def test_a_linear_gain_choice_is_written_as_its_exact_factor():
    with ids_camera() as camera:
        fake = camera._backend.cameras[0]
        for db in camera.setting(GAIN).choices:
            camera.set_setting(GAIN, db)
            assert camera.setting(GAIN).value == db
        camera.set_setting(GAIN, camera.setting(GAIN).nearest(6.0))
        assert fake.get("Gain") == 2.0
        assert camera.capture_frame().metadata[GAIN] == pytest.approx(6.0206, abs=1e-4)


def test_a_linear_gain_refuses_a_value_the_camera_would_round():
    with ids_camera() as camera, pytest.raises(ValueError, match="not a choice"):
        camera.set_setting(GAIN, 6.0)


def ids_backend_with_gain_range(low, high):
    backend = only(vendor=IDS, auto=False, ids_nodes=True)
    gain = backend.cameras[0].nodes["Gain"]
    gain.value, gain.minimum, gain.maximum = low, low, high
    return backend


def test_a_linear_gain_minimum_read_a_hair_high_still_offers_0_db():
    with GenICamCamera(MONO, ids_backend_with_gain_range(1.0000001, 8.042)) as camera:
        gain = camera.setting(GAIN)
        assert gain.value == 0.0
        assert gain.choices[0] == 0.0
        assert camera.capture_frame().metadata[GAIN] == 0.0


@pytest.mark.parametrize(("low", "high"), [(0.0, 4.0), (1.01, 1.05)])
def test_a_linear_gain_without_steps_is_offered_as_a_decibel_range(low, high):
    with GenICamCamera(MONO, ids_backend_with_gain_range(low, high)) as camera:
        gain = camera.setting(GAIN)
        assert gain.choices is None
        assert gain.maximum == pytest.approx(20 * math.log10(high))


def test_the_same_gain_factor_from_another_vendor_stays_as_it_is():
    with GenICamCamera(MONO, only(auto=False, ids_nodes=True)) as camera:
        assert camera.setting(GAIN).maximum == pytest.approx(8.042)


def test_a_shorter_exposure_raises_a_self_slowed_frame_rate():
    with ids_camera() as camera:
        fake = camera._backend.cameras[0]
        camera.set_setting(EXPOSURE_TIME, 2.0)
        assert fake.get("AcquisitionFrameRate") == pytest.approx(0.5)
        assert camera.setting("resulting_frame_rate").value == pytest.approx(0.5)
        camera.set_setting(EXPOSURE_TIME, 0.1)
        assert fake.get("AcquisitionFrameRate") == pytest.approx(10.0)
        assert camera.setting("resulting_frame_rate").value == pytest.approx(10.0)


def test_open_raises_a_frame_rate_left_low():
    backend = only(vendor=IDS, auto=False, ids_nodes=True)
    fake = backend.cameras[0]
    fake.opened = True
    fake.write("ExposureTime", 2_000_000.0)
    fake.write("ExposureTime", 10_000.0)
    fake.opened = False
    assert fake.get("AcquisitionFrameRate") == pytest.approx(0.5)
    with GenICamCamera(MONO, backend):
        assert fake.get("AcquisitionFrameRate") == pytest.approx(
            FakeCamera.MAX_FRAME_RATE
        )


def test_other_vendors_frame_rate_is_left_alone():
    # On FLIR cameras the frame rate caps the exposure, so raising it would
    # shrink the exposure range.
    backend = only(auto=False, ids_nodes=True)
    fake = backend.cameras[0]
    with GenICamCamera(MONO, backend) as camera:
        camera.set_setting(EXPOSURE_TIME, 2.0)
        camera.set_setting(EXPOSURE_TIME, 0.1)
        assert fake.get("AcquisitionFrameRate") == pytest.approx(0.5)


def test_a_failed_frame_rate_write_leaves_the_exposure_set(caplog):
    with ids_camera() as camera:
        fake = camera._backend.cameras[0]
        camera.set_setting(EXPOSURE_TIME, 2.0)
        fake.failures["write AcquisitionFrameRate"] = FakeCameraError("access", "no")
        camera.set_setting(EXPOSURE_TIME, 0.1)
        assert camera.setting(EXPOSURE_TIME).value == pytest.approx(0.1)
        assert "AcquisitionFrameRate" in caplog.text


def test_auto_modes_offer_off_and_continuous(camera):
    # "Once" reverts to "Off" on its own, so it would never read back.
    assert camera.setting("ExposureAuto").choices == ("Off", "Continuous")
    assert camera.setting("GainAuto").choices == ("Off", "Continuous")


def test_frame_size_is_reported_before_the_first_capture(camera, fake):
    width, height = camera.setting(WIDTH), camera.setting(HEIGHT)
    assert (width.value, height.value) == (fake.width, fake.height)
    assert (width.unit, width.read_only) == ("px", True)
    assert camera.capture_frame().pixels.shape == (height.value, width.value)


def test_sensor_size_can_differ_from_the_frame_size():
    with GenICamCamera(MONO, only(sensor_size=(32, 24))) as camera:
        assert camera.setting(SENSOR_WIDTH).value == 32
        assert camera.setting(SENSOR_HEIGHT).value == 24
        assert camera.setting(WIDTH).value == 8


def test_pixel_formats_are_the_ones_the_driver_can_shape(backend):
    with GenICamCamera(MONO, backend) as mono:
        assert mono.setting(PIXEL_FORMAT).choices == ("Mono8", "Mono16", "Mono12Packed")
    with GenICamCamera(COLOR, backend) as color:
        # Not YCbCr411, which has no per-pixel shape.
        assert color.setting(PIXEL_FORMAT).choices == (
            "RGB8",
            "BayerRG8",
            "BayerRG16",
            "Mono8",
            "Mono16",
            "Mono12Packed",
        )


def test_set_pixel_format(camera, fake):
    camera.set_setting(PIXEL_FORMAT, "Mono16")
    assert fake.get("PixelFormat") == "Mono16"
    assert camera.setting(PIXEL_FORMAT).value == "Mono16"


def test_open_replaces_a_pixel_format_the_driver_cannot_shape():
    with GenICamCamera(MONO, only(formats=["YCbCr411_8_CbYYCrYY", "Mono8"])) as camera:
        assert camera.setting(PIXEL_FORMAT).choices == ("Mono8",)
        assert camera.setting(PIXEL_FORMAT).value == "Mono8"


def test_a_write_the_camera_refuses_raises_command_rejected(camera, fake):
    camera.set_setting("GainAuto", "Off")
    fake.failures["write Gain"] = FakeCameraError("access", "refused")
    with pytest.raises(CommandRejected, match="refused") as info:
        camera.set_setting(GAIN, 3.0)
    assert info.value.__context__ is None


ALL_SETTINGS = {
    EXPOSURE_TIME,
    "ExposureAuto",
    GAIN,
    "GainAuto",
    PIXEL_FORMAT,
    WIDTH,
    HEIGHT,
    SENSOR_WIDTH,
    SENSOR_HEIGHT,
    THROUGHPUT_LIMIT,
    TRIGGER,
    "current_throughput",
    "resulting_frame_rate",
    "link_speed",
}


@pytest.mark.parametrize(
    ("without", "missing"),
    [
        (["TriggerSoftware"], {TRIGGER}),
        (["TriggerMode"], {TRIGGER}),
        (["TriggerSource"], {TRIGGER}),
        (["DeviceLinkThroughputLimit"], {THROUGHPUT_LIMIT}),
        (["DeviceLinkCurrentThroughput"], {"current_throughput"}),
        (["AcquisitionResultingFrameRate"], {"resulting_frame_rate"}),
        (["DeviceLinkSpeed"], {"link_speed"}),
        (["ExposureAuto"], {"ExposureAuto"}),
        (["Gain", "GainAuto"], {GAIN, "GainAuto"}),
        (["SensorWidth", "SensorHeight"], {SENSOR_WIDTH, SENSOR_HEIGHT}),
        (["AcquisitionMode"], set()),
        (["TriggerSelector"], set()),
        (["Timestamp"], set()),
    ],
)
def test_a_feature_the_camera_lacks_is_not_a_setting(without, missing):
    with GenICamCamera(MONO, only(without=without)) as camera:
        assert set(camera.settings()) == ALL_SETTINGS - missing
        camera.capture_frame()


def test_older_exposure_node_is_used_as_a_fallback():
    backend = only(exposure_node="ExposureTimeAbs", auto=False)
    fake = backend.cameras[0]
    with GenICamCamera(MONO, backend) as camera:
        assert camera.setting(EXPOSURE_TIME).value == pytest.approx(0.01)
        camera.set_setting(EXPOSURE_TIME, 0.02)
        assert fake.get("ExposureTimeAbs") == pytest.approx(20_000.0)
        end_ns = fake.device_time_ns()
        fake.queue_frames(FrameSpec(timestamp_ns=end_ns))
        frame = camera.capture_frame()
        start = camera.timestamp_offset + end_ns / 1e9 - 0.02
    assert frame.metadata[EXPOSURE_TIME] == pytest.approx(0.02)
    assert frame.timestamp.timestamp() == pytest.approx(start, abs=1e-6)


def test_a_camera_without_exposure_time_still_captures():
    backend = only(without=["ExposureTime", "ExposureAuto"])
    with GenICamCamera(MONO, backend) as camera:
        assert EXPOSURE_TIME not in camera.settings()
        frame = camera.capture_frame(not_before=datetime.now(UTC))
        assert frame.metadata[EXPOSURE_TIME] is None
        camera.set_setting(TRIGGER, "Software")
        camera.capture_frame()


def test_a_camera_without_gain_reports_none_in_metadata():
    with GenICamCamera(MONO, only(without=["Gain", "GainAuto"])) as camera:
        assert camera.capture_frame().metadata[GAIN] is None


def test_software_trigger_works_without_a_trigger_selector():
    backend = only(without=["TriggerSelector"])
    with GenICamCamera(MONO, backend) as camera:
        camera.set_setting(TRIGGER, "Software")
        assert camera.setting(TRIGGER).value == "Software"
        camera.capture_frame()


# --- Acquisition --------------------------------------------------------------


def test_open_starts_free_running_acquisition(camera, fake):
    assert fake.streaming
    assert fake.get("AcquisitionMode") == "Continuous"
    assert fake.get("TriggerMode") == "Off"


def test_open_turns_off_a_trigger_mode_left_on(backend, fake):
    fake.set("TriggerMode", "On")
    with GenICamCamera(MONO, backend):
        assert fake.get("TriggerMode") == "Off"


def test_pixel_format_change_pauses_acquisition(camera, fake):
    assert camera.setting(PIXEL_FORMAT).read_only is False
    camera.set_setting(PIXEL_FORMAT, "Mono16")
    assert fake.get("PixelFormat") == "Mono16"
    assert fake.streaming


def test_failed_pixel_format_change_still_resumes_acquisition(camera, fake):
    fake.failures["write PixelFormat"] = FakeCameraError("access", "refused")
    with pytest.raises(CommandRejected):
        camera.set_setting(PIXEL_FORMAT, "Mono16")
    assert fake.streaming


# --- Capture ------------------------------------------------------------------


def test_capture_returns_a_copy_of_the_pixels(camera, fake):
    frame = camera.capture_frame()
    assert frame.pixels.shape == (fake.height, fake.width)
    assert frame.pixels.dtype == np.uint8
    assert frame.pixel_format == "Mono8"
    assert not (frame.pixels == FakeFrame.RELEASED_FILL).all()


def test_capture_timestamp_is_host_time(camera):
    before = datetime.now(UTC)
    frame = camera.capture_frame()
    assert before - timedelta(seconds=0.05) <= frame.timestamp
    assert frame.timestamp <= datetime.now(UTC) + timedelta(seconds=0.05)


def test_capture_metadata(camera, fake):
    metadata = camera.capture_frame().metadata
    assert metadata[EXPOSURE_TIME] == pytest.approx(0.01)
    assert metadata[GAIN] == 0.0
    assert metadata["device_timestamp_ns"] > 0
    assert metadata["frame_id"] == fake.frames_grabbed
    assert metadata["retries"] == 0
    assert metadata["stale_frames"] == 0
    assert metadata["incomplete_frames"] == 0
    assert metadata["missing_trailer"] is False


def test_frame_timestamp_is_the_start_of_exposure(camera, fake):
    # The camera stamps the end of exposure; the driver reports the start.
    end_ns = fake.device_time_ns()
    fake.queue_frames(FrameSpec(timestamp_ns=end_ns))
    frame = camera.capture_frame()
    start = camera.timestamp_offset + end_ns / 1e9 - 0.01
    assert frame.timestamp.timestamp() == pytest.approx(start, abs=1e-6)
    assert frame.metadata["device_timestamp_ns"] == end_ns


def test_a_frame_exposed_partly_before_not_before_is_stale(camera, fake):
    # Its exposure ends 5 ms after the request but began 5 ms before it.
    fake.queue_frames(FrameSpec(timestamp_ns=fake.device_time_ns() + 5_000_000))
    request = datetime.now(UTC)
    frame = camera.capture_frame(not_before=request)
    assert frame.metadata["stale_frames"] == 1
    assert frame.timestamp >= request


def test_capture_rejects_frames_older_than_not_before(camera, fake):
    fake.queue_frames(stale(fake), stale(fake, 0.5))
    request = datetime.now(UTC)
    frame = camera.capture_frame(not_before=request)
    assert frame.timestamp >= request
    assert frame.metadata["stale_frames"] == 2
    assert frame.metadata["retries"] == 2
    assert fake.frames_grabbed == 3


def test_a_future_not_before_waits_for_a_later_frame(camera, fake):
    later = datetime.now(UTC) + timedelta(seconds=0.05)
    frame = camera.capture_frame(not_before=later, timeout=1.0)
    assert frame.timestamp >= later
    assert fake.frames_grabbed == 1


def test_a_not_before_past_the_timeout_fails_without_waiting(camera, fake):
    started = time.monotonic()
    with pytest.raises(DeviceTimeout, match="not_before"):
        camera.capture_frame(
            not_before=datetime.now(UTC) + timedelta(seconds=60), timeout=1.0
        )
    assert time.monotonic() - started < 0.5
    assert fake.frames_grabbed == 0


def test_without_not_before_the_newest_frame_is_taken(camera, fake):
    fake.queue_frames(stale(fake))
    assert camera.capture_frame().metadata["stale_frames"] == 0


def test_incomplete_frames_are_rejected_even_when_first(camera, fake):
    # pgs-scan #83: the check was skipped on the frame normally returned.
    fake.queue_frames(
        FrameSpec(status=BufferStatus.INCOMPLETE),
        FrameSpec(status=BufferStatus.INCOMPLETE),
    )
    frame = camera.capture_frame()
    assert frame.metadata["incomplete_frames"] == 2
    assert frame.metadata["frame_id"] == 3


def test_missing_trailer_frames_are_accepted_and_flagged(camera, fake):
    fake.queue_frames(FrameSpec(status=BufferStatus.MISSING_TRAILER))
    frame = camera.capture_frame()
    assert frame.metadata["missing_trailer"] is True
    assert frame.metadata["incomplete_frames"] == 0


def test_every_grabbed_buffer_is_released(camera, fake):
    # pgs-scan #83: discarded frames leaked their buffers.
    for _ in range(3):
        fake.queue_frames(stale(fake), FrameSpec(status=BufferStatus.INCOMPLETE))
        camera.capture_frame(not_before=datetime.now(UTC))
    assert fake.frames_grabbed == 9
    assert fake.held == []


def test_many_captures_never_exhaust_the_buffer_pool(camera, fake):
    for _ in range(fake.buffer_count * 3):
        fake.queue_frames(stale(fake))
        camera.capture_frame(not_before=datetime.now(UTC))
    assert fake.held == []


def test_a_frame_that_fails_to_read_is_still_released(camera, fake, monkeypatch):
    def broken(self, buffer, not_before, exposure):
        raise DeviceError("unreadable")

    monkeypatch.setattr(GenICamCamera, "_take", broken)
    with pytest.raises(DeviceError, match="unreadable"):
        camera.capture_frame()
    assert fake.held == []


def test_retries_are_bounded_by_the_timeout(camera, fake):
    # pgs-scan #83: its stale-frame loop could run forever.
    fake.queue_frames(*(stale(fake) for _ in range(100_000)))
    with pytest.raises(DeviceTimeout, match="stale") as info:
        camera.capture_frame(not_before=datetime.now(UTC), timeout=0.05)
    assert 0 < fake.frames_grabbed < 100_000
    assert fake.held == []
    assert info.value.__context__ is None


def test_offset_is_remeasured_when_a_round_of_retries_runs_out(camera, fake):
    # The camera's counter jumped, so every frame looks 5 s old until the
    # offset is measured again.
    fake.device_epoch += 5.0
    frame = camera.capture_frame(not_before=datetime.now(UTC))
    assert frame.metadata["retries"] == _genicam.RETRIES_BEFORE_REMEASURE
    assert frame.metadata["timestamp_remeasured"] is True
    assert fake.latch_calls == 2 * _genicam.TIMESTAMP_SAMPLES
    assert camera.timestamp_offset == pytest.approx(fake.device_epoch, abs=0.01)


def test_no_frame_in_time_raises_device_timeout(camera, fake):
    fake.buffer_count = 0
    with pytest.raises(DeviceTimeout) as info:
        camera.capture_frame()
    assert info.value.__context__ is None


def test_timeout_before_any_frame_hints_at_another_program(camera, fake):
    fake.buffer_count = 0
    with pytest.raises(DeviceTimeout, match=r"\(another program"):
        camera.capture_frame()


def test_timeout_after_a_frame_has_no_hint(camera, fake):
    camera.capture_frame()
    fake.buffer_count = 0
    with pytest.raises(DeviceTimeout) as info:
        camera.capture_frame()
    assert "another program" not in str(info.value)


def test_grab_timeout_is_the_time_left(camera, backend):
    seen = connection(backend).grab_timeouts
    camera.capture_frame(timeout=2.0)
    assert 1.9 <= seen[-1] <= 2.0
    camera.capture_frame(timeout=math.inf)
    assert seen[-1] is None
    camera.capture_frame()
    assert seen[-1] <= camera.capture_timeout


def test_capture_in_each_pixel_format(backend):
    with GenICamCamera(COLOR, backend) as camera:
        for fmt, shape, dtype in (
            ("RGB8", (6, 8, 3), np.uint8),
            ("Mono16", (6, 8), np.uint16),
            ("BayerRG8", (6, 8), np.uint8),
        ):
            camera.set_setting(PIXEL_FORMAT, fmt)
            frame = camera.capture_frame()
            assert (frame.pixel_format, frame.pixels.shape) == (fmt, shape)
            assert frame.pixels.dtype == dtype


def test_close_after_captures_releases_everything(backend, fake):
    camera = GenICamCamera(MONO, backend)
    with camera:
        fake.queue_frames(stale(fake))
        camera.capture_frame(not_before=datetime.now(UTC))
        fake.queue_frames(*(stale(fake) for _ in range(100_000)))
        with pytest.raises(DeviceTimeout):
            camera.capture_frame(not_before=datetime.now(UTC), timeout=0.02)
    assert_released(backend)


# --- Packed and deep formats ---------------------------------------------------


def test_mono10g40ids_unpacks_four_pixels_from_five_bytes():
    # Bytes 0-3 hold each pixel's upper 8 bits; byte 4 their low 2 bits, pixel 0
    # in its lowest bits (verified; ids-u3-36p0xcp.md, Pixel formats).
    values = np.array([[1023, 0, 514, 3]], dtype=np.uint16)
    upper = (values >> 2).astype(np.uint8).ravel()
    low = sum(int(v & 3) << (2 * i) for i, v in enumerate(values.ravel()))
    packed = bytes([*upper, low])
    pixels = _genicam.shaped_pixels(packed, "Mono10g40IDS", width=4, height=1)
    assert pixels.dtype == np.uint16
    np.testing.assert_array_equal(pixels, values)


# Two pixels, 0xABC and 0x123, in each 12-bit packing (spinnaker.md, Pixel formats).
GIGE_12 = bytes([0xAB, 0x3C, 0x12])  # high bytes 0 and 2, low nibbles in byte 1
PFNC_12 = bytes([0xBC, 0x3A, 0x12])  # LSB first


@pytest.mark.parametrize(
    ("pixel_format", "packed"),
    [
        ("Mono12Packed", GIGE_12),
        ("Mono12p", PFNC_12),
        *((f"Bayer{o}12Packed", GIGE_12) for o in ("RG", "GB", "GR", "BG")),
        *((f"Bayer{o}12p", PFNC_12) for o in ("RG", "GB", "GR", "BG")),
    ],
)
def test_12_bit_formats_unpack_to_the_low_bits_of_uint16(pixel_format, packed):
    pixels = _genicam.shaped_pixels(packed * 4, pixel_format, width=4, height=2)
    assert pixels.dtype == np.uint16
    np.testing.assert_array_equal(pixels, [[0xABC, 0x123] * 2] * 2)
    assert _genicam.bit_depth(pixel_format) == 12
    assert _genicam.full_scale(pixel_format) == 4095


def test_ycbcr_keeps_the_cameras_byte_order():
    data = bytes(range(24))
    # Cb, Y, Cr per pixel, like GStreamer's IYU2.
    full = _genicam.shaped_pixels(data, "YCbCr8_CbYCr", width=4, height=2)
    assert full.shape == (2, 4, 3) and full.dtype == np.uint8
    np.testing.assert_array_equal(full[0, 1], [3, 4, 5])
    # Cb Y Cr Y over pixel pairs, like FFmpeg's uyvy422 and OpenCV's UYVY.
    shared = _genicam.shaped_pixels(data[:16], "YCbCr422_8_CbYCrY", width=4, height=2)
    assert shared.shape == (2, 4, 2)
    np.testing.assert_array_equal(shared[0], [[0, 1], [2, 3], [4, 5], [6, 7]])
    assert _genicam.bit_depth("YCbCr422_8_CbYCrY") == 8


@pytest.mark.parametrize(
    ("code", "name"),
    [
        (0x010C0006, "Mono12Packed"),
        (0x010C0047, "Mono12p"),
        (0x010C002B, "BayerRG12Packed"),
        (0x010C0059, "BayerRG12p"),
        (0x010C0053, "BayerBG12p"),
        # The CM3-U3-31S4C sends the PFNC's YUV codes for its YCbCr formats
        # (spinnaker.md); the same bytes under the YCbCr codes map the same way.
        (0x0210001F, "YCbCr422_8_CbYCrY"),
        (0x02100043, "YCbCr422_8_CbYCrY"),
        (0x02180020, "YCbCr8_CbYCr"),
        (0x0218003A, "YCbCr8_CbYCr"),
    ],
)
def test_pfnc_codes_of_the_color_formats(code, name):
    assert _genicam.pfnc_name(code) == name


def test_ycbcr411_has_no_shape_so_is_not_offered():
    assert "YCbCr411_8_CbYYCrYY" not in _genicam._PIXEL_FORMATS
    with pytest.raises(DeviceError, match="unsupported pixel format"):
        _genicam.pfnc_name(0x020C001E)


@pytest.mark.parametrize(
    ("pixel_format", "depth"),
    [
        ("Mono8", 8),
        ("Mono16", 16),
        ("RGB8", 8),
        ("BayerRG16", 16),
        ("Mono10g40IDS", 10),
        ("Mono12p", 12),
        ("YCbCr8_CbYCr", 8),
    ],
)
def test_bit_depth_of_each_format(pixel_format, depth):
    assert _genicam.bit_depth(pixel_format) == depth


def test_frames_carry_their_bit_depth(camera):
    assert camera.capture_frame().metadata["bit_depth"] == 8
    camera.set_setting(PIXEL_FORMAT, "Mono16")
    assert camera.capture_frame().metadata["bit_depth"] == 16


def test_ten_bit_frames_capture_and_preview():
    backend = only(formats=["Mono8", "Mono10g40IDS"])
    with GenICamCamera(MONO, backend) as camera:
        assert "Mono10g40IDS" in camera.setting(PIXEL_FORMAT).choices
        camera.set_setting(PIXEL_FORMAT, "Mono10g40IDS")
        frame = camera.capture_frame()
        assert frame.pixels.dtype == np.uint16
        assert frame.metadata["bit_depth"] == 10
        camera.start_preview()
        preview = camera.preview_frame()
    # Left at the camera's depth. Consecutive fake frames differ by 1 in value.
    assert preview.pixel_format == "Mono10g40IDS"
    assert preview.pixels.dtype == np.uint16
    assert abs(int(preview.pixels.max()) - int(frame.pixels.max())) <= 1


# --- Preview ------------------------------------------------------------------


def test_preview_keeps_the_frames_depth_and_size(camera):
    camera.set_setting(PIXEL_FORMAT, "Mono16")
    full = camera.capture_frame().pixels
    camera.start_preview()
    preview = camera.preview_frame()
    assert preview.pixel_format == "Mono16"
    assert preview.pixels.dtype == np.uint16
    assert preview.pixels.shape == full.shape
    # Consecutive frames differ only by frame number, here at most 1 count.
    assert abs(int(preview.pixels[0, 0]) - int(full[0, 0])) <= 1


def test_preview_of_a_large_sensor_is_reduced_on_request():
    with GenICamCamera(MONO, only(width=4000, height=3000)) as camera:
        geometry = camera.start_preview(max_size=1280)
        preview = camera.preview_frame()
    assert (geometry.width, geometry.height) == (1000, 750)
    assert preview.pixels.shape == (750, 1000)
    assert preview.pixels.flags.c_contiguous


def test_preview_crops_to_the_region():
    with GenICamCamera(MONO, only(width=400, height=300)) as camera:
        whole = camera.capture_frame().pixels
        geometry = camera.start_preview((0.5, 0.5, 0.25, 0.5))
        preview = camera.preview_frame()
    assert geometry.region == PreviewRegion(0.5, 0.5, 0.25, 0.5)
    assert preview.pixels.shape == (150, 100)
    assert abs(int(preview.pixels[0, 0]) - int(whole[150, 200])) <= 1


def test_preview_timestamps_come_from_the_camera(camera):
    camera.start_preview()
    ready = datetime.now(UTC)
    assert camera.preview_frame(not_before=ready).timestamp >= ready


def test_preview_refuses_not_before_when_frames_cant_be_timed():
    with GenICamCamera(MONO, only(without=["TimestampLatch"])) as camera:
        camera.start_preview()
        assert camera.preview_frame().timestamp.tzinfo is not None
        with pytest.raises(DeviceError, match="not_before"):
            camera.preview_frame(not_before=datetime.now(UTC))


def test_preview_releases_its_buffer(camera, fake):
    camera.start_preview()
    camera.preview_frame()
    assert fake.held == []


# --- Preview with a hardware ROI ----------------------------------------------

CM3 = {
    "width": 2448,
    "height": 2048,
    "roi": True,
    "decimation": 2,
    "decimation_horizontal_follows": True,
}
QUARTER = PreviewRegion(0.25, 0.25, 0.25, 0.25)


@pytest.fixture
def roi_fake():
    return FakeCamera(MONO, **CM3)


@pytest.fixture
def roi_camera(roi_fake):
    with GenICamCamera(MONO, FakeBackend([roi_fake])) as camera:
        roi_fake.writes.clear()
        yield camera


def geometry_of(fake):
    names = ("OffsetX", "OffsetY", "Width", "Height")
    return tuple(fake.get(name) for name in names)


def restarts(fake):
    """Node writes that needed acquisition stopped."""
    return [name for name, _ in fake.writes if name in ("Width", "Height")]


def test_full_preview_at_full_resolution_touches_nothing(roi_camera, roi_fake):
    geometry = roi_camera.start_preview()
    assert (geometry.width, geometry.height) == (2448, 2048)
    assert geometry.region.is_full
    roi_camera.preview_frame()
    roi_camera.stop_preview()
    assert roi_fake.writes == []


def test_a_region_becomes_a_camera_roi(roi_camera, roi_fake):
    geometry = roi_camera.start_preview(QUARTER)
    x, y, width, height = geometry_of(roi_fake)
    assert (x, y) == (612, 512)
    # The region, plus room for the offset increment, on the size increment.
    assert (width, height) == (616, 514)
    assert geometry.region == QUARTER
    assert (geometry.width, geometry.height) == (612, 512)
    frame = roi_camera.preview_frame()
    assert frame.pixels.shape == (512, 612)
    assert frame.geometry == geometry


def test_moving_a_region_writes_only_offsets(roi_camera, roi_fake):
    roi_camera.start_preview(QUARTER)
    roi_fake.writes.clear()
    for step in range(1, 20):
        moved = PreviewRegion(0.25 + step / 100, 0.25 + step / 150, 0.25, 0.25)
        geometry = roi_camera.start_preview(moved)
        assert moved.contains(geometry.region)
        assert roi_camera.preview_frame().geometry == geometry
    assert {name for name, _ in roi_fake.writes} == {"OffsetX", "OffsetY"}
    assert roi_fake.streaming


def test_asking_for_the_same_preview_again_writes_nothing(roi_camera, roi_fake):
    first = roi_camera.start_preview(QUARTER)
    roi_fake.writes.clear()
    assert roi_camera.start_preview(QUARTER) == first
    assert roi_fake.writes == []


def test_offsets_locked_while_streaming_move_with_a_restart():
    fake = FakeCamera(MONO, **CM3, offsets_while_streaming=False)
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        camera.start_preview(QUARTER)
        geometry = camera.start_preview(PreviewRegion(0.5, 0.5, 0.25, 0.25))
        assert geometry_of(fake)[:2] == (1224, 1024)
        assert camera.preview_frame().geometry == geometry


def test_scale_is_preview_pixels_per_capture_pixel(roi_camera, roi_fake):
    whole = roi_camera.start_preview()
    assert whole.capture_size == (2448, 2048) and whole.scale == 1.0
    # Every pixel of a region is still every pixel.
    assert roi_camera.start_preview(QUARTER).scale == 1.0
    # Decimation by 2, then every other pixel on the host.
    reduced = roi_camera.start_preview(max_size=700)
    assert reduced.capture_size == (2448, 2048)
    assert reduced.scale == pytest.approx(0.25)
    assert roi_camera.preview_frame().geometry.scale == pytest.approx(0.25)


def test_sharpening_is_offered_where_the_camera_has_it_and_left_as_found():
    fake = FakeCamera(MONO, **CM3, formats=("Mono8", "Mono16"), sharpness=True)
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        # Unavailable in Mono8 on the CM3, so not offered there.
        assert "SharpnessEnabled" not in camera.settings()
        camera.set_setting(PIXEL_FORMAT, "Mono16")
        assert camera.setting("SharpnessEnabled").value is True
        assert not [name for name, _ in fake.writes if name == "SharpnessEnabled"]
        camera.set_setting("SharpnessEnabled", False)
        assert fake.get("SharpnessEnabled") is False
        assert camera.setting("SharpnessEnabled").value is False


@pytest.fixture
def cm3_rgb():
    """An open CM3-U3-31S4C in RGB8, with its processing as found."""
    fake = cm3_31s4c(auto=False)
    with GenICamCamera(fake.serial, FakeBackend([fake])) as camera:
        camera.set_setting(PIXEL_FORMAT, "RGB8")
        yield camera, fake


def test_processing_is_offered_under_its_native_names(cm3_rgb):
    camera, _ = cm3_rgb
    found = camera.settings()
    assert {n: found[n].value for n in PROCESSING} == {
        "GammaEnabled": False,
        "Gamma": 1.0,
        "SharpnessEnabled": True,
        "SharpnessAuto": "Continuous",
        "Sharpness": 1449,
        "HueEnabled": False,
        "Hue": 0.0,
        "SaturationEnabled": True,
        "Saturation": 100.0,
        "LUTEnable": False,
        "pgrDefectPixelCorrectionEnable": False,
    }
    assert (found["Gamma"].minimum, found["Gamma"].maximum) == (0.5, 3.9990234375)
    assert (found["Hue"].unit, found["Saturation"].unit) == ("deg", "%")
    assert found["SharpnessAuto"].choices == ("Off", "Once", "Continuous")
    assert (found["Sharpness"].minimum, found["Sharpness"].maximum) == (0, 4095)


def test_a_processing_value_is_read_only_until_its_switch_allows(cm3_rgb):
    camera, fake = cm3_rgb
    for value, switches in (
        ("Gamma", {"GammaEnabled": True}),
        ("Hue", {"HueEnabled": True}),
        ("Sharpness", {"SharpnessAuto": "Off"}),
    ):
        assert camera.setting(value).read_only, value
        with pytest.raises(ValueError, match="read-only"):
            camera.set_setting(value, camera.setting(value).value)
        for name, on in switches.items():
            camera.set_setting(name, on)
        assert not camera.setting(value).read_only, value
    camera.set_setting("Gamma", 2.0)
    camera.set_setting("Sharpness", 2048)
    assert (fake.get("Gamma"), fake.get("Sharpness")) == (2.0, 2048)


def test_processing_follows_the_pixel_format(cm3_rgb):
    camera, _ = cm3_rgb
    camera.set_setting(PIXEL_FORMAT, "Mono16")
    assert {"Hue", "Saturation", "LUTEnable"}.isdisjoint(camera.settings())
    # Auto sharpening picked again for the new format; the setting reads it.
    assert camera.setting("Sharpness").value == 1024
    camera.set_setting(PIXEL_FORMAT, "BayerRG8")
    assert [n for n in PROCESSING if n in camera.settings()] == [
        "pgrDefectPixelCorrectionEnable"
    ]


def test_frames_record_the_processing_they_went_through(cm3_rgb):
    camera, _ = cm3_rgb
    recorded = {
        k: v for k, v in camera.capture_frame().metadata.items() if k in PROCESSING
    }
    # Values are recorded only while their switch is on.
    assert recorded == {
        "GammaEnabled": False,
        "SharpnessEnabled": True,
        "SharpnessAuto": "Continuous",
        "Sharpness": 1449,
        "HueEnabled": False,
        "SaturationEnabled": True,
        "Saturation": 100.0,
        "LUTEnable": False,
        "pgrDefectPixelCorrectionEnable": False,
    }
    camera.set_setting("GammaEnabled", True)
    assert camera.capture_frame().metadata["Gamma"] == 1.0


def test_frames_read_a_value_auto_keeps_choosing_every_time(cm3_rgb):
    camera, fake = cm3_rgb
    camera.capture_frame()
    fake.nodes["Sharpness"].value = 1100  # the camera's auto picked again
    fake.nodes["Saturation"].value = 150.0  # not auto: read once per write
    metadata = camera.capture_frame().metadata
    assert (metadata["Sharpness"], metadata["Saturation"]) == (1100, 100.0)


def test_frames_follow_an_auto_that_switched_itself_off(cm3_rgb):
    camera, fake = cm3_rgb
    camera.set_setting("SharpnessAuto", "Once")
    assert camera.capture_frame().metadata["SharpnessAuto"] == "Once"
    fake.nodes["SharpnessAuto"].value = "Off"  # Once, done
    assert camera.capture_frame().metadata["SharpnessAuto"] == "Off"


@pytest.mark.parametrize("switch", ["GammaEnabled", "LUTEnable"])
def test_the_black_level_is_unknown_while_levels_are_remapped(switch):
    fake = cm3_31s4c(black_level=True, auto=False)
    with GenICamCamera(fake.serial, FakeBackend([fake])) as camera:
        camera.set_setting(PIXEL_FORMAT, "Mono8")
        assert camera.capture_frame().metadata["black_level"] == 15
        camera.set_setting(switch, True)
        assert camera.capture_frame().metadata["black_level"] is None
        camera.start_preview()
        assert camera.preview_frame().black_level is None
        camera.stop_preview()
        camera.set_setting(switch, False)
        assert camera.capture_frame().metadata["black_level"] == 15


def test_a_camera_without_sharpening_offers_no_such_setting(camera):
    assert "SharpnessEnabled" not in camera.settings()


def test_min_size_decimates_no_further_than_it_keeps(roi_camera, roi_fake):
    # A cap of 880 halves the decimated image again, to 612; a floor keeps 1224.
    geometry = roi_camera.start_preview(min_size=880)
    assert roi_fake.get("DecimationVertical") == 2
    assert (geometry.width, geometry.height) == (1224, 1024)
    capped = roi_camera.start_preview(max_size=880)
    assert (capped.width, capped.height) == (612, 512)


@pytest.mark.parametrize(
    ("model", "pixel_format", "full"),
    [
        # The CM3 saturates at 12-bit 4094, at the top of Mono16 (spinnaker.md).
        ("Chameleon3 CM3-U3-50S5M", "Mono16", 65504),
        ("Chameleon3 CM3-U3-50S5M", "Mono8", 255),
        ("Chameleon3 CM3-U3-31S4C", "Mono16", 65504),
        ("U3-36P0XCP-M", "Mono16", 65535),
        ("U3-36P0XCP-M", "Mono10g40IDS", 1023),
    ],
)
def test_frames_say_what_a_saturated_pixel_reads(model, pixel_format, full):
    fake = FakeCamera(MONO, model, formats=("Mono8", "Mono16", "Mono10g40IDS"))
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        camera.set_setting(PIXEL_FORMAT, pixel_format)
        capture = camera.capture_frame()
        assert capture.metadata["full_scale"] == full
        camera.start_preview()
        preview = camera.preview_frame()
        assert preview.full_scale == full
        assert preview.bit_depth == capture.metadata["bit_depth"]


CM3_MODEL = "Chameleon3 CM3-U3-50S5M"
IDS_MODEL = "U3-36PxXCP-M"


@pytest.mark.parametrize(
    ("model", "pixel_format", "node", "level"),
    [
        # A percentage of the format's range, in 12-bit codes (spinnaker.md).
        (CM3_MODEL, "Mono16", 5.859375, 3840),
        (CM3_MODEL, "BayerRG16", 5.859375, 3840),
        (CM3_MODEL, "Mono12p", 5.859375, 240),
        (CM3_MODEL, "Mono12Packed", 5.859375, 240),
        (CM3_MODEL, "Mono8", 5.859375, 15),
        (CM3_MODEL, "RGB8", 5.859375, 15),
        (CM3_MODEL, "Mono16", 12.4755859375, 8176),
        (CM3_MODEL, "Mono8", 383 / 4096 * 100, 23),  # 8-bit truncates
        (CM3_MODEL, "YCbCr8_CbYCr", 5.859375, 29),  # luma: 16 + 219 × fraction
        ("Chameleon3 CM3-U3-31S4C", "YCbCr422_8_CbYCrY", 5.859375, 29),
        (CM3_MODEL, "Mono16", 0.0, 0),
        # Counts of the current format, rounded down (ids-u3-36p0xcp.md).
        (IDS_MODEL, "Mono8", 63.75, 63),
        (IDS_MODEL, "Mono10g40IDS", 511.5, 511),
    ],
)
def test_a_known_models_black_level_follows_its_rule(model, pixel_format, node, level):
    assert _genicam.black_level(pixel_format, model, node) == level


def test_an_unmeasured_models_black_level_is_unknown():
    assert _genicam.black_level("Mono16", "Blackfly S BFS-U3-51S5M", 5.0) is None


def black_level_frames(fake, pixel_format):
    with GenICamCamera(fake.serial, FakeBackend([fake])) as camera:
        camera.set_setting(PIXEL_FORMAT, pixel_format)
        capture = camera.capture_frame()
        camera.start_preview()
        preview = camera.preview_frame()
    return capture, preview


@pytest.mark.parametrize(
    ("fake", "pixel_format", "level"),
    [
        (
            cm3_50s5m(black_level=True, auto=False, scene=0.0, chunks=False),
            "Mono16",
            3840,
        ),
        (cm3_50s5m(black_level=True, auto=False, scene=0.0, chunks=False), "Mono8", 15),
        (ids_u3_36p(black_level=True, scene=0.0), "Mono10g40IDS", 0),
    ],
)
def test_frames_report_the_black_level_from_the_node(fake, pixel_format, level):
    capture, preview = black_level_frames(fake, pixel_format)
    assert capture.metadata["black_level"] == level
    assert capture.metadata["black_level_source"] == "node"
    assert int(np.median(capture.pixels)) == level
    assert (preview.black_level, preview.black_level_source) == (level, "node")


@pytest.mark.parametrize(
    "fake",
    [
        # A known model without the node, and an unmeasured one with it.
        cm3_50s5m(auto=False),
        FakeCamera(MONO, "Blackfly S BFS-U3-51S5M", black_level="percent"),
    ],
)
def test_frames_say_when_the_black_level_is_unknown(fake):
    capture, preview = black_level_frames(fake, "Mono8")
    assert capture.metadata["black_level"] is None
    assert capture.metadata["black_level_source"] is None
    assert (preview.black_level, preview.black_level_source) == (None, None)


def test_max_size_decimates_and_strides_the_rest(roi_camera, roi_fake):
    geometry = roi_camera.start_preview(max_size=400)
    assert roi_fake.get("DecimationVertical") == 2
    assert geometry_of(roi_fake) == (0, 0, 1224, 1024)
    # 1,224 decimated pixels, then every 4th on the host.
    assert (geometry.width, geometry.height) == (306, 256)
    assert roi_camera.preview_frame().pixels.shape == (256, 306)


def test_max_size_above_half_the_region_leaves_decimation_off(roi_camera, roi_fake):
    geometry = roi_camera.start_preview(max_size=2000)
    assert roi_fake.get("DecimationVertical") == 1
    assert (geometry.width, geometry.height) == (1224, 1024)


def test_a_decimated_region_is_placed_in_decimated_pixels(roi_camera, roi_fake):
    geometry = roi_camera.start_preview(PreviewRegion(0.5, 0.5, 0.5, 0.5), max_size=612)
    assert roi_fake.get("DecimationVertical") == 2
    # Slid back from the far edge to make room for the offset increment.
    assert geometry_of(roi_fake)[:2] == (608, 510)
    assert geometry.region == PreviewRegion(0.5, 0.5, 0.5, 0.5)
    assert (geometry.width, geometry.height) == (612, 512)


def test_stopping_restores_the_capture_geometry(roi_camera, roi_fake):
    roi_camera.start_preview(QUARTER, max_size=100)
    roi_camera.stop_preview()
    assert roi_fake.get("DecimationVertical") == 1
    assert geometry_of(roi_fake) == (0, 0, 2448, 2048)
    assert roi_camera.capture_frame().pixels.shape == (2048, 2448)


def test_closing_restores_the_capture_geometry(roi_fake):
    with GenICamCamera(MONO, FakeBackend([roi_fake])) as camera:
        camera.start_preview(QUARTER, max_size=100)
    assert roi_fake.get("DecimationVertical") == 1
    assert geometry_of(roi_fake) == (0, 0, 2448, 2048)


def test_a_failed_geometry_write_ends_preview_and_restores(roi_camera, roi_fake):
    roi_fake.failures["write OffsetX"] = FakeCameraError("io", "refused")
    with pytest.raises(DeviceError, match="OffsetX"):
        roi_camera.start_preview(QUARTER)
    assert roi_camera.preview is None
    del roi_fake.failures["write OffsetX"]
    roi_camera.start_preview()
    roi_camera.stop_preview()
    assert geometry_of(roi_fake) == (0, 0, 2448, 2048)
    assert roi_camera.capture_frame().pixels.shape == (2048, 2448)


def test_a_capture_after_a_failed_stop_restores_the_geometry(roi_camera, roi_fake):
    roi_camera.start_preview(QUARTER, max_size=100)
    roi_fake.failures["write OffsetX"] = FakeCameraError("io", "refused")
    with pytest.raises(DeviceError, match="OffsetX"):
        roi_camera.stop_preview()
    del roi_fake.failures["write OffsetX"]
    assert roi_camera.capture_frame().pixels.shape == (2048, 2448)
    assert roi_fake.get("DecimationVertical") == 1


def test_size_settings_report_captures_during_an_roi_preview(roi_camera):
    roi_camera.start_preview(QUARTER, max_size=100)
    assert roi_camera.setting(WIDTH).value == 2448
    assert roi_camera.setting(HEIGHT).value == 2048


def test_open_puts_a_leftover_roi_back_on_the_whole_image(roi_fake):
    # As a preview cut short by a crash leaves it: cameras keep their ROI.
    roi_fake.opened = True
    roi_fake.write("DecimationVertical", 2)
    roi_fake.write("Width", 400)
    roi_fake.write("OffsetX", 200)
    roi_fake.opened = False
    with GenICamCamera(MONO, FakeBackend([roi_fake])) as camera:
        assert camera.capture_frame().pixels.shape == (2048, 2448)
    assert roi_fake.get("DecimationVertical") == 1


def test_frames_from_before_a_move_are_not_shown_as_the_new_region(
    roi_camera, roi_fake
):
    roi_camera.start_preview(QUARTER)
    roi_camera.preview_frame()
    before_move = roi_fake.device_time_ns() - 50_000_000
    roi_camera.start_preview(PreviewRegion(0.5, 0.5, 0.25, 0.25))
    roi_fake.queue_frames(FrameSpec(timestamp_ns=before_move))
    grabbed = roi_fake.frames_grabbed
    roi_camera.preview_frame()
    # The stale frame is dropped, by time or as already waiting.
    assert roi_fake.frames_grabbed >= grabbed + 1
    assert all(spec.timestamp_ns != before_move for spec in roi_fake.queue)


def test_a_frame_read_out_during_a_live_move_is_dropped(roi_camera, roi_fake):
    # It shows some of the old place and some of the new (the IDS U3-36PxXCP).
    roi_camera.start_preview(QUARTER)
    roi_camera.preview_frame()
    roi_camera.start_preview(PreviewRegion(0.5, 0.5, 0.25, 0.25))
    period_ns = round(1e9 / roi_fake.get("AcquisitionResultingFrameRate"))
    torn = roi_fake.device_time_ns() + period_ns // 2
    roi_fake.queue_frames(FrameSpec(timestamp_ns=torn))
    frame = roi_camera.preview_frame()
    assert all(spec.timestamp_ns != torn for spec in roi_fake.queue)
    floor = roi_camera._preview_floor
    assert frame.timestamp >= floor


def test_a_move_by_restart_drops_no_later_frames():
    fake = FakeCamera(MONO, **CM3, offsets_while_streaming=False)
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        camera.start_preview(QUARTER)
        before = datetime.now(UTC)
        camera.start_preview(PreviewRegion(0.5, 0.5, 0.25, 0.25))
        # A restarted stream has no frame from before: nothing to wait out.
        assert camera._preview_floor - before < timedelta(milliseconds=20)


def test_preview_in_trigger_mode_with_an_roi(roi_camera, roi_fake):
    roi_camera.set_setting(TRIGGER, "Software")
    geometry = roi_camera.start_preview(QUARTER)
    assert roi_camera.preview_frame().pixels.shape == (512, 612)
    assert roi_camera.start_preview(PreviewRegion(0.5, 0.5, 0.25, 0.25)) != geometry
    assert roi_camera.preview_frame().pixels.shape == (512, 612)


def test_pixel_format_can_change_during_an_roi_preview(roi_camera, roi_fake):
    geometry = roi_camera.start_preview(QUARTER)
    roi_camera.set_setting(PIXEL_FORMAT, "Mono16")
    frame = roi_camera.preview_frame()
    assert frame.pixels.dtype == np.uint16
    assert frame.geometry == geometry
    assert geometry_of(roi_fake)[2:] == (616, 514)


def test_a_shrunken_throughput_limit_is_put_back_after_preview():
    fake = FakeCamera(MONO, **CM3, limit_shrinks=True)
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        camera.set_setting(THROUGHPUT_LIMIT, 300.0)
        before = fake.get("DeviceLinkThroughputLimit")
        camera.start_preview(QUARTER, max_size=100)
        assert fake.get("DeviceLinkThroughputLimit") < before
        camera.stop_preview()
        assert fake.get("DeviceLinkThroughputLimit") == before
        # The round trip that resets the maximum leaves the format as it was.
        assert fake.get("PixelFormat") == "Mono8"
        limit = fake.nodes["DeviceLinkThroughputLimit"]
        assert all(
            value <= fake.THROUGHPUT_MAX
            for name, value in fake.writes
            if name == limit.name
        )


def capped_camera(exposure_us, **options):
    """A fake CM3 whose frame rate caps the exposure, set to ``exposure_us``."""
    options = {"rate_caps_exposure": True, **options}
    fake = FakeCamera(MONO, **CM3, auto=False, **options)
    fake._fit_geometry()
    fake.nodes["ExposureTime"].value = exposure_us
    return fake


@pytest.mark.parametrize("request_", [(QUARTER, None), (None, 600)])
def test_a_preview_that_would_shorten_the_exposure_is_cropped_on_the_host(request_):
    fake = capped_camera(20_000.0)
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        geometry = camera.start_preview(*request_)
        # The camera still sends whole frames, at the exposure it had.
        assert geometry_of(fake) == (0, 0, 2448, 2048)
        assert fake.get("DecimationVertical") == 1
        assert fake.get("ExposureTime") == 20_000.0
        frame = camera.preview_frame()
        assert frame.pixels.shape == (geometry.height, geometry.width)
        camera.stop_preview()
        assert fake.get("ExposureTime") == 20_000.0


def test_a_preview_keeps_an_exposure_the_smaller_image_still_allows():
    fake = capped_camera(2_000.0)
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        camera.start_preview(QUARTER)
        assert geometry_of(fake)[2:] == (616, 514)
        assert fake.get("ExposureTime") == 2_000.0


def test_a_shorter_exposure_lets_preview_crop_in_the_camera_again(caplog):
    fake = capped_camera(20_000.0)
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        with caplog.at_level(logging.INFO):
            camera.start_preview(QUARTER)
        assert "cropping whole frames instead" in caplog.text
        camera.set_setting(EXPOSURE_TIME, 0.002)
        camera.start_preview(QUARTER)
        assert geometry_of(fake)[2:] == (616, 514)


@pytest.mark.parametrize("request_", [(QUARTER, None), (None, 600)])
def test_an_unverified_cameras_automatic_rate_is_left_to_it(request_):
    # Speeding up for the smaller image would cut the exposure, so the camera
    # keeps sending whole frames, cropped on the host.
    fake = capped_camera(20_000.0, rate_auto=True)
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        assert FRAME_RATE not in camera.settings()
        camera.start_preview(*request_)
        assert geometry_of(fake) == (0, 0, 2448, 2048)
        assert fake.get("ExposureTime") == 20_000.0
        assert not [name for name, _ in fake.writes if "FrameRate" in name]


def cm3_camera(exposure_s):
    """An open fake CM3-U3-50S5M with its measured timing, at ``exposure_s``."""
    fake = cm3_50s5m(
        MONO,
        timing=CM3_50S5M_TIMING,
        auto=False,
        formats=("Mono16",),
        **CM3,
    )
    camera = GenICamCamera(MONO, FakeBackend([fake]))
    camera.open()
    camera.set_setting(EXPOSURE_TIME, exposure_s)
    return camera, fake


@pytest.mark.parametrize("request_", [(QUARTER, None), (None, 600)])
def test_a_cm3_preview_fits_the_rate_and_keeps_the_exposure(request_):
    camera, fake = cm3_camera(0.04)
    with camera:
        camera.start_preview(*request_)
        # The camera sends the smaller image, as fast as 40 ms allows.
        assert geometry_of(fake) != (0, 0, 2448, 2048)
        assert fake.get("ExposureTime") == pytest.approx(40_000.0)
        assert fake.get("AcquisitionFrameRateAuto") == "Off"
        assert 1 / fake.get("AcquisitionFrameRate") == pytest.approx(0.0402, rel=0.01)
        camera.stop_preview()
        assert geometry_of(fake) == (0, 0, 2448, 2048)
        assert fake.get("ExposureTime") == pytest.approx(40_000.0)


def test_a_frame_rate_already_set_by_hand_is_left_alone():
    fake = capped_camera(20_000.0, rate_auto=True)
    fake.nodes["AcquisitionFrameRateAuto"].value = "Off"
    fake.nodes["AcquisitionFrameRate"].value = 20.0
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        camera.start_preview(QUARTER)
        camera.stop_preview()
        assert not [name for name, _ in fake.writes if "FrameRate" in name]
        assert fake.get("AcquisitionFrameRate") == 20.0


def test_a_whole_sensor_preview_does_not_touch_the_frame_rate():
    fake = capped_camera(20_000.0, rate_auto=True)
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        camera.start_preview()
        camera.stop_preview()
        assert not [name for name, _ in fake.writes if "FrameRate" in name]


def test_auto_exposure_is_left_to_the_camera_during_preview():
    fake = FakeCamera(MONO, **CM3, auto=True, rate_caps_exposure=True)
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        camera.start_preview(QUARTER)
        assert geometry_of(fake)[2:] == (616, 514)


def test_a_limit_set_during_preview_survives_stopping():
    fake = FakeCamera(MONO, **CM3, limit_shrinks=True)
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        camera.set_setting(THROUGHPUT_LIMIT, 300.0)
        camera.start_preview(QUARTER)
        camera.set_setting(THROUGHPUT_LIMIT, 20.0)
        camera.stop_preview()
        assert camera.setting(THROUGHPUT_LIMIT).value == pytest.approx(20.0, abs=0.01)


def test_a_limit_that_cannot_be_restored_is_logged_not_raised(caplog):
    fake = FakeCamera(MONO, **CM3, limit_shrinks=True)
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        camera.set_setting(THROUGHPUT_LIMIT, 300.0)
        camera.start_preview(QUARTER, max_size=100)
        name = "write DeviceLinkThroughputLimit"
        fake.failures[name] = FakeCameraError("io", "refused")
        with caplog.at_level(logging.WARNING):
            camera.stop_preview()
        assert "throughput limit not restored" in caplog.text
        assert geometry_of(fake) == (0, 0, 2448, 2048)
        del fake.failures[name]


def test_a_camera_without_a_writable_roi_says_why_it_crops_on_the_host(caplog):
    with (
        caplog.at_level(logging.INFO),
        GenICamCamera(MONO, FakeBackend([FakeCamera(MONO)])),
    ):
        pass
    assert "previews will crop on the host" in caplog.text
    assert "OffsetX" in caplog.text


def test_a_camera_without_decimation_strides_on_the_host():
    fake = FakeCamera(MONO, width=2448, height=2048, roi=True)
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        geometry = camera.start_preview(max_size=400)
        assert (geometry.width, geometry.height) == (350, 293)
        assert geometry_of(fake) == (0, 0, 2448, 2048)


def test_ids_increments_are_read_from_the_camera():
    fake = FakeCamera(
        MONO, width=4200, height=2160, roi=True, size_inc=(12, 2), offset_inc=(8, 2)
    )
    with GenICamCamera(MONO, FakeBackend([fake])) as camera:
        geometry = camera.start_preview(QUARTER)
        x, y, width, height = geometry_of(fake)
        assert (x % 8, y % 2, width % 12, height % 2) == (0, 0, 0, 0)
        assert geometry.region == QUARTER


# --- Throughput limit ---------------------------------------------------------


def test_throughput_limit_is_in_megabytes_per_second(camera, fake):
    limit = camera.setting(THROUGHPUT_LIMIT)
    assert limit.value == fake.THROUGHPUT_MAX / MB
    assert limit.minimum == fake.THROUGHPUT_MIN / MB
    assert limit.maximum == fake.THROUGHPUT_MAX / MB
    assert limit.step == fake.THROUGHPUT_INC / MB
    assert limit.unit == "MB/s"
    assert not limit.read_only


def test_throughput_limit_is_written_in_bytes_per_second(camera, fake):
    camera.set_setting(THROUGHPUT_LIMIT, 80)
    assert fake.get("DeviceLinkThroughputLimit") == 80 * MB
    assert camera.setting(THROUGHPUT_LIMIT).value == 80.0


def test_throughput_limit_snaps_to_the_nodes_increment(camera, fake):
    # 80.0041 MB/s is 4100 B/s past 80 MB/s; the nearest step of 8000 B/s is up.
    camera.set_setting(THROUGHPUT_LIMIT, 80.0041)
    assert fake.get("DeviceLinkThroughputLimit") == 80 * MB + 8_000


def test_throughput_limit_outside_its_range_raises(camera, fake):
    with pytest.raises(ValueError):
        camera.set_setting(THROUGHPUT_LIMIT, fake.THROUGHPUT_MAX / MB + 1)
    with pytest.raises(ValueError):
        camera.set_setting(THROUGHPUT_LIMIT, 1.0)


def test_open_leaves_the_throughput_limit_alone(backend, fake):
    fake.set("DeviceLinkThroughputLimit", 123 * MB)
    with GenICamCamera(MONO, backend) as camera:
        assert camera.setting(THROUGHPUT_LIMIT).value == 123.0
    assert fake.get("DeviceLinkThroughputLimit") == 123 * MB


def test_throughput_limit_mode_off_reads_as_none_and_writing_turns_it_on():
    backend = only(throughput_mode=True)
    fake = backend.cameras[0]
    with GenICamCamera(MONO, backend) as camera:
        assert camera.setting(THROUGHPUT_LIMIT).value is None
        camera.set_setting(THROUGHPUT_LIMIT, 80)
        assert fake.get("DeviceLinkThroughputLimitMode") == "On"
        assert camera.setting(THROUGHPUT_LIMIT).value == 80.0


def test_throughput_limit_pauses_acquisition_if_it_must():
    backend = only(throughput_while_streaming=False)
    fake = backend.cameras[0]
    with GenICamCamera(MONO, backend) as camera:
        camera.set_setting(THROUGHPUT_LIMIT, 80)
        assert fake.get("DeviceLinkThroughputLimit") == 80 * MB
        assert fake.streaming
        camera.capture_frame()


def test_current_throughput_and_frame_rate_are_read_only(camera, fake):
    current = camera.setting("current_throughput")
    rate = camera.setting("resulting_frame_rate")
    assert (current.unit, rate.unit) == ("MB/s", "Hz")
    assert current.read_only and rate.read_only
    assert rate.value == pytest.approx(fake.MAX_FRAME_RATE)
    with pytest.raises(ValueError, match="read-only"):
        camera.set_setting("resulting_frame_rate", 10.0)


def test_link_speed_is_read_only_in_mb_per_second(camera, fake):
    speed = camera.setting("link_speed")
    assert (speed.value, speed.unit) == (fake.LINK_SPEED / MB, "MB/s")
    assert speed.read_only
    with pytest.raises(ValueError, match="read-only"):
        camera.set_setting("link_speed", 60.0)


@pytest.mark.parametrize(
    ("entry", "mb_per_s"),
    [("SuperSpeed", 625.0), ("HighSpeed", 60.0), ("FullSpeed", 1.5)],
)
def test_link_speed_falls_back_to_the_usb_speed_name(entry, mb_per_s):
    # The CM3-U3-50S5M has U3VCurrentSpeed but no DeviceLinkSpeed (usb3-vision.md).
    backend = only(without=["DeviceLinkSpeed"], usb_speed=entry)
    with GenICamCamera(MONO, backend) as camera:
        assert camera.setting("link_speed").value == mb_per_s


def test_an_unknown_usb_speed_name_is_left_out():
    backend = only(without=["DeviceLinkSpeed"], usb_speed="WarpSpeed")
    with GenICamCamera(MONO, backend) as camera:
        assert "link_speed" not in camera.settings()


# --- Diagnostics --------------------------------------------------------------


def test_diagnostics_hold_the_cameras_link_counters(camera, fake):
    fake.set("TransmitFailureCount", 2)
    fake.set("USB3LinkRecoveryCount", 7)
    assert camera.diagnostics() == {"transmit_failures": 2, "link_recoveries": 7}


def test_diagnostics_leave_out_what_the_camera_lacks():
    backend = only(without=["TransmitFailureCount", "USB3LinkRecoveryCount"])
    with GenICamCamera(MONO, backend) as camera:
        assert camera.diagnostics() == {}


def test_diagnostics_include_the_backends_stream_counters(camera, backend):
    connection(backend).stream_counters_now = {"frames_delivered": 3}
    assert camera.diagnostics()["frames_delivered"] == 3


def test_a_counter_that_cant_be_read_is_left_out(camera, fake):
    fake.failures["read TransmitFailureCount"] = FakeCameraError("access", "nope")
    assert set(camera.diagnostics()) == {"link_recoveries"}


def test_diagnostics_need_an_open_camera(backend):
    with pytest.raises(NotConnected):
        GenICamCamera(MONO, backend).diagnostics()


# --- Stalled stream -----------------------------------------------------------


def test_a_camera_that_stops_sending_raises_stream_stalled(camera, fake, backend):
    camera.capture_frame()
    fake.sending = False
    fake.set("USB3LinkRecoveryCount", 3)
    connection(backend).stream_counters_now = {"frames_started": 40}
    with pytest.raises(StreamStalled, match="stopped sending") as info:
        camera.capture_frame()
    assert isinstance(info.value, DeviceTimeout)
    assert info.value.counters == {
        "frames_started": 40,
        "transmit_failures": 0,
        "link_recoveries": 3,
    }
    assert "link_recoveries 3" in str(info.value)
    assert info.value.__context__ is None


def test_a_camera_that_never_sent_a_frame_has_stalled_too(camera, fake):
    fake.sending = False
    with pytest.raises(StreamStalled, match=r"\(another program"):
        camera.capture_frame()


def test_no_frame_since_a_limit_write_is_a_timeout_that_says_so(camera, fake):
    # A CM3 sends nothing for about 37 frame periods after its limit goes to the
    # minimum, then carries on (2026-12-03), so it hasn't stalled.
    camera.capture_frame()
    camera.set_setting(THROUGHPUT_LIMIT, camera.setting(THROUGHPUT_LIMIT).minimum)
    fake.sending = False
    with pytest.raises(DeviceTimeout, match="throughput limit") as info:
        camera.capture_frame(timeout=0.05)
    assert not isinstance(info.value, StreamStalled)
    fake.sending = True
    camera.capture_frame()
    fake.sending = False
    with pytest.raises(StreamStalled):
        camera.capture_frame(timeout=0.05)


def test_the_frame_in_flight_at_a_limit_write_doesnt_answer_it(camera, fake):
    # A CM3 still sends the frame it was exposing, then goes quiet (2026-12-04).
    camera.capture_frame()
    before_write = fake.device_time_ns()
    camera.set_setting(THROUGHPUT_LIMIT, camera.setting(THROUGHPUT_LIMIT).minimum)
    fake.queue_frames(FrameSpec(before_write))
    camera.capture_frame()
    fake.sending = False
    with pytest.raises(DeviceTimeout, match="throughput limit") as info:
        camera.capture_frame(timeout=0.05)
    assert not isinstance(info.value, StreamStalled)
    fake.sending = True
    camera.capture_frame()
    fake.sending = False
    with pytest.raises(StreamStalled):
        camera.capture_frame(timeout=0.05)


def test_a_capture_that_saw_frames_hasnt_stalled(camera, fake):
    fake.queue_frames(*(stale(fake) for _ in range(100_000)))
    with pytest.raises(DeviceTimeout) as info:
        camera.capture_frame(not_before=datetime.now(UTC), timeout=0.05)
    assert not isinstance(info.value, StreamStalled)


def test_a_timeout_within_one_exposure_isnt_a_stall(camera, fake):
    camera.set_setting("ExposureAuto", "Off")
    camera.set_setting(EXPOSURE_TIME, 0.1)
    fake.sending = False
    with pytest.raises(DeviceTimeout) as info:
        camera.capture_frame(timeout=0.05)
    assert not isinstance(info.value, StreamStalled)


def test_a_stall_keeps_its_counters_through_pickling():
    error = StreamStalled("stopped", {"link_recoveries": 3})
    copy = pickle.loads(pickle.dumps(error))
    assert (str(copy), copy.counters) == ("stopped", {"link_recoveries": 3})


def test_a_stall_still_raises_if_its_counters_cant_be_read(
    camera, fake, backend, monkeypatch
):
    fake.sending = False

    def unreadable():
        raise DeviceError("gone")

    monkeypatch.setattr(connection(backend), "stream_counters", unreadable)
    with pytest.raises(StreamStalled) as info:
        camera.capture_frame()
    # The camera's own counters still come through.
    assert info.value.counters == {"transmit_failures": 0, "link_recoveries": 0}


def test_restarting_acquisition_brings_frames_back(camera, fake, caplog):
    fake.sending = False
    with pytest.raises(StreamStalled):
        camera.capture_frame()
    caplog.set_level("INFO")
    camera.restart_acquisition()
    assert camera.capture_frame().pixels.shape == (6, 8)
    assert "restarted acquisition" in caplog.text
    assert "link_recoveries" in caplog.text


def test_restarting_acquisition_in_software_trigger_mode_keeps_it(camera, fake):
    camera.set_setting(TRIGGER, "Software")
    camera.restart_acquisition()
    assert camera.setting(TRIGGER).value == "Software"
    before = fake.trigger_calls
    camera.capture_frame()
    assert fake.trigger_calls > before


def test_restarting_acquisition_needs_an_open_camera(backend):
    with pytest.raises(NotConnected):
        GenICamCamera(MONO, backend).restart_acquisition()


@pytest.mark.parametrize("entry", ["HighSpeed", "FullSpeed"])
def test_a_camera_linked_below_usb_3_warns_at_open(entry, caplog):
    backend = only(usb_speed=entry)
    with GenICamCamera(MONO, backend):
        pass
    assert f"linked at {entry}" in caplog.text
    assert "USB 3" in caplog.text


def test_a_camera_linked_at_usb_3_doesnt_warn(caplog):
    with GenICamCamera(MONO, only(usb_speed="SuperSpeed")):
        pass
    assert "linked at" not in caplog.text


# --- Software trigger ---------------------------------------------------------


@pytest.fixture
def triggered(camera, fake, backend):
    camera.set_setting(TRIGGER, "Software")
    # Leave out the frame and trigger used to prime the camera.
    fake.trigger_calls = 0
    fake.frames_grabbed = 0
    connection(backend).grab_timeouts.clear()
    return camera


def test_trigger_is_off_after_open(camera):
    setting = camera.setting(TRIGGER)
    assert setting.value == "Off"
    assert setting.choices == ("Off", "Software")


def test_software_trigger_sets_the_trigger_nodes(triggered, fake):
    assert fake.get("TriggerMode") == "On"
    assert fake.get("TriggerSource") == "Software"
    assert fake.get("TriggerSelector") == "FrameStart"
    assert fake.streaming
    assert triggered.setting(TRIGGER).value == "Software"


def test_a_trigger_left_on_a_hardware_line_reads_none(camera, fake):
    fake.set("TriggerSource", "Line0")
    fake.set("TriggerMode", "On")
    assert camera.setting(TRIGGER).value is None


def test_software_trigger_moves_the_selector_to_frame_start(camera, fake):
    fake.set("TriggerSelector", "AcquisitionStart")
    camera.set_setting(TRIGGER, "Software")
    assert fake.get("TriggerSelector") == "FrameStart"


def test_trigger_off_free_runs_again(triggered, fake):
    triggered.set_setting(TRIGGER, "Off")
    assert fake.get("TriggerMode") == "Off"
    triggered.capture_frame()
    assert fake.trigger_calls == 0


def test_reopening_turns_the_trigger_off(backend, fake):
    with GenICamCamera(MONO, backend) as camera:
        camera.set_setting(TRIGGER, "Software")
    fake.trigger_calls = 0
    with GenICamCamera(MONO, backend) as camera:
        assert camera.setting(TRIGGER).value == "Off"
        camera.capture_frame()
    assert fake.trigger_calls == 0


def test_a_triggered_capture_fires_once_and_returns_that_frame(triggered, fake):
    request = datetime.now(UTC)
    frame = triggered.capture_frame(not_before=request)
    assert fake.trigger_calls == 1
    assert frame.timestamp >= request
    assert frame.metadata["retries"] == 0


def test_frames_waiting_before_a_trigger_are_discarded(triggered, fake):
    fake.queue_frames(stale(fake), stale(fake, 0.5))
    frame = triggered.capture_frame()
    assert fake.frames_grabbed == 3
    assert frame.metadata["frame_id"] == 3
    assert frame.metadata["stale_frames"] == 0
    assert fake.held == []


def test_a_stale_frame_arriving_after_the_trigger_is_not_returned(
    triggered, fake, monkeypatch
):
    # E.g. a frame from an earlier, timed-out capture, still in flight.
    discard = GenICamCamera._discard_waiting_frames
    monkeypatch.setattr(
        GenICamCamera,
        "_discard_waiting_frames",
        lambda self: (discard(self), fake.queue_frames(stale(fake))),
    )
    request = datetime.now(UTC)
    frame = triggered.capture_frame()
    assert frame.timestamp >= request
    assert frame.metadata["stale_frames"] == 1


def test_an_incomplete_triggered_frame_is_triggered_again(triggered, fake):
    fake.queue_frames(FrameSpec(status=BufferStatus.INCOMPLETE))
    frame = triggered.capture_frame()
    assert frame.metadata["incomplete_frames"] == 1
    assert fake.trigger_calls == 2
    assert fake.held == []


def test_trigger_then_capture_collects_without_firing_again(triggered, fake):
    triggered.trigger()
    triggered.capture_frame()
    assert fake.trigger_calls == 1


def test_a_trigger_fired_before_not_before_is_fired_again(triggered, fake):
    triggered.trigger()
    later = datetime.now(UTC) + timedelta(seconds=0.02)
    frame = triggered.capture_frame(not_before=later, timeout=1.0)
    assert fake.trigger_calls == 2
    assert frame.timestamp >= later


def test_a_trigger_in_the_same_clock_tick_as_not_before_counts(
    triggered, fake, monkeypatch
):
    # Windows' clock on Python 3.12 ticks every 15.6 ms, so not_before and the
    # trigger can read the same tick, with not_before rounded just after it.
    tick = time.time()
    monkeypatch.setattr(fake, "clock", lambda: tick)
    monkeypatch.setattr(_genicam, "host_time", lambda: tick)
    triggered.trigger()
    triggered.capture_frame(
        not_before=datetime.fromtimestamp(tick, UTC) + timedelta(microseconds=1)
    )
    assert fake.trigger_calls == 1


class WindowsClock:
    """Python 3.12's wall clock on Windows: it ticks every 15.6 ms, while
    perf_counter keeps fine time. Each read moves fine time on 1 µs."""

    TICK = 0.015625

    def __init__(self, start=1_000_000.0):
        self.true = start

    def fine(self):
        self.true += 1e-6
        return self.true - 999_000.0

    def wall(self):
        self.true += 1e-6
        return math.floor(self.true / self.TICK) * self.TICK


def test_the_host_clock_is_finer_than_a_coarse_wall_clock():
    clock = WindowsClock()
    host = _genicam._HostClock(coarse=True, wall=clock.wall, fine=clock.fine)
    for step in (0.0, 0.003, 0.0071, 0.012):
        clock.true += step
        assert host.now() == pytest.approx(clock.true, abs=1e-5)


def test_on_a_fine_wall_clock_the_host_clock_is_the_wall_clock():
    clock = WindowsClock()
    host = _genicam._HostClock(coarse=False, wall=lambda: 42.0, fine=clock.fine)
    assert host.now() == 42.0


def test_a_wall_clock_that_never_ticks_falls_back_without_hanging():
    clock = WindowsClock()
    host = _genicam._HostClock(coarse=True, wall=lambda: 5.0, fine=clock.fine)
    assert host.now() == 5.0


def test_the_timestamp_offset_uses_the_host_clock(monkeypatch, backend):
    # A coarse wall clock would throw the latched offset off by up to a tick.
    monkeypatch.setattr(_genicam, "host_time", lambda: 1234.5)
    fake = backend.cameras[0]
    with GenICamCamera(MONO, backend) as camera:
        expected = 1234.5 - fake.device_time_ns() / 1e9
        assert camera.timestamp_offset == pytest.approx(expected, abs=0.01)


def test_trigger_outside_software_trigger_mode_raises(camera):
    with pytest.raises(DeviceError, match="software-trigger"):
        camera.trigger()


def test_an_unanswered_trigger_times_out(triggered, fake):
    fake.respond_to_triggers = False
    with pytest.raises(DeviceTimeout):
        triggered.capture_frame(timeout=0.05)
    assert fake.held == []


def test_a_missed_trigger_is_fired_again(triggered, fake, backend):
    fake.ignore_triggers = 1
    frame = triggered.capture_frame(timeout=5.0)
    assert fake.trigger_calls == 2
    assert frame.metadata["retriggers"] == 1
    # Each wait is the exposure plus a few trigger turnarounds, not the timeout.
    exposure = triggered.setting(EXPOSURE_TIME).value
    turnaround = triggered._trigger_turnaround
    wait = exposure + _genicam._RETRIGGER_TURNAROUNDS * turnaround
    assert connection(backend).grab_timeouts[-2:] == [pytest.approx(wait)] * 2


def test_switching_to_software_trigger_fires_until_the_camera_answers(camera, fake):
    fake.ignore_triggers = 2
    camera.set_setting(TRIGGER, "Software")
    assert fake.trigger_calls == 3
    assert fake.held == []
    frame = camera.capture_frame(timeout=5.0)
    assert frame.metadata["retriggers"] == 0


def test_a_camera_that_never_answers_a_trigger_fails_the_switch(camera, fake):
    fake.respond_to_triggers = False
    camera.capture_timeout = 0.05
    with pytest.raises(DeviceTimeout, match="answered none"):
        camera.set_setting(TRIGGER, "Software")


def test_a_pause_in_trigger_mode_primes_the_trigger_again(triggered, fake):
    fake.ignore_triggers = 1
    triggered.set_setting(PIXEL_FORMAT, "Mono16")
    assert fake.trigger_calls == 2
    assert triggered.capture_frame(timeout=5.0).metadata["retriggers"] == 0


def test_preview_in_software_trigger_mode_fires_a_trigger(triggered, fake):
    triggered.start_preview()
    triggered.preview_frame()
    assert fake.trigger_calls == 1


# --- Contracts ----------------------------------------------------------------


class TestGenICamCameraContract(FrameCameraContract):
    camera_options: ClassVar[dict[str, object]] = {}

    @pytest.fixture
    def make_device(self):
        backend = FakeBackend(
            [FakeCamera(MONO, color=True, scene=SCENE, **self.camera_options)]
        )
        return lambda: GenICamCamera(MONO, backend)


class TestGenICamCameraContractManualExposure(TestGenICamCameraContract):
    """The same rules with auto exposure and gain off, so their ranges apply."""

    camera_options: ClassVar[dict[str, object]] = {"auto": False}


class TestGenICamCameraContractThroughputMode(TestGenICamCameraContract):
    """The same rules on a camera whose throughput limit has a mode and only takes
    writes while stopped."""

    camera_options: ClassVar[dict[str, object]] = {
        "throughput_mode": True,
        "throughput_while_streaming": False,
    }


class TestGenICamCameraContractHardwareRoi(TestGenICamCameraContract):
    """The same rules on a camera that previews through its ROI and decimation."""

    camera_options: ClassVar[dict[str, object]] = {
        "width": 320,
        "height": 240,
        "roi": True,
        "decimation": 2,
    }


class TestGenICamCameraContractLockedOffsets(TestGenICamCameraContract):
    """The same rules where even the offsets need acquisition stopped, as
    through IDS peak's GenTL producer."""

    camera_options: ClassVar[dict[str, object]] = {
        "width": 320,
        "height": 240,
        "roi": True,
        "offsets_while_streaming": False,
    }


class TestGenICamCameraContractSoftwareTrigger(TestGenICamCameraContract):
    """The same rules with every capture software-triggered."""

    @pytest.fixture
    def device(self, make_device):
        with make_device() as camera:
            camera.set_setting(TRIGGER, "Software")
            yield camera


# --- Public names -------------------------------------------------------------


def test_the_genicam_names_callers_need_are_public():
    from educelab.devices import cameras

    for name in ("GenICamCamera", "TRIGGER", "THROUGHPUT_LIMIT", "host_time"):
        assert name in cameras.__all__
        assert getattr(cameras, name) is getattr(_genicam, name)


def test_the_cli_reaches_genicam_cameras_through_public_names():
    from educelab.devices import app

    for module in Path(app.__path__[0]).glob("*.py"):
        assert "cameras._genicam" not in module.read_text(), module.name
