"""MISHA 16-position LED panels, in either LED set, driven over USB serial.

Protocol, timing, LED sets, and firmware history: docs/hardware/misha.md.
"""

import logging
from dataclasses import dataclass
from typing import ClassVar

from educelab.devices._serial import (
    PortInfo,
    PortMatch,
    SerialTransport,
    command,
    find_ports,
    handshake,
    only_port,
    parse_version,
    port_with_serial_number,
)
from educelab.devices.device import DeviceInfo
from educelab.devices.errors import DeviceError, DeviceNotFound
from educelab.devices.lights.base import RGB, Channel, ChannelConcurrency, Light

__all__ = ["MishaLight", "MishaVisNirLight"]

logger = logging.getLogger(__name__)

BAUD_RATE = 9600
# Opening the port resets the board (DTR); it ignores commands while it boots.
# See docs/hardware/misha.md#timing.
RESET_SETTLE_S = 2.0
HANDSHAKE_TIMEOUT_S = 2.0
REPLY_TIMEOUT_S = 1.0

# Panels are found from their USB descriptors alone, since opening a port to
# ask resets whatever board is behind it. A named panel is a CP2102N bridge
# whose serial number contains "MISHA" (docs/hardware/misha.md#naming-a-panel).
NAMED_PANELS = PortMatch(vid=0x10C4, pid=0xEA60, serial_number="MISHA")


def is_visnir_name(serial_number: str | None) -> bool:
    """Whether a panel's serial number names it a VIS-NIR panel (contains VISNIR)."""
    return "visnir" in (serial_number or "").casefold()


@dataclass(frozen=True)
class _LedSetMatch(PortMatch):
    """A `PortMatch` for the named panels of one LED set."""

    visnir: bool = False

    def matches(self, port: PortInfo) -> bool:
        return (
            super().matches(port) and is_visnir_name(port.serial_number) is self.visnir
        )


ORIGINAL_PANELS = _LedSetMatch(vid=0x10C4, pid=0xEA60, serial_number="MISHA")
VISNIR_PANELS = _LedSetMatch(vid=0x10C4, pid=0xEA60, serial_number="MISHA", visnir=True)

WAVELENGTHS_NM = (
    365, 385, 395, 420, 450, 470, 500, 530,
    560, 590, 615, 630, 660, 730, 850, 940,
)  # fmt: skip
CHANNELS = tuple(Channel(f"{nm}nm", wavelength_nm=float(nm)) for nm in WAVELENGTHS_NM)

# The VIS-NIR LED set swaps the three UV positions for 1040 nm (two positions,
# lit together) and a white working light (docs/hardware/misha.md#led-sets).
VISNIR_WAVELENGTHS_NM = (
    420, 450, 470, 500, 530, 560, 590,
    615, 630, 660, 730, 850, 940, 1040,
)  # fmt: skip
VISNIR_CHANNELS = (
    *(Channel(f"{nm}nm", wavelength_nm=float(nm)) for nm in VISNIR_WAVELENGTHS_NM),
    Channel("white"),
)

REFLASH_HINT = (
    "Reflash the board with the firmware in firmware/misha/ of the "
    "educelab-devices repository; its README has the steps."
)


class _WrongLedSet(DeviceError):
    """A panel was opened with the other LED set's class, ``led_class``."""

    def __init__(self, message: str, led_class: "type[_MishaPanels]") -> None:
        super().__init__(message)
        self.led_class = led_class


