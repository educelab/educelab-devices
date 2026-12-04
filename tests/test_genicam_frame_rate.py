"""The GenICam core's timing module: frame_rate, the exposure read-back, and
undoing a write the camera would cut the exposure for (cm3-exposure_20261120),
on fakes with the probe's measured timing."""

import dataclasses
from datetime import UTC, datetime

import pytest

from educelab.devices.cameras import (
    AUTO,
    EXPOSURE_TIME,
    FRAME_RATE,
    THROUGHPUT_LIMIT,
    TRIGGER,
    GenICamCamera,
)
from educelab.devices.errors import CommandRejected
from fakes.genicam import FakeBackend, FakeCamera, FrameSpec, cm3_50s5m, ids_u3_36p
from fakes.timing import CM3_50S5M_TIMING, IDS_U3_36P_TIMING

SERIAL = "20298452"


def cm3_fake(**options):
    options.setdefault("timing", CM3_50S5M_TIMING)
    return cm3_50s5m(SERIAL, auto=False, formats=("Mono16",), **options)


def ids_fake(**options):
    return ids_u3_36p(SERIAL, timing=IDS_U3_36P_TIMING, **options)


def opened(fake):
    camera = GenICamCamera(SERIAL, FakeBackend([fake]))
    camera.open()
    return camera


@pytest.fixture
def cm3():
    fake = cm3_fake()
    with opened(fake) as camera:
        yield camera, fake


@pytest.fixture
def ids():
    fake = ids_fake()
    with opened(fake) as camera:
        yield camera, fake


# --- Opening -----------------------------------------------------------------------


def test_an_automatic_rate_opens_as_auto(cm3):
    camera, _ = cm3
    found = camera.setting(FRAME_RATE)
    assert found.value is AUTO
    assert found.accepts_auto
    assert found.unit == "Hz"


def test_a_rate_left_held_opens_as_auto():
    # AUTO is the library's choice, so what the camera was left in (another
    # program's rate, or the last session's fit) doesn't carry over.
    fake = cm3_fake()
    fake.nodes["AcquisitionFrameRateAuto"].value = "Off"
    fake.nodes["AcquisitionFrameRate"].value = 5.0
    with opened(fake) as camera:
        assert camera.setting(FRAME_RATE).value is AUTO
        assert fake.get("AcquisitionFrameRate") > 15


def test_a_switched_off_rate_opens_as_auto():
    fake = cm3_fake()
    fake.nodes["AcquisitionFrameRateAuto"].value = "Off"
    fake.nodes["AcquisitionFrameRateEnabled"].value = False
    with opened(fake) as camera:
        assert camera.setting(FRAME_RATE).value is AUTO


def test_an_unverified_model_offers_no_frame_rate():
    fake = FakeCamera(SERIAL, "Blackfly S BFS-U3-51S5M", rate_auto=True)
    with opened(fake) as camera:
        assert FRAME_RATE not in camera.settings()


# --- AUTO on the CM3 ---------------------------------------------------------------


def test_auto_runs_as_fast_as_a_short_exposure_allows(cm3):
    camera, fake = cm3
    camera.set_setting(EXPOSURE_TIME, 0.01)
    assert fake.get("AcquisitionFrameRate") == pytest.approx(
        fake.range("AcquisitionFrameRate")[1]
    )


def test_auto_slows_just_enough_for_a_long_exposure(cm3):
    camera, fake = cm3
    camera.set_setting(EXPOSURE_TIME, 0.1)
    assert fake.get("ExposureTime") == pytest.approx(100_000.0)
    assert 1 / fake.get("AcquisitionFrameRate") == pytest.approx(0.1002, rel=0.001)
    camera.set_setting(EXPOSURE_TIME, 0.01)
    assert fake.get("AcquisitionFrameRate") > 15


def test_auto_offers_exposures_past_the_slowest_rate(cm3):
    camera, fake = cm3
    assert camera.setting(EXPOSURE_TIME).maximum == pytest.approx(32.0)
    camera.set_setting(EXPOSURE_TIME, 2.0)
    assert fake.get("ExposureTime") == pytest.approx(2_000_000.0)
    assert fake.get("AcquisitionFrameRateEnabled") is False
    camera.set_setting(EXPOSURE_TIME, 0.01)
    assert fake.get("AcquisitionFrameRateEnabled") is True


