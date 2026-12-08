"""The in-memory GenICam backend that the shared core is tested against."""

import numpy as np
import pytest

from contracts.genicam import BackendContract
from educelab.devices.cameras._genicam import Backend, Connection
from fakes.genicam import (
    FakeBackend,
    FakeCamera,
    FakeCameraError,
    FrameSpec,
    cm3_31s4c,
    cm3_50s5m,
    frame_bytes,
    ids_u3_36p,
    payload_size,
)


class TestFakeBackend(BackendContract):
    @pytest.fixture
    def make_backend(self):
        return FakeBackend


def test_the_fake_fits_the_seam() -> None:
    # For mypy: the assignments fail type-checking if the fake drifts.
    backend: Backend = FakeBackend([FakeCamera()])
    connection: Connection | None = backend.open(FakeCamera().serial)
    assert connection is not None
    connection.close()


# --- FakeCamera rules the contract doesn't reach ------------------------------


@pytest.fixture
def opened():
    camera = FakeCamera()
    camera.open()
    return camera


def triggered(camera):
    camera.write("TriggerSource", "Software")
    camera.write("TriggerMode", "On")
    camera.start()
    return camera


def test_pixel_format_is_read_only_while_acquiring(opened):
    opened.start()
    assert opened.access("PixelFormat") == "RO"
    with pytest.raises(FakeCameraError):
        opened.write("PixelFormat", "Mono16")
    opened.stop()
    opened.write("PixelFormat", "Mono16")
    assert opened.get("PixelFormat") == "Mono16"


def test_timestamp_latch_follows_the_host_clock():
    now = [1_000_000.0]
    camera = FakeCamera(clock=lambda: now[0], uptime=50.0)
    camera.open()
    camera.execute("TimestampLatch")
    assert camera.read("Timestamp") == 50_000_000_000
    now[0] += 1.5
    camera.execute("TimestampLatch")
    assert camera.read("Timestamp") == 51_500_000_000


def test_triggers_can_be_ignored_by_number(opened):
    triggered(opened).ignored_trigger_calls = {2}
    for _ in range(3):
        opened.execute("TriggerSoftware")
    assert opened.trigger_calls == 3
    assert len(opened.pending_triggers) == 2


# --- The color CM3-U3-31S4C ---------------------------------------------------


@pytest.fixture
def cm3():
    camera = cm3_31s4c()
    camera.open()
    return camera


def test_the_color_cm3_opens_in_bayer_with_white_balance_on_auto(cm3):
    assert cm3.get("PixelFormat") == "BayerRG8"
    assert cm3.get("PixelColorFilter") == "BayerRG"
    assert cm3.get("BalanceWhiteAuto") == "Continuous"
    assert cm3.access("BalanceRatio") == "RO"


def test_the_balance_ratio_follows_its_selector(cm3):
    cm3.write("BalanceWhiteAuto", "Off")
    cm3.write("BalanceRatioSelector", "Blue")
    cm3.write("BalanceRatio", 0.5)
    cm3.write("BalanceRatioSelector", "Red")
    assert cm3.read("BalanceRatio") == 2.0
    cm3.write("BalanceRatio", 3.0)
    cm3.write("BalanceRatioSelector", "Blue")
    assert cm3.read("BalanceRatio") == 0.5
    assert cm3.nodes["BalanceRatio"].value == {"Red": 3.0, "Blue": 0.5}


def test_balance_ratios_are_writable_only_with_auto_off(cm3):
    with pytest.raises(FakeCameraError):
        cm3.write("BalanceRatio", 1.0)
    cm3.write("BalanceWhiteAuto", "Once")
    assert cm3.access("BalanceRatio") == "RO"
    cm3.write("BalanceWhiteAuto", "Off")
    cm3.write("BalanceRatio", 1.0)
    with pytest.raises(FakeCameraError):
        cm3.write("BalanceRatio", 4.5)


def test_white_balance_and_sharpening_follow_the_pixel_format(cm3):
    expected = {
        # format: (white balance, sharpening)
        "Mono8": ("NA", "RW"),
        "Mono12p": ("NA", "RW"),
        "BayerRG8": ("RW", "NA"),
        "BayerRG16": ("RW", "NA"),
        "YCbCr422_8_CbYCrY": ("RW", "RW"),
        "RGB8": ("RW", "RW"),
    }
    for fmt, (balance, sharpening) in expected.items():
        cm3.write("PixelFormat", fmt)
        assert cm3.access("BalanceWhiteAuto") == balance, fmt
        assert cm3.access("BalanceRatioSelector") == balance, fmt
        assert cm3.access("SharpnessEnabled") == sharpening, fmt
        assert cm3.get("PixelColorFilter") == "BayerRG"
    cm3.write("PixelFormat", "Mono8")
    assert cm3.access("BalanceRatio") == "NA"


