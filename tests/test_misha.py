import pytest

from contracts import LightContract
from educelab.devices import _serial
from educelab.devices._serial import PortInfo, SerialTransport
from educelab.devices.device import DeviceInfo
from educelab.devices.errors import (
    CommandRejected,
    DeviceError,
    DeviceNotFound,
    DeviceTimeout,
)
from educelab.devices.lights import ChannelConcurrency, misha
from educelab.devices.lights.misha import MishaLight, MishaVisNirLight
from fakes.misha import IDENTITY, VISNIR_IDENTITY, MishaFirmware
from fakes.serial_port import ScriptedSerial


@pytest.fixture(autouse=True)
def quick_handshake(monkeypatch):
    monkeypatch.setattr(misha, "HANDSHAKE_TIMEOUT_S", 0.05)


def make_transport(fake, port="/dev/ttyMISHA"):
    return SerialTransport(port, baudrate=9600, timeout=0.05, opener=fake.open)


def make_light(fake, port="/dev/ttyMISHA"):
    return MishaLight(port, transport=make_transport(fake, port))


def opened(fake):
    light = make_light(fake)
    light.open()
    return light


def scripted(*steps):
    """A panel that opens with everything off, then expects ``steps``."""
    return ScriptedSerial([("ID", [IDENTITY]), ("STATE", ["OK 0,0"]), *steps])


def emulated(firmware=None):
    """A panel running emulated firmware, and the firmware."""
    firmware = firmware or MishaFirmware()
    return ScriptedSerial(respond=firmware), firmware


class TestMishaContract(LightContract):
    @pytest.fixture(autouse=True)
    def no_ports(self, monkeypatch):
        monkeypatch.setattr(_serial, "list_ports", list)

    @pytest.fixture
    def make_device(self):
        return lambda: make_light(emulated()[0])


class TestMishaVisNirContract(LightContract):
    @pytest.fixture(autouse=True)
    def no_ports(self, monkeypatch):
        monkeypatch.setattr(_serial, "list_ports", list)

    @pytest.fixture
    def make_device(self):
        return lambda: make_visnir(emulated(MishaFirmware("visnir"))[0])


def test_firmware_emulation_matches_the_documented_protocol():
    firmware = MishaFirmware()
    assert firmware("600,50") == ["ERR unknown wavelength"]
    assert firmware("590,101") == ["ERR intensity out of range"]
    assert firmware("590,") == ["ERR invalid command"]
    firmware("590,50")
    firmware("420,0")
    assert firmware("STATE") == ["OK 590,50"]
    firmware("OFF")
    assert firmware("STATE") == ["OK 0,0"]


def test_original_firmware_emulation_knows_no_visnir_keys():
    firmware = MishaFirmware()
    assert firmware("1040,50") == ["ERR unknown wavelength"]
    assert firmware("WHITE,50") == ["ERR invalid command"]


def test_visnir_firmware_emulation_matches_the_documented_protocol():
    firmware = MishaFirmware("visnir")
    assert firmware("ID") == [VISNIR_IDENTITY]
    for nm in (365, 385, 395):
        assert firmware(f"{nm},50") == ["ERR unknown wavelength"]
    assert firmware("FOO,50") == ["ERR invalid command"]
    assert firmware("1040,50") == ["OK"]
    assert firmware("STATE") == ["OK 1040,50"]
    assert firmware("white , 40") == ["OK"]
    assert firmware("STATE") == ["OK WHITE,40"]
    assert firmware("1040,0") == ["OK"]
    assert firmware("STATE") == ["OK WHITE,40"]
    assert firmware("WHITE,101") == ["ERR intensity out of range"]
    assert firmware("White,0") == ["OK"]
    assert firmware("STATE") == ["OK 0,0"]
    firmware("420,10")
    assert firmware("0,0") == ["OK"]
    assert firmware.lit == (0, 0)


# Opening


def test_open_identifies_the_board_and_reads_its_state():
    fake = scripted()
    light = opened(fake)
    fake.assert_done()
    assert light.info.firmware_version == "2.0.0"
    assert light.info.address == "/dev/ttyMISHA"
    assert light.hardware_version == "1.1"


def test_open_leaves_a_lit_band_on():
    fake, firmware = emulated()
    firmware.lit = (450, 50)
    light = opened(fake)
    assert light.level("450nm") == 0.5
    assert fake.written == ["ID", "STATE", "STATE"]


