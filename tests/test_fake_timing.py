"""The fake's scene and timing profiles, against the probe's measurements
(cm3-exposure_20261120, Probe results)."""

import numpy as np
import pytest

from fakes.genicam import FakeCamera, FakeCameraError, cm3_31s4c, cm3_50s5m, ids_u3_36p
from fakes.timing import CM3_31S4C_TIMING, CM3_50S5M_TIMING, IDS_U3_36P_TIMING

MB = 1_000_000
MS = 1000.0  # µs
LIMIT = "DeviceLinkThroughputLimit"


def opened(camera: FakeCamera) -> FakeCamera:
    camera.open()
    return camera


def frame(camera: FakeCamera):
    """One frame, triggered if the camera waits for a trigger."""
    if not camera.streaming:
        camera.start()
    if camera.triggered:
        camera.execute("TriggerSoftware")
    taken = camera.next_frame()
    pixels, exposure = taken.pixels.astype(int), taken.exposure_us
    taken.release()
    return pixels, exposure


def ceiling(camera: FakeCamera) -> float:
    return camera.range("ExposureTime")[1]


def set_trigger(camera: FakeCamera, on: bool) -> None:
    if on:
        camera.write("TriggerSource", "Software")
    camera.write("TriggerMode", "On" if on else "Off")


# --- The scene -------------------------------------------------------------------


def test_without_a_scene_pixels_count_frames():
    camera = opened(FakeCamera(auto=False))
    camera.start()
    assert camera.next_frame().pixels.flat[0] == 1
    assert camera.next_frame().pixels.flat[0] == 2


def test_pixels_follow_scene_exposure_and_gain():
    camera = opened(FakeCamera(auto=False, scene=1.0, formats=["Mono16"]))
    camera.write("ExposureTime", 10 * MS)
    at_10, _ = frame(camera)
    camera.stop()
    camera.write("ExposureTime", 20 * MS)
    at_20, _ = frame(camera)
    camera.stop()
    camera.write("Gain", 6.0)  # dB
    gained, _ = frame(camera)
    assert at_10.flat[0] == round(0.01 * 65535)
    assert at_20.flat[0] == pytest.approx(2 * at_10.flat[0], abs=1)
    assert gained.flat[0] == pytest.approx(10 ** (6 / 20) * at_20.flat[0], abs=1)


def test_a_scene_saturates_at_the_models_full_scale():
    camera = opened(cm3_50s5m(auto=False, scene=1000.0, formats=["Mono16"]))
    pixels, _ = frame(camera)
    assert pixels.max() == 65504


def test_ids_gain_is_a_factor():
    camera = opened(ids_u3_36p(scene=1.0))
    camera.write("ExposureTime", 10 * MS)
    plain, _ = frame(camera)
    camera.stop()
    camera.write("Gain", 2.0)
    gained, _ = frame(camera)
    assert gained.flat[0] == pytest.approx(2 * plain.flat[0], abs=1)


def test_a_scene_array_follows_roi_and_decimation():
    scene = np.arange(48, dtype=float).reshape(6, 8) / 48
    camera = opened(
        FakeCamera(
            auto=False,
            scene=scene,
            formats=["Mono16"],
            roi=True,
            size_inc=(1, 1),
            offset_inc=(1, 1),
            decimation=2,
        )
    )
    camera.write("ExposureTime", 1_000_000.0)
    camera.write("DecimationVertical", 2)
    camera.write("DecimationHorizontal", 2)
    pixels, _ = frame(camera)
    assert pixels.shape == (3, 4)
    np.testing.assert_allclose(pixels / 65535, scene[::2, ::2], atol=1e-4)


# --- The CM3-U3-50S5M ------------------------------------------------------------


@pytest.fixture
def cm3():
    camera = opened(cm3_50s5m(auto=False, timing=CM3_50S5M_TIMING, scene=1.0))
    camera.write("PixelFormat", "Mono16")
    return camera


@pytest.mark.parametrize(
    ("limit_mbps", "expected_ms"),
    [(190.9, 52.27), (80, 124.03)],
)
def test_cm3_automatic_rate_ceilings(cm3, limit_mbps, expected_ms):
    cm3.write("DeviceLinkThroughputLimit", round(limit_mbps * MB / 8000) * 8000)
    assert ceiling(cm3) == pytest.approx(expected_ms * MS, rel=0.03)


def test_cm3_opens_at_its_maximum_limit(cm3):
    assert cm3.get("DeviceLinkThroughputLimit") == pytest.approx(190.9 * MB, rel=0.01)


def test_cm3_fixed_rate_ceiling(cm3):
    cm3.write("AcquisitionFrameRateAuto", "Off")
    cm3.write("AcquisitionFrameRate", 10.0)
    assert ceiling(cm3) == pytest.approx(99.72 * MS, rel=0.01)


def test_cm3_rate_switched_off_from_automatic_allows_32_s(cm3):
    cm3.write("AcquisitionFrameRateEnabled", False)
    assert ceiling(cm3) == 32_000_000
    assert cm3.access("AcquisitionFrameRateAuto") == "RO"