def test_a_format_change_keeps_a_long_exposure(cm3):
    # Mono8's automatic rate would cut 40 ms to 27.8 ms.
    fake = cm3_fake()
    fake.nodes["PixelFormat"].entries = ("Mono8", "Mono16")
    with opened(fake) as camera:
        camera.set_setting("pixel_format", "Mono16")
        camera.set_setting(EXPOSURE_TIME, 0.04)
        camera.set_setting("pixel_format", "Mono8")
        assert fake.get("ExposureTime") == pytest.approx(40_000.0)


# --- Auto exposure ----------------------------------------------------------------
# The fake's auto exposure wants 1 s, more than a dim room allows; with the rate off
# its ceiling goes as 1/limit, and halves at 2 x 2 (the rig, 2026-12-04).

LIMIT_MBPS = 80.0
FREE_MS = 487.76  # free-running, 1 x 1, at 80 MB/s


def decimating_fake():
    return cm3_fake(roi=True, decimation=2, decimation_horizontal_follows=True)


def limit_mbps(fake):
    return fake.get("DeviceLinkThroughputLimit") / 1e6


def test_auto_exposure_is_not_capped_by_the_automatic_rate(cm3):
    camera, fake = cm3
    camera.set_setting(THROUGHPUT_LIMIT, LIMIT_MBPS)
    camera.set_setting("ExposureAuto", "Continuous")
    assert fake.get("AcquisitionFrameRateEnabled") is False
    assert fake.get("ExposureTime") == pytest.approx(FREE_MS * 1000, rel=0.03)


@pytest.mark.parametrize("auto_first", [True, False], ids=["before", "during"])
def test_preview_under_auto_exposure_reaches_what_a_capture_does(auto_first):
    # pgs-scan, 2026-12-04: decimated preview held auto exposure to 14.11 ms,
    # then, with the rate off, to 109.28 ms at the limit decimation took.
    fake = decimating_fake()
    with opened(fake) as camera:
        camera.set_setting(THROUGHPUT_LIMIT, LIMIT_MBPS)
        if auto_first:
            camera.set_setting("ExposureAuto", "Continuous")
        camera.start_preview(min_size=4)
        if not auto_first:
            camera.set_setting("ExposureAuto", "Continuous")
        assert fake.get("DecimationVertical") == 2
        camera.preview_frame()
        assert fake.get("ExposureTime") == pytest.approx(FREE_MS * 1000, rel=0.03)
        assert limit_mbps(fake) == pytest.approx(LIMIT_MBPS / 2, rel=0.03)
        camera.stop_preview()
        assert limit_mbps(fake) == pytest.approx(LIMIT_MBPS, rel=0.001)
        assert fake.get("ExposureTime") == pytest.approx(FREE_MS * 1000, rel=0.03)


def test_preview_refits_its_limit_to_a_new_one():
    fake = decimating_fake()
    with opened(fake) as camera:
        camera.set_setting("ExposureAuto", "Continuous")
        camera.start_preview(min_size=4)
        camera.set_setting(THROUGHPUT_LIMIT, LIMIT_MBPS)
        assert limit_mbps(fake) == pytest.approx(LIMIT_MBPS / 2, rel=0.03)
        camera.stop_preview()
        assert limit_mbps(fake) == pytest.approx(LIMIT_MBPS, rel=0.001)


def test_preview_fits_its_limit_to_each_limit_set():
    # The rig, 2026-12-04: a second preview at 180.86 MB/s landed at the first's.
    fake = decimating_fake()
    with opened(fake) as camera:
        camera.set_setting("ExposureAuto", "Continuous")
        for limit in (LIMIT_MBPS, 180.0):
            camera.set_setting(THROUGHPUT_LIMIT, limit)
            free = fake.get("ExposureTime")
            camera.start_preview(min_size=4)
            assert limit_mbps(fake) == pytest.approx(limit / 2, rel=0.03)
            assert fake.get("ExposureTime") == pytest.approx(free, rel=0.03)
            camera.stop_preview()


