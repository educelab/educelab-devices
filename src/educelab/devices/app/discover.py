"""``el-devices discover``: list devices the installed backends can find."""

import argparse
import importlib
from dataclasses import dataclass

from educelab.devices.device import Device, DeviceInfo
from educelab.devices.errors import DeviceError


@dataclass(frozen=True)
class Backend:
    """A driver whose `discover()` this command calls.

    Attributes:
        name: Label shown in the output.
        module: Module that defines the driver. It must import without the
            vendor SDK.
        device_class: Name of the driver class in ``module``.
    """

    name: str
    module: str
    device_class: str


# Each driver track adds its backend here.
BACKENDS: tuple[Backend, ...] = (
    Backend("acroname", "educelab.devices.hubs.acroname", "AcronameHub"),
    Backend("aravis", "educelab.devices.cameras.aravis", "AravisCamera"),
    Backend("foldio360", "educelab.devices.stages.foldio360", "Foldio360"),
    Backend("gentl", "educelab.devices.cameras.gentl", "GenTLCamera"),
    Backend("gphoto2", "educelab.devices.cameras.gphoto2", "GPhoto2Camera"),
    Backend("misha", "educelab.devices.lights.misha", "MishaLight"),
    Backend("misha-visnir", "educelab.devices.lights.misha", "MishaVisNirLight"),
    Backend("ptouch", "educelab.devices.printers.ptouch", "PTouchPrinter"),
    Backend("spinnaker", "educelab.devices.cameras.spinnaker", "SpinnakerCamera"),
    Backend("xcarve", "educelab.devices.stages.xcarve", "XCarve"),
    Backend("xlc", "educelab.devices.lights.xlc", "XLC2"),
)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser(
        "discover",
        help="list devices the installed backends can find",
        description="List devices that the installed backends can find, "
        "without opening them.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="also say why each backend that isn't set up can't be used",
    )
    parser.set_defaults(func=run)


def run(args: argparse.Namespace) -> int:
    sections = []
    unavailable: dict[str, str] = {}
    found = 0
    for backend in BACKENDS:
        try:
            module = importlib.import_module(backend.module)
            device_class: type[Device] = getattr(module, backend.device_class)
            infos = device_class.discover()
        except ImportError as exc:
            unavailable[backend.name] = str(exc) or type(exc).__name__
            continue
        except DeviceError as exc:
            sections.append(f"{backend.name}: discovery failed\n  {exc}")
            continue
        except Exception as exc:  # noqa: BLE001
            # One broken backend shouldn't hide the others.
            sections.append(
                f"{backend.name}: discovery failed\n  {type(exc).__name__}: {exc}"
            )
            continue
        found += len(infos)
        if not infos:
            sections.append(f"{backend.name}: none found")
            continue
        rows = _table(infos)
        sections.append("\n".join([f"{backend.name}: {len(infos)} found", *rows]))
    if sections:
        print("\n\n".join(sections))
    if not found:
        print(("\n" if sections else "") + "No devices found.")
    if unavailable and getattr(args, "verbose", False):
        reasons = "\n".join(f"  {name}: {why}" for name, why in unavailable.items())
        print(f"\nNot set up on this machine:\n{reasons}")
    elif unavailable:
        print(
            f"\nNot set up on this machine: {', '.join(unavailable)}.\n"
            "Run `el-devices setup check` to see what each one needs, "
            "or `discover --verbose` for why."
        )
    _setup_hint()
    return 0


def _setup_hint() -> None:
    """Name attached devices this user can't open, which backends leave out
    of their lists without a word (Linux only)."""
    from educelab.devices.app._checks import unopenable_devices
    from educelab.devices.app._machine import Machine

    blocked = unopenable_devices(Machine.current())
    if not blocked:
        return
    listed = ", ".join(f"{d.known.name} {d.vendor_id}:{d.product_id}" for d in blocked)
    pronoun = "it" if len(blocked) == 1 else "them"
    print(
        f"\nPlugged in but not listed, because this account can't open {pronoun}: "
        f"{listed}.\nRun `el-devices setup check` for the fix."
    )


_COLUMNS = (
    ("VENDOR", "vendor"),
    ("MODEL", "model"),
    ("SERIAL", "serial_number"),
    ("ADDRESS", "address"),
    ("FIRMWARE", "firmware_version"),
)


def _table(infos: list[DeviceInfo]) -> list[str]:
    """Indented, aligned rows for ``infos``, leaving out columns none of them has."""
    columns = [
        (title, [getattr(info, field) or "" for info in infos])
        for title, field in _COLUMNS
        if any(getattr(info, field) for info in infos)
    ]
    widths = [max(len(title), *map(len, values)) for title, values in columns]
    lines = [[title for title, _ in columns]]
    lines += [[values[i] for _, values in columns] for i in range(len(infos))]
    return [
        "  "
        + "  ".join(
            cell.ljust(w) for cell, w in zip(line, widths, strict=True)
        ).rstrip()
        for line in lines
    ]
