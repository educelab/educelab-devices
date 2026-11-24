"""The GenICam timing contract, on every backend's fakes of the probe's three
models, with their measured timing profiles (fakes.timing)."""

import functools

import pytest

from contracts.genicam_timing import GenICamTimingContract
from educelab.devices.cameras import GenICamCamera, aravis, gentl, spinnaker
from educelab.devices.cameras.aravis import AravisCamera
from educelab.devices.cameras.gentl import GenTLCamera
from educelab.devices.cameras.spinnaker import SpinnakerCamera
from fakes.aravis import FakeRepository
from fakes.genicam import FakeBackend, cm3_31s4c, cm3_50s5m, ids_u3_36p, log_scene
from fakes.gentl import PRODUCER, FakeGenicam
from fakes.pyspin import FakePySpin
from fakes.timing import CM3_31S4C_TIMING, CM3_50S5M_TIMING, IDS_U3_36P_TIMING

WIDTH, HEIGHT = 16, 12
GEOMETRY = {"width": WIDTH, "height": HEIGHT, "scene": log_scene(WIDTH, HEIGHT)}
MODELS = {
    "cm3_50s5m": functools.partial(
        cm3_50s5m,
        timing=CM3_50S5M_TIMING,
        auto=False,
        formats=("Mono8", "Mono12Packed", "Mono16"),
        roi=True,
        **GEOMETRY,
    ),
    "cm3_31s4c": functools.partial(cm3_31s4c, timing=CM3_31S4C_TIMING, **GEOMETRY),
    "ids_u3_36p": functools.partial(ids_u3_36p, timing=IDS_U3_36P_TIMING, **GEOMETRY),
}


def _fake(sim, monkeypatch):
    return GenICamCamera(sim.serial, FakeBackend([sim]))


def _aravis(sim, monkeypatch):
    repository = FakeRepository([sim])
    monkeypatch.setattr(aravis, "load_aravis", lambda: repository)
    monkeypatch.setattr(aravis, "_DRAIN_QUIET_S", 0.01)
    return AravisCamera(sim.serial, repository=repository)


def _gentl(sim, monkeypatch):
    genicam = FakeGenicam([sim])
    monkeypatch.setattr(gentl, "load_genicam", lambda: genicam)
    monkeypatch.setattr(gentl, "find_producers", lambda: [PRODUCER])
    return GenTLCamera(sim.serial, producer=PRODUCER, genicam=genicam)


def _spinnaker(sim, monkeypatch):
    pyspin = FakePySpin([sim])
    monkeypatch.setattr(spinnaker, "load_pyspin", lambda: pyspin)
    return SpinnakerCamera(sim.serial, pyspin=pyspin)


KEEPS = "test_a_timing_write_keeps_the_exposure_or_raises"
HISTORY = "test_signal_does_not_depend_on_mode_history"


class TestGenICamTiming(GenICamTimingContract):
    expected_failures = frozenset(
        {
            "test_frame_rate_is_offered",
            # Mono16 to Mono8 cuts the exposure to Mono8's ceiling.
            f"{KEEPS}[cm3_50s5m-pixel_format]",
            f"{KEEPS}[cm3_31s4c-pixel_format]",
            # The trigger cuts 2 s to 0.66 s, and so does 300 MB/s to 1.43 s.
            f"{KEEPS}[ids_u3_36p-trigger]",
            f"{KEEPS}[ids_u3_36p-throughput_limit]",
            # The throughput-limit round trip brightens the next frame.
            f"{HISTORY}[cm3_50s5m]",
            f"{HISTORY}[cm3_31s4c]",
        }
    )

    @pytest.fixture(params=list(MODELS))
    def model(self, request):
        return request.param

    @pytest.fixture(
        params=[_fake, _aravis, _gentl, _spinnaker], ids=lambda f: f.__name__[1:]
    )
    def timed(self, request, model, monkeypatch):
        with request.param(MODELS[model](), monkeypatch) as camera:
            yield camera