def test_preview_raises_a_limit_the_camera_set_too_low():
    # The rig, 2026-12-04: decimation took the limit to 37.92 MB/s by itself,
    # so a preview fitted from 180.86 by lowering stayed there.
    timing = dataclasses.replace(CM3_50S5M_TIMING, resize_limit=37.92e6)
    fake = cm3_fake(
        roi=True, decimation=2, decimation_horizontal_follows=True, timing=timing
    )
    with opened(fake) as camera:
        camera.set_setting(THROUGHPUT_LIMIT, 180.0)
        camera.set_setting("ExposureAuto", "Continuous")
        free = fake.get("ExposureTime")
        camera.start_preview(min_size=4)
        assert limit_mbps(fake) == pytest.approx(90.0, rel=0.03)
        assert fake.get("ExposureTime") == pytest.approx(free, rel=0.03)


def test_a_region_under_auto_exposure_fits_the_limit_to_its_width():
    fake = cm3_fake(roi=True, width=32, height=24)
    with opened(fake) as camera:
        camera.set_setting(THROUGHPUT_LIMIT, LIMIT_MBPS)
        camera.set_setting("ExposureAuto", "Continuous")
        free = fake.get("ExposureTime")
        camera.start_preview((0.25, 0.25, 0.5, 0.5))
        width = fake.get("Width")
        assert width < 32
        assert limit_mbps(fake) == pytest.approx(LIMIT_MBPS * width / 32, rel=0.03)
        assert fake.get("ExposureTime") == pytest.approx(free, rel=0.03)


def test_open_lowers_a_limit_the_whole_image_write_raised():
    fake = decimating_fake()
    fake.nodes["AcquisitionFrameRateEnabled"].value = False
    fake.nodes["DeviceLinkThroughputLimit"].value = 80_000_000
    with opened(fake):
        assert limit_mbps(fake) <= LIMIT_MBPS


def test_preview_never_raises_the_limit_past_the_one_set():
    # A manual exposure past the slowest rate has the rate off too.
    fake = decimating_fake()
    with opened(fake) as camera:
        camera.set_setting(THROUGHPUT_LIMIT, LIMIT_MBPS)
        camera.set_setting(EXPOSURE_TIME, 2.0)
        camera.start_preview(min_size=4)
        assert fake.get("DecimationVertical") == 2
        assert limit_mbps(fake) <= LIMIT_MBPS
        assert fake.get("ExposureTime") == pytest.approx(2_000_000.0)


def test_a_held_rate_in_preview_keeps_the_limit_set():
    fake = decimating_fake()
    with opened(fake) as camera:
        camera.set_setting(THROUGHPUT_LIMIT, LIMIT_MBPS)
        camera.set_setting(FRAME_RATE, 5.0)
        camera.set_setting("ExposureAuto", "Continuous")
        camera.start_preview(min_size=4)
        assert limit_mbps(fake) == pytest.approx(LIMIT_MBPS, rel=0.001)
        assert fake.get("ExposureTime") == pytest.approx(199_800.0)


def test_auto_exposure_switched_off_holds_what_it_chose_without_a_cut(cm3):
    camera, fake = cm3
    camera.set_setting(THROUGHPUT_LIMIT, LIMIT_MBPS)
    camera.set_setting("ExposureAuto", "Continuous")
    chose = fake.get("ExposureTime")
    fake.writes.clear()
    camera.set_setting("ExposureAuto", "Off")
    assert camera.setting(EXPOSURE_TIME).value == pytest.approx(chose / 1e6)
    # Switching the rate on would run the fastest rate first and cut it.
    assert ("AcquisitionFrameRateEnabled", True) not in fake.writes
    assert not [w for w in fake.writes if w[0] == "ExposureTime"]
    camera.set_setting(EXPOSURE_TIME, 0.01)
    assert fake.get("AcquisitionFrameRateEnabled") is True


def test_a_held_rate_caps_auto_exposure_at_one_period(cm3):
    camera, fake = cm3
    camera.set_setting(FRAME_RATE, 5.0)
    camera.set_setting("ExposureAuto", "Continuous")
    assert fake.get("AcquisitionFrameRate") == pytest.approx(5.0)
    assert fake.get("ExposureTime") == pytest.approx(199_800.0)


# --- A held rate ------------------------------------------------------------------