class _MishaPanels(Light):
    """What the MISHA LED sets share: one firmware, protocol and drive.

    Each LED set's class declares its channels and the band key each is sent
    as, the name its firmware gives in ``ID`` and the oldest firmware that
    has its LED set, how its ports are named, and its backend and model.
    """

    _BANDS: ClassVar[tuple[tuple[Channel, str], ...]]
    _ID_NAME: ClassVar[str]
    _MIN_FIRMWARE: ClassVar[tuple[int, int, int]]
    _PORTS: ClassVar[PortMatch]
    _BACKEND: ClassVar[str]
    _MODEL: ClassVar[str]

    def __init__(
        self,
        port: str | None = None,
        *,
        serial_number: str | None = None,
        transport: SerialTransport | None = None,
    ) -> None:
        if port is not None and serial_number is not None:
            raise ValueError("give a MISHA a port or a serial number, not both")
        super().__init__()
        self._channels = tuple(channel for channel, _ in self._BANDS)
        self._keys = {channel.id: key for channel, key in self._BANDS}
        if transport is None and port is not None:
            transport = _default_transport(port)
        self._transport = transport
        # Without a fixed transport, each open() looks for the panel again.
        self._find = transport is None
        self._port = None if transport is None else transport.port
        self._serial_number = serial_number
        self._firmware_version: str | None = None
        self._hardware_version: str | None = None

    @property
    def info(self) -> DeviceInfo:
        return DeviceInfo(
            backend=self._BACKEND,
            model=self._MODEL,
            address=self._port,
            serial_number=self._serial_number,
            firmware_version=self._firmware_version,
        )

    @classmethod
    def discover(cls) -> list[DeviceInfo]:
        """List the attached named panels of this LED set, without opening their ports.

        Panels whose USB serial number hasn't been set to a MISHA name aren't
        listed: see Naming a panel in the MISHA hardware notes
        (https://educelab.github.io/educelab-devices/hardware/misha/#naming-a-panel).
        The firmware version is only known once a panel is opened.

        Raises:
            ImportError: pyserial isn't installed.
        """
        return [
            DeviceInfo(
                backend=cls._BACKEND,
                model=cls._MODEL,
                address=port.device,
                serial_number=port.serial_number,
            )
            for port in find_ports(cls._PORTS)
        ]

    @property
    def hardware_version(self) -> str | None:
        """The board's hardware revision, as reported when it was opened."""
        return self._hardware_version

    @property
    def channels(self) -> tuple[Channel, ...]:
        return self._channels

    @property
    def concurrency(self) -> ChannelConcurrency:
        return ChannelConcurrency.EXCLUSIVE

    def __repr__(self) -> str:
        where = self._port or self._serial_number or "(not found yet)"
        return f"<{type(self).__name__} {where}>"

    def _open(self) -> None:
        if self._find:
            port = self._find_port()
            self._transport = _default_transport(port.device)
            self._port = port.device
            self._serial_number = port.serial_number
        transport = self._require_transport()
        transport.open()
        try:
            identity = handshake(transport, "ID", _parse_identity, HANDSHAKE_TIMEOUT_S)
            if identity is None:
                raise DeviceNotFound(
                    f"no MISHA panel answered on {self._port!r}; check that its "
                    "9 V supply is on and that no other program has the port open"
                )
            name, hardware, firmware = identity
            if name.casefold() != self._ID_NAME.casefold():
                right = _CLASS_FOR_NAME[name.casefold()]
                raise _WrongLedSet(
                    f"{self!r} is a {right._MODEL} panel ({name!r}); "
                    f"open it with {right.__name__} instead",
                    right,
                )
            if parse_version(firmware) < self._MIN_FIRMWARE:
                minimum = ".".join(map(str, self._MIN_FIRMWARE))
                raise DeviceError(
                    f"{self!r} has firmware {firmware}, but {type(self).__name__} "
                    f"needs {minimum} or newer. {REFLASH_HINT}"
                )
            self._hardware_version = hardware
            self._firmware_version = firmware
            # Fails early on a board that can't report its state.
            self._read_state()
        except BaseException:
            transport.close()
            raise

    def _find_port(self) -> PortInfo:
        if self._serial_number is not None:
            return port_with_serial_number(self._serial_number)
        return only_port(
            self._PORTS,
            name=f"named {self._MODEL} panel",
            plural=f"{self._MODEL} panels",
            hint="Pass port= or serial_number= for a panel that isn't named "
            "(docs/hardware/misha.md#naming-a-panel).",
        )

    def _close(self) -> None:
        try:
            self._command("OFF")
        except DeviceError as exc:
            logger.warning("%r could not turn off before closing: %s", self, exc)
        finally:
            self._require_transport().close()

    def _set_level(self, channel: Channel, level: float) -> None:
        # At 0 the firmware turns this band off only if it's the lit one, so a
        # level above 0 is sent as at least 1% to light it and turn others off.
        percent = max(1, round(level * 100)) if level > 0 else 0
        self._command(f"{self._keys[channel.id]},{percent}")

    def _get_level(self, channel: Channel) -> float | None:
        key, percent = self._read_state()
        return percent / 100 if key == self._keys[channel.id] else 0.0

    def _all_off(self) -> None:
        self._command("OFF")

    def _set_color(self, channel: Channel, color: RGB) -> None:
        raise NotImplementedError("MISHA channels are monochromatic")

    def _read_state(self) -> tuple[str, int]:
        """The lit band's key and its percent, or ``("0", 0)`` if all are off."""
        answer = self._command("STATE")
        key, _, percent_text = answer.partition(",")
        key = key.strip().upper()
        try:
            percent = int(percent_text)
        except ValueError:
            percent = -1
        if key not in ("0", *self._keys.values()) or not 0 <= percent <= 100:
            raise DeviceError(f"{self!r} reported a state it can't be in: {answer!r}")
        return key, percent

    def _command(self, line: str) -> str:
        """Send a command, wait for its OK, and return any answer after it."""
        return command(self._require_transport(), line, self)

    def _require_transport(self) -> SerialTransport:
        # Only None before a light without a port first finds its panel.
        assert self._transport is not None, "no transport before open()"
        return self._transport