def test_open_skips_chatter_and_ignores_name_case():
    fake = ScriptedSerial(
        [("ID", ["booting", " misha led panels , 1.1 , 2.1.0 "]), ("STATE", ["OK 0,0"])]
    )
    assert opened(fake).info.firmware_version == "2.1.0"


def test_default_transport_uses_the_misha_port_settings():
    transport = MishaLight("COM3")._transport
    assert (transport.port, transport.baudrate) == ("COM3", misha.BAUD_RATE)
    assert transport.reset_settle == misha.RESET_SETTLE_S


@pytest.mark.parametrize(
    "replies",
    [[], ["XLC2,1.0,1.0.0"], ["MISHA LED Panels,2.0.0"], ["470,75"]],
    ids=["silent", "other board", "two fields", "echo"],
)
def test_open_fails_unless_a_misha_answers(replies):
    fake = ScriptedSerial([("ID", replies)])
    with pytest.raises(DeviceNotFound, match="ttyMISHA") as raised:
        opened(fake)
    assert not fake.is_open
    assert "no MISHA panel answered" in str(raised.value)
    assert "9 V supply" in str(raised.value)


@pytest.mark.parametrize("version", ["1.0.0", "1.9", "dev"])
def test_open_refuses_old_or_unknown_firmware(version):
    fake = ScriptedSerial([("ID", [f"MISHA LED Panels,1.1,{version}"])])
    light = make_light(fake)
    with pytest.raises(DeviceError, match="firmware/misha") as raised:
        light.open()
    assert not isinstance(raised.value, DeviceNotFound)
    assert not light.is_open
    assert not fake.is_open


@pytest.mark.parametrize("state", ["OK banana", "OK 600,50", "OK 450,150", "OK"])
def test_open_rejects_a_state_it_cannot_read(state):
    fake = ScriptedSerial([("ID", [IDENTITY]), ("STATE", [state])])
    with pytest.raises(DeviceError, match="state"):
        opened(fake)
    assert not fake.is_open


def test_open_fails_when_the_port_is_missing():
    with pytest.raises(DeviceNotFound):
        opened(ScriptedSerial(present=False))


# Levels


def test_channels_are_the_sixteen_bands():
    light = make_light(ScriptedSerial())
    assert [c.id for c in light.channels][:3] == ["365nm", "385nm", "395nm"]
    assert len(light.channels) == 16
    assert light.channels[-1].wavelength_nm == 940.0


def test_set_level_sends_percent_and_waits_for_ok():
    fake = scripted(("450,50", ["OK"]), ("940,26", ["OK"]), ("365,0", ["OK"]))
    light = opened(fake)
    light.set_level("450nm", 0.5)
    light.set_level("940nm", 0.256)
    light.set_level("365nm", 0.0)
    fake.assert_done()


def test_levels_that_round_to_zero_are_sent_as_one_percent():
    fake = scripted(("450,100", ["OK"]), ("940,1", ["OK"]))
    light = opened(fake)
    light.set_level("450nm", 1.0)
    light.set_level("940nm", 0.004)
    fake.assert_done()


def test_tiny_level_turns_the_lit_band_off():
    fake, _ = emulated()
    light = opened(fake)
    light.set_level("450nm", 1.0)
    light.set_level("940nm", 0.004)
    assert light.level("450nm") == 0.0
    assert light.level("940nm") == 0.01


def test_level_reads_the_panel():
    fake, firmware = emulated()
    light = opened(fake)
    light.set_level("940nm", 0.256)
    assert light.level("940nm") == 0.26
    firmware.lit = (365, 10)
    assert light.level("365nm") == 0.1
    assert light.level("940nm") == 0.0


def test_lighting_a_band_turns_the_others_off():
    light = opened(emulated()[0])
    light.set_level("450nm", 0.5)
    light.set_level("365nm", 1.0)
    assert light.level("365nm") == 1.0
    assert light.level("450nm") == 0.0


def test_turning_off_an_unlit_band_leaves_the_lit_one_alone():
    light = opened(emulated()[0])
    light.set_level("450nm", 0.5)
    light.set_level("365nm", 0.0)
    assert light.level("450nm") == 0.5
    light.set_level("450nm", 0.0)
    assert light.level("450nm") == 0.0


def test_all_off_sends_off():
    fake = scripted(("OFF", ["OK"]))
    opened(fake).all_off()
    fake.assert_done()


