import importlib
import inspect
import pkgutil
import sys
import types

import pytest

import educelab.devices
from educelab.devices import Device, DeviceInfo
from educelab.devices.app import discover
from educelab.devices.app.cli import main
from educelab.devices.errors import DeviceBusy, import_optional


class FoundDevice(Device):
    @classmethod
    def discover(cls) -> list[DeviceInfo]:
        return [
            DeviceInfo("fake", "FakeLight", address="/dev/ttyACM0", serial_number="42")
        ]


class MissingSdkDevice(Device):
    @classmethod
    def discover(cls) -> list[DeviceInfo]:
        import_optional("not_a_real_sdk_module", extra="serial")
        return []


class BusyDevice(Device):
    @classmethod
    def discover(cls) -> list[DeviceInfo]:
        raise DeviceBusy("held by ptpcamerad")


@pytest.fixture
def backends(monkeypatch):
    module = types.ModuleType("fake_backend")
    module.FoundDevice = FoundDevice  # type: ignore[attr-defined]
    module.MissingSdkDevice = MissingSdkDevice  # type: ignore[attr-defined]
    module.BusyDevice = BusyDevice  # type: ignore[attr-defined]
    module.TwoCameras = TwoCameras  # type: ignore[attr-defined]
    module.NothingFound = NothingFound  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "fake_backend", module)

    def use(*entries: tuple[str, str]) -> None:
        monkeypatch.setattr(
            discover,
            "BACKENDS",
            tuple(discover.Backend(cls, "fake_backend", cls) for cls, _ in entries),
        )

    return use


def test_discover_asks_every_driver_with_discovery():
    # The XLC2 shipped without its entry, so its boards never showed.
    drivers = set()
    for found in pkgutil.walk_packages(educelab.devices.__path__, "educelab.devices."):
        if ".app" in found.name or found.name.endswith("__main__"):
            continue
        module = importlib.import_module(found.name)
        for name, cls in inspect.getmembers(module, inspect.isclass):
            if (
                issubclass(cls, Device)
                and not name.startswith("_")
                and cls.__module__ == module.__name__
                and cls.discover.__func__ is not Device.discover.__func__
            ):
                drivers.add((module.__name__, name))
    listed = {(b.module, b.device_class) for b in discover.BACKENDS}
    assert drivers - listed == set()


def test_help_lists_subcommands(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    out = capsys.readouterr().out
    assert "discover" in out
    assert "simulate" in out


def test_discover_lists_found_devices(backends, capsys):
    backends(("FoundDevice", ""))
    assert main(["discover"]) == 0
    out = capsys.readouterr().out
    assert "FakeLight" in out
    assert "/dev/ttyACM0" in out
    assert "42" in out


def test_discover_reports_backends_missing_their_sdk(backends, capsys):
    backends(("MissingSdkDevice", ""), ("FoundDevice", ""))
    assert main(["discover"]) == 0
    out = capsys.readouterr().out
    assert "Not set up on this machine: MissingSdkDevice." in out
    assert "FakeLight" in out


def test_discover_reports_device_errors_and_continues(backends, capsys):
    backends(("BusyDevice", ""), ("FoundDevice", ""))
    assert main(["discover"]) == 0
    out = capsys.readouterr().out
    assert "ptpcamerad" in out
    assert "FakeLight" in out


def test_discover_reports_broken_backends_and_continues(backends, capsys):
    backends(("NoSuchClass", ""), ("FoundDevice", ""))
    assert main(["discover"]) == 0
    out = capsys.readouterr().out
    assert "NoSuchClass: discovery failed" in out
    assert "FakeLight" in out


def test_discover_with_nothing_found(backends, capsys):
    backends()
    assert main(["discover"]) == 0
    assert "No devices found" in capsys.readouterr().out


class TwoCameras(Device):
    @classmethod
    def discover(cls) -> list[DeviceInfo]:
        return [
            DeviceInfo(
                "fake",
                "Chameleon3 CM3-U3-50S5M",
                serial_number="20298452",
                vendor="Point Grey Research",
            ),
            DeviceInfo("fake", "Cam", address="usb:1-2", serial_number="7"),
        ]


class NothingFound(Device):
    @classmethod
    def discover(cls) -> list[DeviceInfo]:
        return []


def test_discover_prints_a_section_per_backend(backends, capsys):
    backends(("TwoCameras", ""), ("NothingFound", ""), ("MissingSdkDevice", ""))
    main(["discover"])
    sections = capsys.readouterr().out.strip().split("\n\n")
    assert [s.splitlines()[0] for s in sections] == [
        "TwoCameras: 2 found",
        "NothingFound: none found",
        "Not set up on this machine: MissingSdkDevice.",
    ]
    assert "el-devices setup check" in sections[2]


def test_discover_lists_unavailable_backends_on_one_line(backends, capsys):
    backends(("MissingSdkDevice", ""), ("MissingSdkDevice", ""))
    main(["discover"])
    out = capsys.readouterr().out
    assert "unavailable" not in out
    assert "Could not import" not in out
    assert out.count("Not set up on this machine") == 1


def test_discover_lines_devices_up_in_columns(backends, capsys):
    backends(("TwoCameras", ""))
    main(["discover"])
    header, first, second = capsys.readouterr().out.splitlines()[1:4]
    assert header.split() == ["VENDOR", "MODEL", "SERIAL", "ADDRESS"]
    for row in (first, second):
        assert row.startswith("  ")
    assert first.index("Chameleon3") == second.index("Cam") == header.index("MODEL")
    assert first.index("20298452") == second.index("7") == header.index("SERIAL")
    assert second.index("usb:1-2") == header.index("ADDRESS")


def test_discover_leaves_out_columns_no_device_has(backends, capsys):
    backends(("FoundDevice", ""))
    main(["discover"])
    header = capsys.readouterr().out.splitlines()[1]
    assert header.split() == ["MODEL", "SERIAL", "ADDRESS"]
    assert "FIRMWARE" not in header


def test_simulate_exercises_every_role(capsys):
    assert main(["simulate"]) == 0
    out = capsys.readouterr().out
    for role in ("light", "stage", "camera", "file-camera", "hub", "focus", "printer"):
        assert f"[{role}]" in out


def test_simulate_printer_reports_media_and_batch(capsys):
    assert main(["simulate", "printer"]) == 0
    out = capsys.readouterr().out
    assert "media: 12 mm tape, 64 dots printable" in out
    assert "printed 2 images (64x90), cut end" in out


def test_simulate_selected_roles(capsys):
    assert main(["simulate", "hub", "light"]) == 0
    out = capsys.readouterr().out
    assert "[hub]" in out and "[light]" in out
    assert "[stage]" not in out


def test_simulate_rejects_unknown_role(capsys):
    with pytest.raises(SystemExit) as info:
        main(["simulate", "laser"])
    assert info.value.code == 2


def test_discover_says_why_a_backend_is_unavailable_only_when_verbose(backends, capsys):
    backends(("MissingSdkDevice", ""))
    main(["discover"])
    quiet = capsys.readouterr().out
    assert "not_a_real_sdk_module" not in quiet
    assert "--verbose" in quiet
    main(["discover", "--verbose"])
    loud = capsys.readouterr().out
    assert "MissingSdkDevice: " in loud
    assert "not_a_real_sdk_module" in loud