@pytest.mark.parametrize(
    ("fmt", "per_pixel"),
    [
        ("Mono8", 1),
        ("Mono12Packed", 1.5),
        ("Mono12p", 1.5),
        ("Mono16", 2),
        ("BayerRG8", 1),
        ("BayerRG16", 2),
        ("YCbCr411_8_CbYYCrYY", 1.5),
        ("YCbCr422_8_CbYCrY", 2),
        ("YCbCr8_CbYCr", 3),
        ("RGB8", 3),
    ],
)
def test_each_format_sends_a_payload_of_its_size(cm3, fmt, per_pixel):
    cm3.write("PixelFormat", fmt)
    cm3.start()
    frame = cm3.next_frame()
    expected = int(cm3.width * cm3.height * per_pixel)
    assert payload_size(cm3) == expected
    assert len(frame_bytes(frame.pixels, fmt)) == expected


def test_12_bit_packings_put_the_bits_where_each_standard_says():
    pixels = np.array([[0xABC, 0x123]], dtype=np.uint16)
    # GigE Vision's Mono12Packed: high bytes 0 and 2, low nibbles in byte 1.
    assert frame_bytes(pixels, "Mono12Packed") == bytes([0xAB, 0x3C, 0x12])
    # The PFNC's Mono12p: LSB first.
    assert frame_bytes(pixels, "Mono12p") == bytes([0xBC, 0x3A, 0x12])
    assert frame_bytes(pixels, "BayerGB12Packed") == bytes([0xAB, 0x3C, 0x12])
    assert frame_bytes(pixels, "BayerBG12p") == bytes([0xBC, 0x3A, 0x12])


# --- Black level (camera-processing_20261207 probe) ---------------------------


def dark(camera: FakeCamera, pixel_format: str) -> np.ndarray:
    """A frame of a dark scene in this format."""
    if camera.streaming:
        camera.stop()
    camera.write("PixelFormat", pixel_format)
    camera.start()
    taken = camera.next_frame()
    pixels = taken.pixels.astype(int)
    taken.release()
    camera.stop()
    return pixels


def test_a_cm3s_black_level_is_a_percentage_of_the_formats_range():
    camera = cm3_50s5m(black_level=True, auto=False, scene=0.0)
    camera.open()
    assert camera.get("BlackLevel") == 5.859375
    assert camera.range("BlackLevel") == (0.0, 12.4755859375)
    assert dark(camera, "Mono16").flat[0] == 3840
    assert dark(camera, "Mono12p").flat[0] == 240
    assert dark(camera, "Mono8").flat[0] == 15
    camera.write("BlackLevel", 12.4755859375)
    assert dark(camera, "Mono16").flat[0] == 8176


def test_eight_bit_formats_truncate_a_cm3s_black_level():
    camera = cm3_50s5m(black_level=True, auto=False, scene=0.0)
    camera.open()
    camera.write("BlackLevel", 383 / 4096 * 100)
    assert dark(camera, "Mono8").flat[0] == 23


def test_ycbcr_luma_carries_a_cm3s_black_level():
    camera = cm3_31s4c(black_level=True, auto=False, scene=0.0)
    camera.open()
    pixels = dark(camera, "YCbCr8_CbYCr")
    assert (pixels[..., 1] == 29).all()


def test_the_ids_black_level_is_in_counts_per_format():
    camera = ids_u3_36p(black_level=True, scene=0.0)
    camera.open()
    camera.write("PixelFormat", "Mono8")
    assert camera.get("BlackLevelSelector") == "Offset8Bit"
    camera.write("BlackLevel", 63.75)
    assert dark(camera, "Mono8").flat[0] == 63
    assert dark(camera, "Mono10g40IDS").flat[0] == 0
    assert camera.get("BlackLevelSelector") == "Offset10Bit"


def test_the_pedestal_adds_to_the_scene_and_clips_at_full_scale():
    camera = cm3_50s5m(black_level=True, auto=False, scene=1000.0)
    camera.open()
    assert dark(camera, "Mono16").max() == 65504


def test_a_fake_has_no_black_level_unless_asked():
    camera = cm3_50s5m(auto=False, scene=0.0)
    camera.open()
    assert not camera.has("BlackLevel")
    assert dark(camera, "Mono16").flat[0] == 0


# --- On-camera processing (camera-processing_20261207 probe) ------------------


def offered(camera: FakeCamera, pixel_format: str) -> set[str]:
    """The processing nodes available in a format."""
    camera.write("PixelFormat", pixel_format)
    names = (
        "GammaEnabled",
        "SharpnessEnabled",
        "HueEnabled",
        "SaturationEnabled",
        "LUTEnable",
        "pgrDefectPixelCorrectionEnable",
    )
    return {n for n in names if camera.has(n) and camera.access(n) != "NA"}


def test_a_31s4c_offers_processing_by_format():
    camera = cm3_31s4c()
    camera.open()
    mono = {"GammaEnabled", "SharpnessEnabled", "LUTEnable"}
    color = mono | {"HueEnabled", "SaturationEnabled"}
    defect = {"pgrDefectPixelCorrectionEnable"}
    assert offered(camera, "Mono8") == mono | defect
    assert offered(camera, "Mono16") == mono - {"LUTEnable"} | defect
    assert offered(camera, "RGB8") == color | defect
    assert offered(camera, "YCbCr8_CbYCr") == color | defect
    assert offered(camera, "BayerRG16") == defect