def test_err_raises_command_rejected():
    light = opened(scripted(("365,100", ["ERR unknown wavelength"])))
    with pytest.raises(CommandRejected, match="unknown wavelength"):
        light.set_level("365nm", 1.0)


def test_silence_raises_device_timeout():
    light = opened(scripted(("450,50", [])))
    with pytest.raises(DeviceTimeout):
        light.set_level("450nm", 0.5)


def test_unexpected_reply_raises_device_error():
    light = opened(scripted(("450,50", ["Invalid command"])))
    with pytest.raises(DeviceError, match="Invalid command"):
        light.set_level("450nm", 0.5)


def test_a_late_reply_is_not_mistaken_for_the_next_one():
    fake = scripted(("450,50", []), ("365,100", ["ERR unknown wavelength"]))
    light = opened(fake)
    with pytest.raises(DeviceTimeout):
        light.set_level("450nm", 0.5)
    fake.queue("OK")
    with pytest.raises(CommandRejected):
        light.set_level("365nm", 1.0)


def test_unknown_band_is_rejected_before_sending():
    fake = scripted()
    light = opened(fake)
    with pytest.raises(KeyError):
        light.set_level("600nm", 0.5)
    assert fake.written == ["ID", "STATE"]


# The VIS-NIR LED set


def make_visnir(fake, port="/dev/ttyMISHA"):
    return MishaVisNirLight(port, transport=make_transport(fake, port))


def opened_visnir(fake):
    light = make_visnir(fake)
    light.open()
    return light


def scripted_visnir(*steps):
    """A VIS-NIR panel that opens with everything off, then expects ``steps``."""
    return ScriptedSerial([("ID", [VISNIR_IDENTITY]), ("STATE", ["OK 0,0"]), *steps])


def test_visnir_channels_are_its_bands_in_order():
    light = make_visnir(ScriptedSerial())
    expected = [f"{nm}nm" for nm in misha.VISNIR_WAVELENGTHS_NM] + ["white"]
    assert [c.id for c in light.channels] == expected
    assert expected[0] == "420nm" and expected[-2] == "1040nm"
    assert light.channels[-2].wavelength_nm == 1040.0
    assert light.channels[-1].wavelength_nm is None
    assert light.concurrency is ChannelConcurrency.EXCLUSIVE


def test_visnir_info_names_its_backend_and_model():
    light = opened_visnir(scripted_visnir())
    info = light.info
    assert (info.backend, info.model) == ("misha-visnir", "MISHA VIS-NIR")
    assert info.firmware_version == "2.1.0"
    assert light.hardware_version == "1.1"
    assert repr(light) == "<MishaVisNirLight /dev/ttyMISHA>"


def test_visnir_sends_band_keys():
    fake = scripted_visnir(
        ("1040,50", ["OK"]), ("WHITE,40", ["OK"]), ("WHITE,0", ["OK"])
    )
    light = opened_visnir(fake)
    light.set_level("1040nm", 0.5)
    light.set_level("white", 0.4)
    light.set_level("white", 0.0)
    fake.assert_done()


def test_visnir_reads_the_lit_band_by_key():
    fake, firmware = emulated(MishaFirmware("visnir"))
    light = opened_visnir(fake)
    light.set_level("1040nm", 0.5)
    assert light.level("1040nm") == 0.5
    light.set_level("white", 0.4)
    assert light.level("white") == 0.4
    assert light.level("1040nm") == 0.0
    firmware.lit = (420, 10)
    assert light.level("420nm") == 0.1
    assert light.level("white") == 0.0


def test_visnir_has_no_ultraviolet_bands():
    fake = scripted_visnir()
    light = opened_visnir(fake)
    with pytest.raises(KeyError):
        light.set_level("365nm", 0.5)
    assert fake.written == ["ID", "STATE"]


@pytest.mark.parametrize(
    ("make", "identity", "right_class"),
    [
        (make_light, VISNIR_IDENTITY, "MishaVisNirLight"),
        (make_visnir, IDENTITY, "MishaLight"),
        (make_visnir, "MISHA LED Panels,1.1,1.0.0", "MishaLight"),
    ],
    ids=["visnir panel as original", "original panel as visnir", "old original"],
)
def test_opening_the_other_led_set_is_refused(make, identity, right_class):
    fake = ScriptedSerial([("ID", [identity])])
    light = make(fake)
    with pytest.raises(DeviceError, match=right_class) as raised:
        light.open()
    assert not isinstance(raised.value, DeviceNotFound)
    assert raised.value.led_class.__name__ == right_class
    assert fake.written == ["ID"]
    assert not fake.is_open
    assert not light.is_open


