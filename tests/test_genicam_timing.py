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
        decimation=2,
        decimation_horizontal_follows=True,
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
    camera = AravisCamera(sim.serial, repository=repository)
    # A stop waits out one exposure for frames in flight; a fake has none, and
    # these exposures run to 2 s.
    monkeypatch.setattr(camera, "_drain_exposure", lambda: 0.0)
    return camera


def _gentl(sim, monkeypatch):
    genicam = FakeGenicam([sim])
    monkeypatch.setattr(gentl, "load_genicam", lambda: genicam)
    monkeypatch.setattr(gentl, "find_producers", lambda: [PRODUCER])
    return GenTLCamera(sim.serial, producer=PRODUCER, genicam=genicam)


def _spinnaker(sim, monkeypatch):
    pyspin = FakePySpin([sim])
    monkeypatch.setattr(spinnaker, "load_pyspin", lambda: pyspin)
    return SpinnakerCamera(sim.serial, pyspin=pyspin)


class TestGenICamTiming(GenICamTimingContract):
    @pytest.fixture(params=list(MODELS))
    def model(self, request):
        return request.param

    @pytest.fixture(
        params=[_fake, _aravis, _gentl, _spinnaker], ids=lambda f: f.__name__[1:]
    )
    def timed(self, request, model, monkeypatch):
        with request.param(MODELS[model](), monkeypatch) as camera:
            yield camera
