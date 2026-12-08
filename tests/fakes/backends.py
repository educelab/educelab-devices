"""Driver cameras on each backend's fake library, for tests that run the same
checks through the core's fake backend, Aravis, GenTL and PySpin.

Each function attaches a `FakeCamera` to one library and returns a factory for
driver cameras on it. Loaders are patched too, since discover() is a classmethod.
"""

from collections.abc import Callable
from typing import Any

from educelab.devices.cameras import GenICamCamera, aravis, gentl, spinnaker
from educelab.devices.cameras.aravis import AravisCamera
from educelab.devices.cameras.gentl import GenTLCamera
from educelab.devices.cameras.spinnaker import SpinnakerCamera
from fakes.aravis import FakeRepository
from fakes.genicam import FakeBackend, FakeCamera
from fakes.gentl import PRODUCER, FakeGenicam
from fakes.pyspin import FakePySpin

Factory = Callable[[], GenICamCamera]


def fake(sim: FakeCamera, monkeypatch: Any) -> Factory:
    backend = FakeBackend([sim])
    return lambda: GenICamCamera(sim.serial, backend)


def on_aravis(sim: FakeCamera, monkeypatch: Any) -> Factory:
    repository = FakeRepository([sim])
    monkeypatch.setattr(aravis, "load_aravis", lambda: repository)
    # A fake stream receives the frames still in flight within a few polls.
    monkeypatch.setattr(aravis, "_DRAIN_QUIET_S", 0.01)
    return lambda: AravisCamera(sim.serial, repository=repository)


def on_gentl(sim: FakeCamera, monkeypatch: Any) -> Factory:
    genicam = FakeGenicam([sim])
    monkeypatch.setattr(gentl, "load_genicam", lambda: genicam)
    monkeypatch.setattr(gentl, "find_producers", lambda: [PRODUCER])
    return lambda: GenTLCamera(sim.serial, producer=PRODUCER, genicam=genicam)


def on_spinnaker(sim: FakeCamera, monkeypatch: Any) -> Factory:
    pyspin = FakePySpin([sim])
    monkeypatch.setattr(spinnaker, "load_pyspin", lambda: pyspin)
    return lambda: SpinnakerCamera(sim.serial, pyspin=pyspin)


BACKENDS = {
    "fake": fake,
    "aravis": on_aravis,
    "gentl": on_gentl,
    "spinnaker": on_spinnaker,
}