def test_visnir_needs_firmware_2_1_0():
    fake = ScriptedSerial([("ID", ["MISHA LED Panels (VIS-NIR),1.1,2.0.9"])])
    with pytest.raises(DeviceError, match="needs 2.1.0 or newer"):
        opened_visnir(fake)
    assert not fake.is_open


@pytest.mark.parametrize("state", ["OK 365,50", "OK BLUE,50", "OK WHITE,101"])
def test_visnir_rejects_a_state_it_cannot_read(state):
    fake = ScriptedSerial([("ID", [VISNIR_IDENTITY]), ("STATE", [state])])
    with pytest.raises(DeviceError, match="state"):
        opened_visnir(fake)


# Closing


def test_close_turns_everything_off():
    fake = scripted(("OFF", ["OK"]))
    light = opened(fake)
    light.close()
    fake.assert_done()
    assert not fake.is_open


def test_close_after_unplugging_still_closes(caplog):
    fake = scripted()
    light = opened(fake)
    fake.unplug()
    light.close()
    assert not light.is_open
    assert "could not turn off" in caplog.text


# Discovery and finding a panel without a port

NAMED = PortInfo(
    "/dev/cu.usbserial-110",
    vid=0x10C4,
    pid=0xEA60,
    serial_number="MISHA_3f9a2c7e",
    description="MISHA LED Panels",
)
OTHER_NAMED = PortInfo(
    "/dev/cu.usbserial-120", vid=0x10C4, pid=0xEA60, serial_number="MISHA_b81d04aa"
)
UNNAMED = PortInfo(
    "/dev/cu.usbserial-130",
    vid=0x10C4,
    pid=0xEA60,
    serial_number="c6f2674f1fc0ef1181095c04cce47fdf",
    description="CP2102N USB to UART Bridge Controller",
)
ARDUINO = PortInfo("/dev/cu.usbmodem1", vid=0x2341, pid=0x0043, serial_number="MISHA")
VISNIR = PortInfo(
    "/dev/cu.usbserial-150",
    vid=0x10C4,
    pid=0xEA60,
    serial_number="MISHA_VISNIR_1a2b3c4d",
    description="MISHA LED Panels (VIS-NIR)",
)


def attach(monkeypatch, boards):
    """Attach ``boards``, a mapping of PortInfo to the ScriptedSerial behind it."""
    by_device = {port.device: fake for port, fake in boards.items()}
    monkeypatch.setattr(_serial, "list_ports", lambda: list(boards))
    monkeypatch.setattr(
        misha,
        "_default_transport",
        lambda port: make_transport(by_device[port], port),
    )
    return boards


def untouched():
    return ScriptedSerial(respond=MishaFirmware())


def test_discover_lists_named_panels_without_opening_anything(monkeypatch):
    boards = attach(
        monkeypatch,
        {
            NAMED: untouched(),
            OTHER_NAMED: untouched(),
            UNNAMED: untouched(),
            ARDUINO: untouched(),
        },
    )
    assert MishaLight.discover() == [
        DeviceInfo("misha", "MISHA", NAMED.device, "MISHA_3f9a2c7e"),
        DeviceInfo("misha", "MISHA", OTHER_NAMED.device, "MISHA_b81d04aa"),
    ]
    assert all(fake.opened_with is None for fake in boards.values())


def test_open_without_a_port_uses_the_only_named_panel(monkeypatch):
    panel = untouched()
    boards = attach(
        monkeypatch, {UNNAMED: untouched(), ARDUINO: untouched(), NAMED: panel}
    )
    light = MishaLight()
    assert light.info.address is None
    light.open()
    assert light.info.address == NAMED.device
    assert light.info.serial_number == "MISHA_3f9a2c7e"
    assert NAMED.device in repr(light)
    assert panel.written == ["ID", "STATE"]
    assert [fake.opened_with is None for fake in boards.values()] == [True, True, False]


def test_open_without_a_port_names_the_choices_when_several_match(monkeypatch):
    boards = attach(monkeypatch, {NAMED: untouched(), OTHER_NAMED: untouched()})
    with pytest.raises(
        DeviceError, match="MISHA_3f9a2c7e.*MISHA_b81d04aa.*serial_number="
    ):
        MishaLight().open()
    assert all(fake.opened_with is None for fake in boards.values())


