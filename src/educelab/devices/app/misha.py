"""``el-devices misha``: check a MISHA panel by lighting each band in turn."""

import argparse
import time
from typing import TYPE_CHECKING

# Imported where it's used, so other subcommands don't load the driver.
if TYPE_CHECKING:
    from educelab.devices.lights.misha import MishaLight, MishaVisNirLight


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser(
        "misha",
        help="light each band of a MISHA panel in turn",
        description="Identify a MISHA panel, light each band in turn and check that "
        "the panel reports it, then turn everything off. Works with either LED "
        "set: original (365-940 nm) or VIS-NIR (420-1040 nm and white). The LED "
        "set is taken from the panel's serial number (MISHA_VISNIR_... for "
        "VIS-NIR); use --visnir for a port or an unnamed VIS-NIR panel. Without "
        "--port or --serial-number, uses the one named panel attached.",
    )
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--port", help="serial port, e.g. COM3 or /dev/ttyUSB0")
    where.add_argument("--serial-number", help="USB serial number, e.g. MISHA_2108d7a8")
    parser.add_argument(
        "--visnir",
        action="store_true",
        help="the panel has the VIS-NIR LED set (default: from its serial number, "
        "or original)",
    )
    parser.add_argument(
        "--level",
        type=_level,
        default=0.25,
        help="brightness for each band, above 0 and up to 1 (default: 0.25, "
        "easy on the eyes; use 1 to see the panel at full power)",
    )
    parser.add_argument(
        "--dwell",
        type=float,
        default=1.0,
        help="seconds to leave each band lit (default: 1)",
    )
    parser.set_defaults(func=run)


def _level(text: str) -> float:
    try:
        level = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from None
    if not 0.0 < level <= 1.0:
        raise argparse.ArgumentTypeError(f"must be above 0 and up to 1, not {level}")
    return level


def run(args: argparse.Namespace) -> int:
    light_class = _led_set(args)
    light = light_class(args.port, serial_number=args.serial_number)
    mismatches = 0
    with light:
        info = light.info
        print(
            f"{info.model} at {info.address}, serial {info.serial_number or 'unknown'}, "
            f"firmware {info.firmware_version}, hardware {light.hardware_version}"
        )
        print(f"  lit when opened: {_lit(light)}")
        expected = round(args.level * 100) / 100
        for channel in light.channels:
            light.set_level(channel.id, args.level)
            reported = light.level(channel.id)
            status = "ok" if reported == expected else f"read back {reported}"
            mismatches += status != "ok"
            print(f"  {channel.id} at {expected:.0%}: {status}")
            time.sleep(args.dwell)
        light.all_off()
        after = _lit(light)
        mismatches += after != "nothing"
        print(f"  after all off: {after}")
    return 1 if mismatches else 0


def _led_set(args: argparse.Namespace) -> "type[MishaLight | MishaVisNirLight]":
    """The class for the panel's LED set. A wrong guess is refused on opening,
    and never retried with the other class."""
    from educelab.devices._serial import find_ports
    from educelab.devices.lights.misha import (
        NAMED_PANELS,
        MishaLight,
        MishaVisNirLight,
    )

    if args.visnir:
        return MishaVisNirLight
    if args.serial_number is not None:
        names = [args.serial_number]
    elif args.port is not None:
        names = []
    else:
        names = [port.serial_number or "" for port in find_ports(NAMED_PANELS)]
    if names and all("visnir" in name.casefold() for name in names):
        return MishaVisNirLight
    return MishaLight


def _lit(light: "MishaLight | MishaVisNirLight") -> str:
    for channel in light.channels:
        level = light.level(channel.id)
        if level:
            return f"{channel.id} at {level:.0%}"
    return "nothing"
