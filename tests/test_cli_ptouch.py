import sys

import numpy as np
import pytest

from educelab.devices.app.cli import main
from educelab.devices.app.ptouch import calibration_pattern
from educelab.devices.printers import ptouch
from fakes.ptouch import FakePTouch, FakeUsb


@pytest.fixture
def usb(monkeypatch):
    bus = FakeUsb(FakePTouch("A6G180619"))
    monkeypatch.setattr(ptouch, "load_usb", lambda: bus)
    return bus


def test_status_shows_the_printer_and_its_tape(usb, capsys):
    assert main(["ptouch"]) == 0
    out = capsys.readouterr().out
    assert "PT-1950/1960, serial A6G180619" in out
    assert "12 mm laminated tape" in out
    assert f"{ptouch.TAPE_GEOMETRY[12].dots} dots" in out


def test_status_without_a_cassette(usb, capsys):
    usb.printers[0].tape_mm = None
    assert main(["ptouch", "status"]) == 0
    assert "no tape loaded" in capsys.readouterr().out


def test_status_picks_a_printer_by_serial_number(usb, capsys):
    usb.printers.append(FakePTouch("B7H291720"))
    assert main(["ptouch", "status", "--serial-number", "B7H291720"]) == 0
    assert "serial B7H291720" in capsys.readouterr().out


def test_two_printers_need_a_serial_number(usb, capsys):
    usb.printers.append(FakePTouch("B7H291720"))
    assert main(["ptouch"]) == 1
    assert "serial_number" in capsys.readouterr().err


def test_list_shows_every_printer(usb, capsys):
    usb.printers.append(FakePTouch("B7H291720"))
    assert main(["ptouch", "list"]) == 0
    out = capsys.readouterr().out
    assert "A6G180619" in out and "B7H291720" in out
    assert all(not p.written for p in usb.printers)


def test_list_with_no_printers(usb, capsys):
    usb.printers.clear()
    assert main(["ptouch", "list"]) == 0
    assert "No PT-1950/1960" in capsys.readouterr().out


def test_test_prints_the_calibration_pattern_on_the_tape(usb, capsys):
    assert main(["ptouch", "test"]) == 0
    [job] = usb.printers[0].jobs
    tape = ptouch.TAPE_GEOMETRY[12]
    expected = calibration_pattern(tape.dots, ptouch.DPI)
    dots = job.pages[0].dots()
    assert np.array_equal(dots[tape.first_dot : tape.first_dot + tape.dots], expected)
    assert "50 mm" in capsys.readouterr().out


def test_test_without_a_cassette_fails(usb, capsys):
    usb.printers[0].tape_mm = None
    assert main(["ptouch", "test"]) == 1
    assert "no media" in capsys.readouterr().err
    assert usb.printers[0].jobs == []


def test_missing_pyusb_is_reported_without_a_traceback(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "usb", None)
    assert main(["ptouch"]) == 1
    assert "educelab-devices[usb]" in capsys.readouterr().err


def test_calibration_pattern_marks_edges_start_and_millimetres():
    pattern = calibration_pattern(80, 180.0, length_mm=50)
    assert pattern.dtype == np.bool_
    assert pattern.shape == (80, round(50 / 25.4 * 180))
    assert pattern[0].all() and pattern[-1].all()
    assert pattern[:, :4].all()
    ticks = [round(mm / 25.4 * 180) for mm in range(5, 50, 5)]
    for column in ticks:
        assert pattern[-2, column]
    long_ticks = [round(mm / 25.4 * 180) for mm in (10, 20, 30, 40)]
    short_ticks = [round(mm / 25.4 * 180) for mm in (5, 15, 25, 35, 45)]
    for column in long_ticks:
        assert pattern[80 // 3, column]
    for column in short_ticks:
        assert not pattern[80 // 3, column]