def test_open_without_a_port_fails_when_no_named_panel_is_attached(monkeypatch):
    attach(monkeypatch, {UNNAMED: untouched(), ARDUINO: untouched()})
    with pytest.raises(DeviceNotFound, match="port="):
        MishaLight().open()


def test_serial_number_picks_a_panel_named_or_not(monkeypatch):
    attach(
        monkeypatch,
        {NAMED: untouched(), OTHER_NAMED: untouched(), UNNAMED: untouched()},
    )
    with MishaLight(serial_number="misha_b81d04aa") as light:
        assert light.info.address == OTHER_NAMED.device
    with MishaLight(serial_number=UNNAMED.serial_number) as light:
        assert light.info.address == UNNAMED.device


def test_serial_number_must_match_exactly(monkeypatch):
    attach(monkeypatch, {NAMED: untouched()})
    with pytest.raises(DeviceNotFound, match="MISHA_3f9a2c7"):
        MishaLight(serial_number="MISHA_3f9a2c7").open()


def test_port_and_serial_number_are_exclusive():
    with pytest.raises(ValueError):
        MishaLight("COM3", serial_number="MISHA_3f9a2c7e")


def test_reopening_without_a_port_finds_a_replugged_panel(monkeypatch):
    attach(monkeypatch, {NAMED: untouched()})
    light = MishaLight()
    light.open()
    light.close()
    replugged = PortInfo(
        "/dev/cu.usbserial-140", vid=0x10C4, pid=0xEA60, serial_number="MISHA_3f9a2c7e"
    )
    attach(monkeypatch, {replugged: untouched()})
    light.open()
    assert light.info.address == replugged.device


def test_a_named_port_that_does_not_identify_fails(monkeypatch):
    attach(monkeypatch, {NAMED: ScriptedSerial([("ID", ["XLC2,1,1"])])})
    with pytest.raises(DeviceNotFound, match="usbserial-110"):
        MishaLight().open()


def test_reopening_without_a_port_sticks_to_the_panel_it_found(monkeypatch):
    attach(monkeypatch, {NAMED: untouched()})
    light = MishaLight()
    light.open()
    light.close()
    attach(monkeypatch, {OTHER_NAMED: untouched()})
    with pytest.raises(DeviceNotFound, match="MISHA_3f9a2c7e"):
        light.open()


def test_each_led_set_discovers_only_its_own_panels(monkeypatch):
    attach(
        monkeypatch,
        {NAMED: untouched(), VISNIR: untouched(), UNNAMED: untouched()},
    )
    assert [info.serial_number for info in MishaLight.discover()] == ["MISHA_3f9a2c7e"]
    assert MishaVisNirLight.discover() == [
        DeviceInfo(
            "misha-visnir", "MISHA VIS-NIR", VISNIR.device, "MISHA_VISNIR_1a2b3c4d"
        )
    ]


@pytest.mark.parametrize(
    ("name", "led_set"),
    [
        ("MISHA_3f9a2c7e", MishaLight),
        ("MISHA_VISNIR_1a2b3c4d", MishaVisNirLight),
        ("misha_visnir_1a2b3c4d", MishaVisNirLight),
        ("MISHA-VISNIR-1a2b", MishaVisNirLight),
        ("VISNIR_MISHA_1a2b", MishaVisNirLight),
    ],
)
def test_every_named_panel_belongs_to_exactly_one_led_set(monkeypatch, name, led_set):
    port = PortInfo("/dev/cu.usbserial-150", vid=0x10C4, pid=0xEA60, serial_number=name)
    attach(monkeypatch, {port: untouched()})
    other = MishaVisNirLight if led_set is MishaLight else MishaLight
    assert [info.serial_number for info in led_set.discover()] == [name]
    assert other.discover() == []
    assert misha.is_visnir_name(name) is (led_set is MishaVisNirLight)


def test_open_without_a_port_picks_its_own_led_set(monkeypatch):
    attach(
        monkeypatch,
        {NAMED: untouched(), VISNIR: ScriptedSerial(respond=MishaFirmware("visnir"))},
    )
    with MishaLight() as light:
        assert light.info.address == NAMED.device
    with MishaVisNirLight() as light:
        assert light.info.address == VISNIR.device


def test_visnir_open_without_a_port_fails_when_none_is_attached(monkeypatch):
    attach(monkeypatch, {NAMED: untouched()})
    with pytest.raises(DeviceNotFound, match="no named MISHA VIS-NIR panel"):
        MishaVisNirLight().open()