def test_cm3_rate_switched_off_from_held_keeps_its_ceiling_until_a_format_write(cm3):
    # Verified on a 50S5M, 2026-11-24.
    cm3.write("AcquisitionFrameRateAuto", "Off")
    cm3.write("AcquisitionFrameRate", 10.0)
    cm3.write("AcquisitionFrameRateEnabled", False)
    assert ceiling(cm3) == pytest.approx(99.72 * MS, rel=0.01)
    cm3.write("PixelFormat", "Mono16")
    assert ceiling(cm3) == 32_000_000


def test_cm3_triggered_allows_32_s(cm3):
    set_trigger(cm3, True)
    assert ceiling(cm3) == 32_000_000


def test_cm3_mono8_cuts_a_long_exposure_and_resets_the_limit(cm3):
    cm3.write("DeviceLinkThroughputLimit", 80 * MB)
    cm3.write("ExposureTime", 40 * MS)
    cm3.write("PixelFormat", "Mono8")
    assert cm3.get("ExposureTime") == pytest.approx(27.87 * MS, rel=0.01)
    assert cm3.get("DeviceLinkThroughputLimit") == pytest.approx(180.864 * MB, rel=0.01)
    _, exposure = frame(cm3)
    assert exposure == cm3.get("ExposureTime")