def test_a_held_rate_caps_the_exposure_at_one_period(cm3):
    camera, fake = cm3
    camera.set_setting(FRAME_RATE, 5.0)
    assert fake.get("AcquisitionFrameRateAuto") == "Off"
    assert fake.get("AcquisitionFrameRate") == pytest.approx(5.0)
    assert camera.setting(FRAME_RATE).value == pytest.approx(5.0)
    longest = camera.setting(EXPOSURE_TIME).maximum
    assert longest == pytest.approx(0.2, rel=0.01)
    with pytest.raises(ValueError, match="above"):
        camera.set_setting(EXPOSURE_TIME, 0.3)


def test_a_rate_too_fast_for_the_exposure_is_refused(cm3):
    camera, fake = cm3
    camera.set_setting(EXPOSURE_TIME, 0.1)
    with pytest.raises(CommandRejected, match="cut the exposure"):
        camera.set_setting(FRAME_RATE, 15.0)
    assert camera.setting(FRAME_RATE).value is AUTO
    assert fake.get("ExposureTime") == pytest.approx(100_000.0)


def test_auto_again_after_a_held_rate(cm3):
    camera, fake = cm3
    camera.set_setting(FRAME_RATE, 5.0)
    camera.set_setting(FRAME_RATE, AUTO)
    assert camera.setting(FRAME_RATE).value is AUTO
    assert fake.get("AcquisitionFrameRate") > 15


def test_a_trigger_round_trip_brings_the_held_rate_back(cm3):
    camera, fake = cm3
    camera.set_setting(FRAME_RATE, 5.0)
    camera.set_setting(TRIGGER, "Software")
    # Under trigger the rate limits nothing, and a long exposure is allowed.
    assert camera.setting(EXPOSURE_TIME).maximum == pytest.approx(32.0)
    camera.set_setting(TRIGGER, "Off")
    assert fake.get("AcquisitionFrameRate") == pytest.approx(5.0)


def test_a_triggered_long_exposure_back_to_a_held_rate_is_refused(cm3):
    camera, fake = cm3
    camera.set_setting(FRAME_RATE, 5.0)
    camera.set_setting(TRIGGER, "Software")
    camera.set_setting(EXPOSURE_TIME, 1.0)
    with pytest.raises(CommandRejected, match="trigger"):
        camera.set_setting(TRIGGER, "Off")
    assert camera.setting(TRIGGER).value == "Software"
    assert fake.get("ExposureTime") == pytest.approx(1_000_000.0)


# --- The IDS ----------------------------------------------------------------------


def test_ids_auto_raises_the_rate_after_a_shorter_exposure(ids):
    camera, fake = ids
    camera.set_setting(EXPOSURE_TIME, 1.0)
    assert fake.get("AcquisitionFrameRate") <= 1.0
    camera.set_setting(EXPOSURE_TIME, 0.01)
    assert fake.get("AcquisitionFrameRate") == pytest.approx(
        fake.range("AcquisitionFrameRate")[1]
    )


def test_ids_held_rate_caps_the_exposure_at_a_period_less_its_gap(ids):
    # The gap is learned where the exposure sets the rate; with only short
    # exposures seen, the cap is lower than it needs to be.
    camera, fake = ids
    camera.set_setting(EXPOSURE_TIME, 1.0)
    camera.set_setting(EXPOSURE_TIME, 0.1)
    camera.set_setting(FRAME_RATE, 2.0)
    assert camera.setting(EXPOSURE_TIME).maximum == pytest.approx(0.499)
    camera.set_setting(EXPOSURE_TIME, 0.4)
    assert fake.get("AcquisitionFrameRate") == pytest.approx(2.0)


def test_ids_refuses_the_trigger_with_a_long_exposure(ids):
    camera, fake = ids
    camera.set_setting(EXPOSURE_TIME, 1.5)
    with pytest.raises(CommandRejected, match=r"cut the exposure from 1\.5 s"):
        camera.set_setting(TRIGGER, "Software")
    assert camera.setting(TRIGGER).value == "Off"
    assert fake.get("TriggerMode") == "Off"
    assert fake.get("ExposureTime") == pytest.approx(1_500_000.0)


def test_ids_takes_the_trigger_with_an_exposure_it_allows(ids):
    camera, fake = ids
    camera.set_setting(EXPOSURE_TIME, 0.5)
    camera.set_setting(TRIGGER, "Software")
    assert fake.get("ExposureTime") == pytest.approx(500_000.0)
    assert camera.setting(EXPOSURE_TIME).maximum == pytest.approx(0.659, rel=0.001)


