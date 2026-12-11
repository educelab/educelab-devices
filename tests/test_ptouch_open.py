"""Discovering, opening and closing the PT-1950/1960, and loading pyusb."""

import errno
import subprocess
import sys

import numpy as np
import pytest

from educelab.devices import DeviceInfo
from educelab.devices.errors import (
    DeviceBusy,
    DeviceError,
    DeviceNotFound,
    NotConnected,
    PrintError,
)
from educelab.devices.printers import ptouch
from educelab.devices.printers.ptouch import PTouchPrinter
from fakes.ptouch import FakePTouch, FakeUsb


@pytest.fixture
def on(monkeypatch):
    """Pretend to run on a platform: on("linux"), on("darwin"), on("win32")."""

    def set_platform(platform: str) -> None:
        monkeypatch.setattr(ptouch.sys, "platform", platform)

    return set_platform


@pytest.fixture
def usb(monkeypatch):
    """A fake bus that `load_usb()` returns, as `discover()` uses it."""
    bus = FakeUsb()
    monkeypatch.setattr(ptouch, "load_usb", lambda: bus)
    return bus


def test_importing_the_driver_does_not_import_pyusb():
    code = (
        "import sys; import educelab.devices.printers.ptouch; "
        "assert 'usb' not in sys.modules"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_missing_pyusb_names_the_extra(monkeypatch):
    monkeypatch.setitem(sys.modules, "usb", None)
    with pytest.raises(ImportError, match=r"educelab-devices\[usb\]"):
        ptouch.load_usb()


def test_discover_lists_printers_by_serial_without_sending_anything(usb):
    first, second = FakePTouch("A6G180619"), FakePTouch("B7H291720")
    usb.printers += [first, second]
    assert PTouchPrinter.discover() == [
        DeviceInfo(
            backend="ptouch",
            model="PT-1950/1960",
            serial_number=serial,
            vendor="Brother",
        )
        for serial in ("A6G180619", "B7H291720")
    ]
    assert first.written == second.written == b""
    assert not first.claimed and not second.configured


def test_discover_lists_a_printer_whose_serial_cant_be_read(usb):
    printer = FakePTouch()
    printer.serial_readable = False
    usb.printers.append(printer)
    [info] = PTouchPrinter.discover()
    assert info.serial_number is None


def test_discover_finds_nothing_on_an_empty_bus(usb):
    assert PTouchPrinter.discover() == []


def test_serial_number_picks_the_printer():
    first, second = FakePTouch("A"), FakePTouch("B")
    with PTouchPrinter("B", usb=FakeUsb(first, second)) as printer:
        assert printer.info.serial_number == "B"
    assert second.status_requests and not first.status_requests


def test_two_printers_and_no_serial_number_refuses_to_guess():
    with pytest.raises(DeviceNotFound, match="A, B"):
        PTouchPrinter(usb=FakeUsb(FakePTouch("A"), FakePTouch("B"))).open()


def test_no_printer_raises_device_not_found():
    with pytest.raises(DeviceNotFound, match="04f9:2019"):
        PTouchPrinter(usb=FakeUsb()).open()


def test_unknown_serial_number_raises_device_not_found():
    with pytest.raises(DeviceNotFound, match="XYZ"):
        PTouchPrinter("XYZ", usb=FakeUsb(FakePTouch("A"))).open()


def test_unreadable_serial_number_points_at_permissions(on):
    on("linux")
    printer = FakePTouch("A")
    printer.serial_readable = False
    with pytest.raises(DeviceError, match="udev"):
        PTouchPrinter("A", usb=FakeUsb(printer)).open()


def test_open_claims_the_interface_and_reads_status():
    fake = FakePTouch()
    with PTouchPrinter(usb=FakeUsb(fake)) as printer:
        assert fake.configured and fake.claimed
        assert fake.status_requests >= 1
        assert printer.info.serial_number == "A6G180619"
    assert not fake.claimed


def test_close_disposes_of_the_device():
    fake = FakePTouch()
    usb = FakeUsb(fake)
    with PTouchPrinter(usb=usb):
        pass
    assert usb.disposed == [fake]


def test_open_clears_a_latched_communication_error():
    fake = FakePTouch()
    fake.latched_error2 = 0x04
    with PTouchPrinter(usb=FakeUsb(fake)) as printer:
        assert printer.media() is not None
    assert fake.latched_error2 == 0


def test_open_with_no_cassette_clears_a_latched_communication_error():
    fake = FakePTouch(tape_mm=None)
    fake.latched_error2 = 0x04
    with PTouchPrinter(usb=FakeUsb(fake)) as printer:
        assert printer.media() is None


def test_empty_packets_are_polled_not_spun_on():
    fake = FakePTouch()
    with PTouchPrinter(usb=FakeUsb(fake)) as printer:
        before = fake.reads
        assert printer.media() is not None
        assert fake.reads - before < 30


def test_a_printer_whose_idle_reads_time_out_also_works():
    fake = FakePTouch()
    fake.empty_when_idle = False
    with PTouchPrinter(usb=FakeUsb(fake)) as printer:
        assert printer.media() is not None
        printer.print([np.ones((8, 20), dtype=bool)])
    assert len(fake.jobs) == 1


def test_open_without_a_cassette_succeeds():
    with PTouchPrinter(usb=FakeUsb(FakePTouch(tape_mm=None))) as printer:
        assert printer.media() is None


def test_open_raises_on_a_printer_error_and_releases_the_printer():
    fake = FakePTouch()
    fake.error1 = 0x04  # cutter jam
    usb = FakeUsb(fake)
    printer = PTouchPrinter(usb=usb)
    with pytest.raises(PrintError, match="cutter jam"):
        printer.open()
    assert not printer.is_open
    assert not fake.claimed and usb.disposed == [fake]


def test_linux_detaches_usblp_before_claiming(on):
    on("linux")
    fake = FakePTouch()
    fake.kernel_driver_active = True
    with PTouchPrinter(usb=FakeUsb(fake)):
        assert fake.detached == 1 and fake.claimed


def test_macos_leaves_the_kernel_driver_alone(on):
    on("darwin")
    fake = FakePTouch()
    fake.kernel_driver_active = True
    with PTouchPrinter(usb=FakeUsb(fake)):
        assert fake.detached == 0


@pytest.mark.parametrize("call", ["set_configuration", "claim_interface"])
@pytest.mark.parametrize("code", [errno.EACCES, errno.EPERM])
def test_permission_failure_names_the_udev_rule(on, call, code):
    on("linux")
    fake = FakePTouch()
    fake.fail[call] = code
    with pytest.raises(DeviceError, match="udev rule for 04f9:2019") as raised:
        PTouchPrinter(usb=FakeUsb(fake)).open()
    assert "pt-1950/index.md" in str(raised.value)


def test_access_failure_on_macos_doesnt_name_the_udev_rule(on):
    on("darwin")
    fake = FakePTouch()
    fake.fail["claim_interface"] = errno.EACCES
    with pytest.raises(DeviceError, match="another program") as raised:
        PTouchPrinter(usb=FakeUsb(fake)).open()
    assert "udev" not in str(raised.value)


def test_permission_failure_detaching_usblp_names_the_udev_rule(on):
    on("linux")
    fake = FakePTouch()
    fake.kernel_driver_active = True
    fake.fail["detach_kernel_driver"] = errno.EACCES
    with pytest.raises(DeviceError, match="udev"):
        PTouchPrinter(usb=FakeUsb(fake)).open()


def test_busy_interface_raises_device_busy(on):
    on("linux")
    fake = FakePTouch()
    fake.fail["claim_interface"] = errno.EBUSY
    with pytest.raises(DeviceBusy, match="CUPS"):
        PTouchPrinter(usb=FakeUsb(fake)).open()


def test_unplugged_printer_raises_not_connected():
    fake = FakePTouch()
    fake.fail["set_configuration"] = errno.ENODEV
    with pytest.raises(NotConnected):
        PTouchPrinter(usb=FakeUsb(fake)).open()


def test_windows_failure_explains_the_brother_driver(on):
    on("win32")
    fake = FakePTouch()
    fake.fail["set_configuration"] = errno.EACCES
    with pytest.raises(DeviceError, match="Brother's Windows driver"):
        PTouchPrinter(usb=FakeUsb(fake)).open()


def test_missing_libusb_says_how_to_install_it(on):
    on("linux")
    usb = FakeUsb(FakePTouch())
    usb.default_backend = False
    with pytest.raises(ImportError, match="libusb"):
        PTouchPrinter(usb=usb).open()


def test_macos_finds_homebrews_libusb(on, monkeypatch):
    on("darwin")
    usb = FakeUsb(FakePTouch())
    usb.default_backend = False
    path = "/opt/homebrew/lib/libusb-1.0.dylib"
    usb.libraries.add(path)
    monkeypatch.setattr(ptouch.os.path, "exists", lambda p: p == path)
    with PTouchPrinter(usb=usb):
        pass
    assert usb.find_backends[-1] == f"libusb at {path}"


def test_macos_uses_the_default_libusb_when_found(on):
    on("darwin")
    usb = FakeUsb(FakePTouch())
    with PTouchPrinter(usb=usb):
        pass
    assert usb.find_backends[-1] is None
