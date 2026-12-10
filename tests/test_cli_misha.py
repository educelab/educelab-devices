import pytest

from educelab.devices import _serial
from educelab.devices._serial import PortInfo, SerialTransport
from educelab.devices.app.cli import main
from educelab.devices.lights import misha
from fakes.misha import MishaFirmware
from fakes.serial_port import ScriptedSerial

PANEL = PortInfo(
    "/dev/cu.usbserial-MISHA_2108d7a8",
    vid=0x10C4,
    pid=0xEA60,
    serial_number="MISHA_2108d7a8",
)


@pytest.fixture
def panel(monkeypatch):
    firmware = MishaFirmware()
    fake = ScriptedSerial(respond=firmware)
    monkeypatch.setattr(misha, "HANDSHAKE_TIMEOUT_S", 0.05)
    monkeypatch.setattr(_serial, "list_ports", lambda: [PANEL])
    monkeypatch.setattr(
        misha,
        "_default_transport",
        lambda port: SerialTransport(
            port, baudrate=9600, timeout=0.05, opener=fake.open
        ),
    )
    return fake, firmware


def test_steps_through_every_band_and_turns_off(panel, capsys):
    fake, firmware = panel
    assert main(["misha", "--dwell", "0"]) == 0
    out = capsys.readouterr().out
    assert "MISHA_2108d7a8" in out
    assert "firmware 2.0.0" in out
    assert "365nm" in out and "940nm" in out
    lit = [line for line in fake.written if line.endswith(",25")]
    assert lit == [f"{nm},25" for nm in misha.WAVELENGTHS_NM]
    assert fake.written[-1] == "OFF"
    assert firmware.lit == (0, 0)


def test_reports_what_was_lit_before(panel, capsys):
    _, firmware = panel
    firmware.lit = (450, 50)
    main(["misha", "--dwell", "0"])
    assert "450nm at 50%" in capsys.readouterr().out


def test_selects_a_panel_by_serial_number(panel, capsys):
    assert main(["misha", "--dwell", "0", "--serial-number", "misha_2108d7a8"]) == 0


def test_port_and_serial_number_are_exclusive(capsys):
    with pytest.raises(SystemExit) as info:
        main(["misha", "--port", "COM3", "--serial-number", "MISHA_2108d7a8"])
    assert info.value.code == 2


def test_readback_mismatch_fails(panel, capsys):
    _, firmware = panel
    real = firmware.__call__

    def stuck(line):
        replies = real(line)
        if line == "STATE":
            return ["OK 0,0"]
        return replies

    panel[0].respond = stuck
    assert main(["misha", "--dwell", "0"]) == 1
    assert "read back" in capsys.readouterr().out


def test_missing_panel_is_reported(monkeypatch, capsys):
    monkeypatch.setattr(_serial, "list_ports", list)
    assert main(["misha", "--dwell", "0"]) == 1
    assert "no named MISHA" in capsys.readouterr().err


@pytest.mark.parametrize("level", ["0", "0.004", "1.5", "x"])
def test_level_must_be_a_fraction_above_zero(level, capsys):
    with pytest.raises(SystemExit) as info:
        main(["misha", "--level", level])
    assert info.value.code == 2


@pytest.mark.parametrize("dwell", ["-1", "x"])
def test_dwell_must_be_zero_or_more_seconds(dwell, capsys):
    with pytest.raises(SystemExit) as info:
        main(["misha", "--dwell", dwell])
    assert info.value.code == 2


VISNIR_PANEL = PortInfo(
    "/dev/cu.usbserial-MISHA_VISNIR_1a2b3c4d",
    vid=0x10C4,
    pid=0xEA60,
    serial_number="MISHA_VISNIR_1a2b3c4d",
)


@pytest.fixture
def visnir_panel(monkeypatch):
    firmware = MishaFirmware("visnir")
    fake = ScriptedSerial(respond=firmware)
    monkeypatch.setattr(misha, "HANDSHAKE_TIMEOUT_S", 0.05)
    monkeypatch.setattr(_serial, "list_ports", lambda: [VISNIR_PANEL])
    monkeypatch.setattr(
        misha,
        "_default_transport",
        lambda port: SerialTransport(
            port, baudrate=9600, timeout=0.05, opener=fake.open
        ),
    )
    return fake, firmware