def test_ids_refuses_a_limit_that_would_cut_the_exposure(ids):
    camera, fake = ids
    camera.set_setting(EXPOSURE_TIME, 1.9)
    with pytest.raises(CommandRejected, match="cut the exposure"):
        camera.set_setting(THROUGHPUT_LIMIT, 300.0)
    assert camera.setting(THROUGHPUT_LIMIT).value == pytest.approx(162.0)
    assert fake.get("ExposureTime") == pytest.approx(1_900_000.0)


# --- Every camera -----------------------------------------------------------------


def test_an_exposure_the_camera_trims_is_refused_and_put_back():
    fake = FakeCamera(SERIAL, auto=False)
    write = fake.write

    def trimming(name, value):
        write(name, value / 2 if name == "ExposureTime" and value > 50_000 else value)

    fake.write = trimming
    with opened(fake) as camera:
        camera.set_setting(EXPOSURE_TIME, 0.02)
        with pytest.raises(CommandRejected, match=r"cut the exposure from 0\.1 s"):
            camera.set_setting(EXPOSURE_TIME, 0.1)
        assert fake.get("ExposureTime") == pytest.approx(20_000.0)
        assert camera.setting(EXPOSURE_TIME).value == pytest.approx(0.02)


def test_frames_carry_the_verified_exposure(cm3):
    camera, _ = cm3
    camera.set_setting(EXPOSURE_TIME, 0.04)
    frame = camera.capture_frame()
    assert frame.metadata[EXPOSURE_TIME] == pytest.approx(0.04)


def test_a_limit_written_on_the_trigger_pauses_acquisition(cm3):
    # A CM3's limit written down and back up between triggered frames makes the
    # next frame bright, so it's never written while acquiring.
    camera, fake = cm3
    camera.set_setting(TRIGGER, "Software")
    starts = []
    start = fake.start
    fake.start = lambda: (starts.append(fake.get("DeviceLinkThroughputLimit")), start())
    camera.set_setting(THROUGHPUT_LIMIT, 80.0)
    assert starts and starts[-1] == pytest.approx(80e6, rel=0.001)


def test_the_frame_in_flight_when_the_exposure_is_shortened_is_stale():
    # The 50S5M's frame ending 26 ms after 56 ms became 2 ms had integrated
    # 56 ms; the next was 2 ms (2026-11-24).
    fake = FakeCamera(SERIAL, auto=False)
    with opened(fake) as camera:
        camera.set_setting(EXPOSURE_TIME, 0.1)
        request = datetime.now(UTC)
        camera.set_setting(EXPOSURE_TIME, 0.01)
        written = fake.device_time_ns()
        in_flight, next_end = written + 20_000_000, written + 30_000_000
        fake.queue_frames(FrameSpec(in_flight), FrameSpec(next_end))
        frame = camera.capture_frame(not_before=request)
        assert frame.metadata["stale_frames"] == 1
        assert frame.metadata["device_timestamp_ns"] == next_end


def test_a_frame_from_before_a_shortened_exposure_is_dated_by_the_old_one():
    fake = FakeCamera(SERIAL, auto=False)
    with opened(fake) as camera:
        camera.set_setting(EXPOSURE_TIME, 0.1)
        end = fake.device_time_ns()
        camera.set_setting(EXPOSURE_TIME, 0.01)
        fake.queue_frames(FrameSpec(end))
        frame = camera.capture_frame()
        start = camera.timestamp_offset + end / 1e9 - 0.1
        assert frame.timestamp.timestamp() == pytest.approx(start, abs=1e-6)


def test_a_frame_long_after_a_shortened_exposure_is_dated_by_the_new_one():
    fake = FakeCamera(SERIAL, auto=False)
    with opened(fake) as camera:
        camera.set_setting(EXPOSURE_TIME, 0.1)
        camera.set_setting(EXPOSURE_TIME, 0.01)
        end = fake.device_time_ns() + 5_000_000_000
        fake.queue_frames(FrameSpec(end))
        frame = camera.capture_frame()
        start = camera.timestamp_offset + end / 1e9 - 0.01
        assert frame.timestamp.timestamp() == pytest.approx(start, abs=1e-6)