def test_a_50s5m_processes_only_its_deeper_mono_formats():
    camera = cm3_50s5m()
    camera.open()
    defect = {"pgrDefectPixelCorrectionEnable"}
    assert offered(camera, "Mono8") == defect
    for fmt in ("Mono12Packed", "Mono12p", "Mono16"):
        assert offered(camera, fmt) == {"GammaEnabled", "SharpnessEnabled"} | defect


def test_processing_opens_as_the_probe_found_it():
    camera = cm3_31s4c()
    camera.open()
    camera.write("PixelFormat", "RGB8")
    found = {
        n: camera.get(n)
        for n in (
            "GammaEnabled",
            "HueEnabled",
            "SaturationEnabled",
            "Saturation",
            "SharpnessEnabled",
            "SharpnessAuto",
            "LUTEnable",
            "pgrDefectPixelCorrectionEnable",
        )
    }
    assert found == {
        "GammaEnabled": False,
        "HueEnabled": False,
        "SaturationEnabled": True,
        "Saturation": 100.0,
        "SharpnessEnabled": True,
        "SharpnessAuto": "Continuous",
        "LUTEnable": False,
        "pgrDefectPixelCorrectionEnable": False,
    }


@pytest.mark.parametrize(
    ("value", "switches"),
    [
        ("Gamma", {"GammaEnabled": True}),
        ("Hue", {"HueEnabled": True}),
        ("Saturation", {"SaturationEnabled": True}),
        ("Sharpness", {"SharpnessEnabled": True, "SharpnessAuto": "Off"}),
    ],
)
def test_a_processing_value_is_writable_only_while_its_switches_allow(value, switches):
    camera = cm3_31s4c()
    camera.open()
    camera.write("PixelFormat", "RGB8")
    for name, on in switches.items():
        off = "Continuous" if isinstance(on, str) else not on
        camera.write(name, off)
        assert camera.access(value) == "RO", name
        camera.write(name, on)
    assert camera.access(value) == "RW"


def test_a_format_change_resets_no_processing_value():
    camera = cm3_31s4c()
    camera.open()
    camera.write("PixelFormat", "RGB8")
    camera.write("SharpnessAuto", "Off")
    camera.write("GammaEnabled", True)
    camera.write("Gamma", 2.0)
    camera.write("Sharpness", 2048)
    camera.write("PixelFormat", "Mono8")
    camera.write("PixelFormat", "RGB8")
    assert (camera.get("Gamma"), camera.get("Sharpness")) == (2.0, 2048)


def test_auto_sharpness_picks_again_after_a_format_change():
    camera = cm3_31s4c()
    camera.open()
    camera.write("PixelFormat", "RGB8")
    before = camera.get("Sharpness")
    camera.write("PixelFormat", "Mono16")
    assert camera.get("Sharpness") != before


# --- Chunk data (camera-processing_20261207 probe) ----------------------------


def chunk_mode(camera: FakeCamera, *names: str) -> None:
    camera.write("ChunkModeActive", True)
    for name in names:
        camera.write("ChunkSelector", name)
        camera.write("ChunkEnable", True)


def test_a_cm3_sends_the_chunks_enabled_in_chunk_mode():
    camera = cm3_50s5m(auto=False, black_level=True)
    camera.open()
    camera.write("ExposureTime", 2000.0)
    chunk_mode(camera, "ExposureTime", "Gain", "BlackLevel", "Timestamp")
    camera.start()
    frame = camera.next_frame()
    assert frame.chunks == {
        "ExposureTime": 2000.0,
        "Gain": camera.get("Gain"),
        "BlackLevel": 5.859375,
        "Timestamp": frame.timestamp_ns,
    }


def test_frames_carry_no_chunks_outside_chunk_mode():
    camera = cm3_50s5m(auto=False)
    camera.open()
    camera.start()
    assert camera.next_frame().chunks == {}


def test_chunk_mode_is_written_only_while_stopped():
    camera = cm3_50s5m(auto=False)
    camera.open()
    camera.start()
    assert camera.access("ChunkModeActive") == "RO"
    camera.stop()
    assert camera.access("ChunkModeActive") == "RW"


def test_a_frame_can_lack_a_chunk_or_carry_an_older_exposure():
    camera = cm3_50s5m(auto=False)
    camera.open()
    camera.write("ExposureTime", 200_000.0)
    chunk_mode(camera, "ExposureTime", "Gain")
    camera.queue_frames(FrameSpec(exposure_us=2000.0, missing_chunks=("Gain",)))
    camera.start()
    frame = camera.next_frame()
    assert frame.chunks == {"ExposureTime": 2000.0}
    assert frame.exposure_us == 2000.0


def test_the_ids_has_no_chunks():
    camera = ids_u3_36p()
    camera.open()
    assert not camera.has("ChunkModeActive")
