"""Chunk data (#56), on every backend's fake CM3-U3-50S5M.

Opening turns chunk mode on, and frames take their exposure, gain and black
level from their chunks, falling back to the nodes for any chunk missing.
"""

from datetime import UTC, datetime

import pytest

from educelab.devices.cameras import EXPOSURE_TIME, GAIN
from educelab.devices.cameras._genicam import CHUNKS
from fakes.backends import BACKENDS
from fakes.genicam import FakeCameraError, FrameSpec, cm3_50s5m, ids_u3_36p

SERIAL = "20298452"
WIDTH, HEIGHT = 16, 12


@pytest.fixture(params=list(BACKENDS.values()), ids=list(BACKENDS))
def make(request, monkeypatch):
    """A function from a fake camera to a factory of driver cameras on it."""
    return lambda sim: request.param(sim, monkeypatch)


@pytest.fixture
def sim():
    return cm3_50s5m(SERIAL, width=WIDTH, height=HEIGHT, black_level=True, auto=False)


@pytest.fixture
def camera(make, sim):
    with make(sim)() as camera:
        yield camera


def enabled(sim):
    return {name for name, on in sim.nodes["ChunkEnable"].value.items() if on}


def test_opening_turns_chunk_mode_on_with_the_chunks_used(camera, sim):
    assert sim.get("ChunkModeActive") is True
    assert set(CHUNKS) <= enabled(sim)


def test_opening_leaves_the_other_chunks_as_found(make, sim):
    sim.nodes["ChunkEnable"].value["FrameCounter"] = True
    sim.nodes["ChunkEnable"].value["CRC"] = False
    with make(sim)():
        assert sim.nodes["ChunkEnable"].value["FrameCounter"] is True
        assert sim.nodes["ChunkEnable"].value["CRC"] is False


def test_a_chunk_that_wont_turn_on_leaves_the_rest(make, sim):
    sim.nodes["ChunkEnable"].value["Gain"] = False
    sim.failures["write ChunkEnable"] = FakeCameraError("access", "refused")
    sim.nodes["ChunkEnable"].value.update(ExposureTime=True, BlackLevel=True)
    with make(sim)() as camera:
        frame = camera.capture_frame()
    assert frame.metadata["black_level_source"] == "chunk"


def test_chunk_mode_is_left_on_at_close(make, sim):
    with make(sim)():
        pass
    assert sim.get("ChunkModeActive") is True


def test_a_frame_in_flight_at_a_longer_exposure_is_dated_by_its_own(camera, sim):
    # The first frame after an increase had integrated the old exposure (#56).
    camera.set_setting(EXPOSURE_TIME, 0.002)
    camera.set_setting(EXPOSURE_TIME, 0.2)
    end = sim.device_time_ns() + 1_000_000
    sim.queue_frames(FrameSpec(end, exposure_us=2000.0))
    frame = camera.capture_frame()
    assert frame.metadata[EXPOSURE_TIME] == pytest.approx(0.002)
    start = camera.timestamp_offset + end / 1e9 - 0.002
    assert frame.timestamp.timestamp() == pytest.approx(start, abs=1e-6)


def test_a_fresh_frame_at_the_old_exposure_is_stale(camera, sim):
    # A 50S5M at 1 Hz sent a frame that began after a write from the minimum
    # exposure to 0.25 s, yet integrated the minimum (2026-12-08).
    camera.set_setting(EXPOSURE_TIME, 0.002)
    camera.set_setting(EXPOSURE_TIME, 0.2)
    request = datetime.now(UTC)
    late = sim.device_time_ns() + 10_000_000
    sim.queue_frames(FrameSpec(late, exposure_us=2000.0), FrameSpec())
    frame = camera.capture_frame(not_before=request)
    assert frame.metadata["stale_frames"] == 1
    assert frame.metadata[EXPOSURE_TIME] == pytest.approx(0.2)


def test_frames_take_gain_and_black_level_from_their_chunks(camera, sim):
    camera.set_setting(GAIN, 6.0)
    frame = camera.capture_frame()
    assert frame.metadata[GAIN] == pytest.approx(6.0)
    assert frame.metadata["black_level_source"] == "chunk"
    assert frame.metadata["black_level"] == sim._pedestal(frame.pixel_format)


def test_a_missing_chunk_falls_back_to_its_node(camera, sim):
    camera.set_setting(EXPOSURE_TIME, 0.01)
    camera.set_setting(GAIN, 6.0)
    sim.queue_frames(FrameSpec(missing_chunks=("ExposureTime", "Gain", "BlackLevel")))
    frame = camera.capture_frame()
    assert frame.metadata[EXPOSURE_TIME] == pytest.approx(0.01)
    assert frame.metadata[GAIN] == pytest.approx(6.0)
    assert frame.metadata["black_level_source"] == "node"


def test_a_camera_without_chunks_is_left_alone(make):
    sim = ids_u3_36p(SERIAL, width=WIDTH, height=HEIGHT, black_level=True)
    with make(sim)() as camera:
        frame = camera.capture_frame()
    assert not [name for name, _ in sim.writes if name.startswith("Chunk")]
    assert frame.metadata["black_level_source"] == "node"


def test_a_camera_refusing_chunk_mode_still_opens(make, sim, caplog):
    sim.nodes["ChunkModeActive"].access = "RO"
    with make(sim)() as camera:
        frame = camera.capture_frame()
    assert sim.get("ChunkModeActive") is False
    assert frame.metadata["black_level_source"] == "node"