def test_a_visnir_panel_is_checked_as_one(visnir_panel, capsys):
    fake, firmware = visnir_panel
    assert main(["misha", "--dwell", "0"]) == 0
    out = capsys.readouterr().out
    assert "MISHA VIS-NIR at" in out
    assert "white at 25%: ok" in out
    lit = [line for line in fake.written if line.endswith(",25")]
    keys = [str(nm) for nm in misha.VISNIR_WAVELENGTHS_NM] + ["WHITE"]
    assert lit == [f"{key},25" for key in keys]
    assert firmware.lit == (0, 0)


def test_a_visnir_serial_number_picks_the_visnir_class(visnir_panel, capsys):
    args = ["misha", "--dwell", "0", "--serial-number", "misha_visnir_1a2b3c4d"]
    assert main(args) == 0
    assert "MISHA VIS-NIR at" in capsys.readouterr().out


def test_visnir_flag_picks_the_visnir_class_for_a_port(visnir_panel, capsys):
    assert main(["misha", "--dwell", "0", "--port", "COM7", "--visnir"]) == 0
    assert "MISHA VIS-NIR at COM7" in capsys.readouterr().out


def test_a_port_is_opened_as_an_original_panel_and_never_retried(visnir_panel, capsys):
    fake, _ = visnir_panel
    assert main(["misha", "--dwell", "0", "--port", "COM7"]) == 1
    err = capsys.readouterr().err
    assert "VIS-NIR" in err and "add --visnir" in err
    assert "reflash" in err
    assert "MishaVisNirLight" not in err
    assert fake.written == ["ID"]


def test_visnir_flag_on_an_original_panel_says_to_leave_it_out(panel, capsys):
    fake, _ = panel
    assert main(["misha", "--dwell", "0", "--port", "COM7", "--visnir"]) == 1
    err = capsys.readouterr().err
    assert "leave out --visnir" in err and "reflash" in err
    assert fake.written == ["ID"]


def test_a_visnir_name_on_an_original_panel_points_to_the_port(
    panel, monkeypatch, capsys
):
    fake, _ = panel
    monkeypatch.setattr(_serial, "list_ports", lambda: [VISNIR_PANEL])
    assert main(["misha", "--dwell", "0"]) == 1
    err = capsys.readouterr().err
    assert "serial number" in err and "--port" in err
    assert "--visnir" not in err
    assert fake.written == ["ID"]


def test_panels_of_both_led_sets_need_a_serial_number(
    visnir_panel, monkeypatch, capsys
):
    fake, _ = visnir_panel
    monkeypatch.setattr(_serial, "list_ports", lambda: [PANEL, VISNIR_PANEL])
    assert main(["misha", "--dwell", "0"]) == 1
    err = capsys.readouterr().err
    assert "MISHA_2108d7a8" in err and "MISHA_VISNIR_1a2b3c4d" in err
    assert "--serial-number" in err
    assert fake.written == []


@pytest.mark.parametrize("name", ["MISHA-VISNIR-1a2b", "misha_visnir_1a2b3c4d"])
def test_any_named_visnir_panel_is_checked_as_one(
    visnir_panel, monkeypatch, capsys, name
):
    port = PortInfo("/dev/cu.usbserial-150", vid=0x10C4, pid=0xEA60, serial_number=name)
    monkeypatch.setattr(_serial, "list_ports", lambda: [port])
    assert main(["misha", "--dwell", "0"]) == 0
    assert main(["misha", "--dwell", "0", "--serial-number", name]) == 0
    assert "MISHA VIS-NIR at" in capsys.readouterr().out


def test_help_names_both_led_sets(capsys):
    with pytest.raises(SystemExit):
        main(["misha", "--help"])
    out = capsys.readouterr().out
    assert "--visnir" in out
    assert "VIS-NIR" in out and "original" in out
