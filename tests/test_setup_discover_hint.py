import pytest

from educelab.devices.app import discover
from educelab.devices.app._machine import Machine
from educelab.devices.app.cli import main
from fakes.machine import fake_machine


def _usb_device(machine, name, vid, pid, bus, dev):
    entry = machine.path(f"/sys/bus/usb/devices/{name}")
    entry.mkdir(parents=True)
    for attribute, value in (
        ("idVendor", vid),
        ("idProduct", pid),
        ("busnum", str(bus)),
        ("devnum", str(dev)),
    ):
        (entry / attribute).write_text(value + "\n")
    node = machine.path(f"/dev/bus/usb/{bus:03d}/{dev:03d}")
    node.parent.mkdir(parents=True, exist_ok=True)
    node.write_text("")
    return node


@pytest.fixture
def machine(tmp_path, monkeypatch):
    machine = fake_machine(tmp_path)
    monkeypatch.setattr(discover, "BACKENDS", ())
    monkeypatch.setattr(Machine, "current", classmethod(lambda cls: machine))
    return machine


def test_discover_points_to_setup_check_for_devices_it_cant_open(machine, capsys):
    node = _usb_device(machine, "2-1", "1e10", "3300", bus=2, dev=4)
    machine.can_open = lambda path: path != node
    assert main(["discover"]) == 0
    out = capsys.readouterr().out
    assert "FLIR 1e10:3300" in out
    assert "el-devices setup check" in out


def test_discover_says_nothing_when_every_device_opens(machine, capsys):
    _usb_device(machine, "2-1", "1e10", "3300", bus=2, dev=4)
    assert main(["discover"]) == 0
    assert "setup check" not in capsys.readouterr().out


def test_discover_ignores_devices_from_unknown_vendors(machine, capsys):
    node = _usb_device(machine, "1-4", "046d", "c52b", bus=1, dev=8)
    machine.can_open = lambda path: path != node
    assert main(["discover"]) == 0
    assert "setup check" not in capsys.readouterr().out


def test_discover_skips_the_check_off_linux(machine, capsys):
    node = _usb_device(machine, "2-1", "1e10", "3300", bus=2, dev=4)
    machine.can_open = lambda path: path != node
    machine.platform = "darwin"
    assert main(["discover"]) == 0
    assert "setup check" not in capsys.readouterr().out