class MishaLight(_MishaPanels):
    """A MISHA panel with the original LED set: 16 bands from 365 nm to 940 nm.

    Only one band is lit at a time, so `concurrency` is ``EXCLUSIVE``:
    setting a level above zero on one channel turns the others off, and
    setting an unlit band to zero changes nothing. Levels are sent as whole
    percent, and any level above zero as at least 1%. Levels are read from the
    panel. Opening changes no band itself, but opening the port usually resets
    the board, which turns every band off. Closing turns everything off.
    Needs firmware 2.0.0 or newer. A VIS-NIR panel is refused when opened:
    use `MishaVisNirLight` for those.

    The 365, 385 and 395 nm bands are ultraviolet.

    Args:
        port: Serial port, e.g. ``"COM3"`` or ``"/dev/ttyUSB0"``.
        serial_number: USB serial number of the panel's port, matched exactly
            but ignoring case, e.g. ``"MISHA_3f9a2c7e"``. Found again on each
            `open()`, so it survives the port being renamed after a replug.
        transport: Connection to use instead of opening ``port`` with
            pyserial. For tests.

    With neither ``port`` nor ``serial_number``, `open()` uses the one named
    panel of this LED set attached, failing if there are none or several, and
    later opens look for that same panel. Ports are only ever opened once
    matched, since opening one resets the board behind it.

    `open()` raises `DeviceNotFound` if no panel is found, its port can't be
    opened, or nothing answers. It raises `DeviceError` for a panel of the other
    LED set, older firmware, several panels, or a state it can't read.

    Raises:
        ValueError: Both ``port`` and ``serial_number`` were given.
    """

    _BANDS = tuple((channel, f"{channel.wavelength_nm:.0f}") for channel in CHANNELS)
    _ID_NAME = "MISHA LED Panels"
    # The first firmware that acknowledges every command (ADR 0004).
    _MIN_FIRMWARE = (2, 0, 0)
    _PORTS = ORIGINAL_PANELS
    _BACKEND = "misha"
    _MODEL = "MISHA"


class MishaVisNirLight(_MishaPanels):
    """A MISHA panel with the VIS-NIR LED set: 420–940 nm, 1040 nm and white.

    The same panels as `MishaLight`, with 1040 nm LEDs and a white light
    fitted in place of the three ultraviolet bands. Channels are ``420nm`` to
    ``940nm``, ``1040nm``, and ``white``, which has no wavelength. They behave
    as `MishaLight`'s do, and opening and errors work the same way. Needs
    firmware 2.1.0 or newer built for the VIS-NIR LED set (see
    https://github.com/educelab/educelab-devices/blob/main/firmware/misha/README.md).
    An original panel is refused when opened: use `MishaLight` for those.

    At 100%, the 1040 nm and white bands overheat their LED drivers within a
    minute (1040 nm) or a few minutes (white) and blink off. Single captures
    are fine; for a working light, keep white at 70% or less in an open room
    (https://educelab.github.io/educelab-devices/hardware/misha/#thermal-shutdown).

    Args:
        port: Serial port, e.g. ``"COM3"`` or ``"/dev/ttyUSB0"``.
        serial_number: USB serial number of the panel's port, matched exactly
            but ignoring case, e.g. ``"MISHA_VISNIR_3f9a2c7e"``. Found again
            on each `open()`, so it survives the port being renamed after a
            replug.
        transport: Connection to use instead of opening ``port`` with
            pyserial. For tests.

    With neither ``port`` nor ``serial_number``, `open()` uses the one named
    panel attached whose serial number contains ``VISNIR``, failing if there
    are none or several.

    Raises:
        ValueError: Both ``port`` and ``serial_number`` were given.
    """

    _BANDS = (
        *((c, f"{c.wavelength_nm:.0f}") for c in VISNIR_CHANNELS[:-1]),
        (VISNIR_CHANNELS[-1], "WHITE"),
    )
    _ID_NAME = "MISHA LED Panels (VIS-NIR)"
    _MIN_FIRMWARE = (2, 1, 0)
    _PORTS = VISNIR_PANELS
    _BACKEND = "misha-visnir"
    _MODEL = "MISHA VIS-NIR"


# Every LED set's ID name, so a panel opened with the wrong class can say
# which class to use.
_CLASS_FOR_NAME: dict[str, type[_MishaPanels]] = {
    cls._ID_NAME.casefold(): cls for cls in (MishaLight, MishaVisNirLight)
}


def _default_transport(port: str) -> SerialTransport:
    return SerialTransport(
        port, baudrate=BAUD_RATE, timeout=REPLY_TIMEOUT_S, reset_settle=RESET_SETTLE_S
    )


def _parse_identity(line: str) -> tuple[str, str, str] | None:
    """Split an ID reply into (name, hardware, firmware) if it's from a MISHA."""
    parts = [part.strip() for part in line.split(",")]
    if len(parts) != 3 or parts[0].casefold() not in _CLASS_FOR_NAME:
        return None
    return parts[0], parts[1], parts[2]