@pytest.mark.parametrize(
    ("node", "expected_ms"),
    [("Height", 25.36), ("DecimationVertical", 14.11)],
)
def test_cm3_geometry_cuts_a_long_exposure(node, expected_ms):
    camera = opened(
        cm3_50s5m(
            auto=False,
            timing=CM3_50S5M_TIMING,
            formats=["Mono16"],
            roi=True,
            decimation=2,
            decimation_horizontal_follows=True,
        )
    )
    camera.write("ExposureTime", 40 * MS)
    camera.write(node, camera.height // 2 if node == "Height" else 2)
    assert camera.get("ExposureTime") == pytest.approx(expected_ms * MS, rel=0.03)


@pytest.mark.parametrize(
    ("decimation", "limit_mbps", "expected_ms"),
    [
        (1, 40.19, 975.86),
        (1, 80.38, 487.76),
        (1, 180.86, 216.89),
        (2, 40.45, 475.10),
        (2, 80.90, 237.55),
        (2, 176.96, 109.28),
    ],
)
def test_cm3_auto_exposure_ceiling_with_the_rate_off(
    decimation, limit_mbps, expected_ms
):
    # 50S5M 0135BAD4, Mono16, through Aravis (pgs-scan rig, 2026-12-04).
    camera = opened(
        cm3_50s5m(
            auto=False,
            timing=CM3_50S5M_TIMING,
            formats=["Mono16"],
            roi=True,
            decimation=2,
            decimation_horizontal_follows=True,
        )
    )
    camera.write("AcquisitionFrameRateEnabled", False)
    camera.write("DecimationVertical", decimation)
    camera.write("DeviceLinkThroughputLimit", round(limit_mbps * MB / 8000) * 8000)
    camera.write("ExposureAuto", "Continuous")
    assert ceiling(camera) == pytest.approx(expected_ms * MS, rel=0.03)
    assert camera.get("ExposureTime") == ceiling(camera)


def test_cm3_decimation_with_the_rate_off_takes_the_limit_to_its_maximum():
    camera = opened(
        cm3_50s5m(auto=False, timing=CM3_50S5M_TIMING, formats=["Mono16"], decimation=2)
    )
    camera.write("DeviceLinkThroughputLimit", 80 * MB)
    camera.write("AcquisitionFrameRateEnabled", False)
    camera.write("DecimationVertical", 2)
    limit = camera.nodes["DeviceLinkThroughputLimit"]
    assert limit.value == limit.maximum > 80 * MB


def test_cm3_rate_nodes_go_away_under_trigger_and_come_back(cm3):
    cm3.write("AcquisitionFrameRateAuto", "Off")
    cm3.write("AcquisitionFrameRate", 5.0)
    set_trigger(cm3, True)
    assert cm3.access("AcquisitionFrameRate") == "NA"
    assert cm3.access("AcquisitionFrameRateEnabled") == "NA"
    assert cm3.read("AcquisitionFrameRateAuto") == "Off"
    assert cm3.read("SensorShutterMode") == "Global"
    set_trigger(cm3, False)
    assert cm3.read("AcquisitionFrameRate") == 5.0
    assert cm3.read("SensorShutterMode") == "Rolling"


def test_cm3_automatic_rate_comes_back_after_trigger(cm3):
    set_trigger(cm3, True)
    set_trigger(cm3, False)
    assert cm3.read("AcquisitionFrameRateAuto") == "Continuous"


# The bright state: a limit round trip on the trigger, with no frame between.
@pytest.mark.parametrize(
    ("at", "writes", "factor"),
    [
        (190.9, [80, 190.9], 190.9 / 80),
        (120, [80, 120], 1.5),
        (190.9, [80, 120, 190.9], 190.9 / 120),
        (80, [190.9, 80], 1.0),
        (190.9, [80], 1.0),
        (190.9, [120, 80], 1.0),
    ],
)
def test_cm3_limit_round_trip_brightens_the_next_frame(cm3, at, writes, factor):
    def mb(value: float) -> int:
        return min(round(value * MB / 8000) * 8000, int(cm3.range(LIMIT)[1]))

    cm3.write(LIMIT, mb(at))
    cm3.write("ExposureTime", 10 * MS)
    set_trigger(cm3, True)
    _, true = frame(cm3)
    for value in writes:
        cm3.write(LIMIT, mb(value))
    _, bright = frame(cm3)
    _, after = frame(cm3)
    assert bright == pytest.approx(true * factor, rel=0.005)
    assert after == true


def test_cm3_round_trip_from_a_restart_reads_true(cm3):
    cm3.write(LIMIT, 80 * MB)
    set_trigger(cm3, True)
    cm3.start()
    top = int(cm3.range(LIMIT)[1])
    for value in (top, 80 * MB, top):
        cm3.write(LIMIT, value)
    _, exposure = frame(cm3)
    assert exposure == cm3.get("ExposureTime")


def test_cm3_round_trip_while_paused_reads_true(cm3):
    set_trigger(cm3, True)
    frame(cm3)
    cm3.stop()
    cm3.write(LIMIT, 80 * MB)
    cm3.write(LIMIT, int(cm3.range(LIMIT)[1]))
    _, exposure = frame(cm3)
    assert exposure == cm3.get("ExposureTime")


def test_cm3_round_trip_free_running_reads_true(cm3):
    frame(cm3)
    cm3.write(LIMIT, 80 * MB)
    cm3.write(LIMIT, int(cm3.range(LIMIT)[1]))
    _, exposure = frame(cm3)
    assert exposure == cm3.get("ExposureTime")


# --- The CM3-U3-31S4C ------------------------------------------------------------


@pytest.mark.parametrize(
    ("fmt", "expected_ms"),
    [("Mono16", 32.01), ("RGB8", 47.27), ("Mono8", 27.09)],
)
def test_31s4c_ceilings_at_its_maximum_limit(fmt, expected_ms):
    camera = opened(cm3_31s4c(auto=False, timing=CM3_31S4C_TIMING))
    camera.write("PixelFormat", fmt)
    assert ceiling(camera) == pytest.approx(expected_ms * MS, rel=0.03)


# --- The IDS U3-36PxXCP-M --------------------------------------------------------


@pytest.fixture
def ids():
    return opened(ids_u3_36p(timing=IDS_U3_36P_TIMING, scene=1.0))


def test_ids_opens_at_162_mb_s(ids):
    assert ids.get(LIMIT) == 162 * MB
    assert ids.range(LIMIT)[:2] == (108 * MB, 300 * MB)


@pytest.mark.parametrize(
    ("limit_mbps", "expected_s"),
    [(108, 1.999), (162, 1.999), (240, 1.4016), (300, 1.431)],
)
def test_ids_free_running_ceilings(ids, limit_mbps, expected_s):
    ids.write(LIMIT, limit_mbps * MB)
    assert ceiling(ids) == pytest.approx(expected_s * 1e6, rel=0.01)


@pytest.mark.parametrize(
    ("limit_mbps", "expected_s"),
    [(108, 0.598), (162, 0.659), (240, 0.699)],
)
def test_ids_trigger_lowers_the_ceiling(ids, limit_mbps, expected_s):
    ids.write(LIMIT, limit_mbps * MB)
    set_trigger(ids, True)
    assert ceiling(ids) == pytest.approx(expected_s * 1e6, rel=0.001)


def test_ids_trigger_cuts_a_long_exposure_silently(ids):
    ids.write("ExposureTime", 1.5e6)
    set_trigger(ids, True)
    assert ids.get("ExposureTime") == pytest.approx(0.659e6, rel=0.001)
    _, exposure = frame(ids)
    assert exposure == ids.get("ExposureTime")
    with pytest.raises(FakeCameraError):
        ids.write("ExposureTime", 1.5e6)
    with pytest.raises(FakeCameraError):
        ids.write("AcquisitionFrameRate", 0.5)
    set_trigger(ids, False)
    assert ceiling(ids) == pytest.approx(1.999e6)


def test_ids_rate_range_follows_the_limit(ids):
    assert ids.range("AcquisitionFrameRate")[1] == pytest.approx(6.4, rel=0.01)
    ids.write(LIMIT, 136 * MB)
    assert ids.range("AcquisitionFrameRate") == pytest.approx((0.323, 5.4), rel=0.02)


def test_ids_long_exposure_still_slows_the_rate(ids):
    ids.write("ExposureTime", 1.0e6)
    assert ids.get("AcquisitionFrameRate") <= 1.0
    ids.write("ExposureTime", 10 * MS)
    assert ids.get("AcquisitionFrameRate") <= 1.0
