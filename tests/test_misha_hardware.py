"""MISHA tests against a real panel: ``pytest -m hardware tests/test_misha_hardware.py``.

Runs once per LED set, on the one named panel of that set attached, or on
``MISHA_SERIAL_NUMBER`` if it names one (one containing ``VISNIR`` for VIS-NIR). A set
with no panel is skipped. Bands are lit at 25% to spare the eyes of anyone
watching.
"""

import os

import pytest

from educelab.devices.errors import CommandRejected, DeviceError, DeviceNotFound
from educelab.devices.lights.misha import (
    CHANNELS,
    VISNIR_CHANNELS,
    MishaLight,
    MishaVisNirLight,
    is_visnir_name,
)

pytestmark = pytest.mark.hardware

LEVEL = 0.25
LED_SETS = {"original": MishaLight, "visnir": MishaVisNirLight}
OTHER = {MishaLight: MishaVisNirLight, MishaVisNirLight: MishaLight}
EVERY_CHANNEL = list(dict.fromkeys(c.id for c in (*CHANNELS, *VISNIR_CHANNELS)))
# Keys of the other LED set, and how this set's firmware answers them.
OTHER_KEYS = {
    MishaLight: [("1040,25", "unknown wavelength"), ("WHITE,25", "invalid command")],
    MishaVisNirLight: [(f"{nm},25", "unknown wavelength") for nm in (365, 385, 395)],
}


def make_light(cls, serial_number=None):
    return cls(serial_number=serial_number or os.environ.get("MISHA_SERIAL_NUMBER"))


@pytest.fixture(scope="module", params=list(LED_SETS))
def panel(request):
    cls = LED_SETS[request.param]
    wanted = os.environ.get("MISHA_SERIAL_NUMBER")
    if wanted and is_visnir_name(wanted) is not (cls is MishaVisNirLight):
        pytest.skip(f"MISHA_SERIAL_NUMBER isn't the {request.param} LED set")
    light = make_light(cls)
    try:
        light.open()
    except DeviceNotFound as exc:
        pytest.skip(f"no {request.param} MISHA panel: {exc}")
    yield light
    light.close()


@pytest.fixture
def light(panel):
    panel.all_off()
    yield panel
    panel.all_off()


def lit(light):
    return {c.id: level for c in light.channels if (level := light.level(c.id))}


def test_identifies_as_its_led_set_on_current_firmware(light):
    info = light.info
    visnir = isinstance(light, MishaVisNirLight)
    assert info.model == ("MISHA VIS-NIR" if visnir else "MISHA")
    minimum = (2, 1, 0) if visnir else (2, 0, 0)
    assert tuple(int(p) for p in info.firmware_version.split(".")) >= minimum
    assert light.hardware_version


@pytest.mark.parametrize("channel", EVERY_CHANNEL)
def test_each_band_lights_alone_and_turns_off(light, channel):
    if channel not in {c.id for c in light.channels}:
        pytest.skip(f"{channel} isn't a band of this LED set")
    light.set_level(channel, LEVEL)
    assert lit(light) == {channel: LEVEL}
    light.set_level(channel, 0.0)
    assert lit(light) == {}


def test_lighting_a_band_turns_off_the_lit_one(light):
    light.set_level("450nm", LEVEL)
    light.set_level("530nm", LEVEL)
    assert lit(light) == {"530nm": LEVEL}


def test_changing_the_lit_bands_level_keeps_it_lit(light):
    light.set_level("530nm", LEVEL)
    light.set_level("530nm", 0.5)
    assert lit(light) == {"530nm": 0.5}


def test_zeroing_an_unlit_band_leaves_the_lit_one(light):
    light.set_level("530nm", LEVEL)
    light.set_level("450nm", 0.0)
    assert lit(light) == {"530nm": LEVEL}


def test_all_off(light):
    light.set_level("530nm", LEVEL)
    light.all_off()
    assert lit(light) == {}


# The driver refuses these before sending, so they go to the panel directly.
@pytest.mark.parametrize(
    ("command", "reason"),
    [
        ("600,25", "unknown wavelength"),
        ("530,101", "intensity out of range"),
        ("530,25x", "invalid command"),
    ],
)
def test_rejected_commands_change_nothing(light, command, reason):
    light.set_level("450nm", LEVEL)
    with pytest.raises(CommandRejected, match=reason):
        light._command(command)
    assert lit(light) == {"450nm": LEVEL}


def test_the_other_led_sets_keys_are_rejected(light):
    light.set_level("450nm", LEVEL)
    for command, reason in OTHER_KEYS[type(light)]:
        with pytest.raises(CommandRejected, match=reason):
            light._command(command)
    assert lit(light) == {"450nm": LEVEL}


def test_opening_with_the_other_class_is_refused(panel):
    panel.set_level("530nm", LEVEL)
    # Free the port without the OFF that close() sends.
    panel._require_transport().close()
    other = make_light(OTHER[type(panel)], panel.info.serial_number)
    try:
        with pytest.raises(DeviceError, match=type(panel).__name__):
            other.open()
        assert not other.is_open
    finally:
        panel._require_transport().open()
    assert lit(panel) == {}


def test_reopening_resets_the_panel_dark(panel):
    panel.set_level("530nm", LEVEL)
    # Drop the port without the OFF that close() sends.
    panel._require_transport().close()
    try:
        with make_light(type(panel), panel.info.serial_number) as reopened:
            assert lit(reopened) == {}
    finally:
        panel._require_transport().open()
        panel.all_off()
