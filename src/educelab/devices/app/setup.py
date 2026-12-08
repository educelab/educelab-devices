"""``el-devices setup``: check a machine for the backends, and install the
setup files the package ships."""

import argparse

from educelab.devices.app._machine import Machine
from educelab.devices.app._setup_files import (
    SHIPPED,
    USBFS_MEMORY_MB,
    USBFS_PARAMETER,
    ShippedFile,
    shipped_text,
)


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser(
        "setup",
        help="check this machine's setup, or install the Linux setup files",
        description="Check what each backend needs on this machine, or install "
        "the udev rules and usbfs setting the package ships (Linux).",
    )
    commands = parser.add_subparsers(
        title="commands", dest="setup_command", metavar="COMMAND", required=True
    )
    install = commands.add_parser(
        "install-rules",
        help="install the udev rules and usbfs setting (Linux, needs root)",
        description="Install the shipped udev rules and usbfs setting, reload "
        "udev, and raise usbfs memory now. Without root, print the sudo "
        "command instead.",
    )
    install.set_defaults(func=lambda args: install_rules(Machine.current()))


def _usbfs_is_low(machine: Machine) -> bool:
    try:
        value = int(machine.path(USBFS_PARAMETER).read_text())
    except (OSError, ValueError):
        return False
    return value != 0 and value < USBFS_MEMORY_MB


def _stale_files(machine: Machine) -> list[ShippedFile]:
    stale = []
    for shipped in SHIPPED:
        path = machine.path(shipped.target)
        try:
            current = path.read_text()
        except OSError:
            current = None
        if current != shipped_text(shipped):
            stale.append(shipped)
    return stale


def install_rules(machine: Machine) -> int:
    """Install the shipped setup files on a Linux machine.

    Returns:
        The exit status: 0 when the machine ends up set up, 1 otherwise.
    """
    if machine.platform != "linux":
        print(
            "install-rules is only for Linux. macOS and Windows use no udev "
            "rules or usbfs setting."
        )
        return 1
    stale = _stale_files(machine)
    usbfs_low = _usbfs_is_low(machine)
    if not stale and not usbfs_low:
        print("The udev rules and usbfs setting are already installed.")
        return 0
    if not machine.is_root:
        print("Installing the udev rules and usbfs setting needs root. Run:")
        print(f"  sudo {machine.executable} -m educelab.devices setup install-rules")
        return 1

    for shipped in stale:
        path = machine.path(shipped.target)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(shipped_text(shipped))
        print(f"Wrote {shipped.target}")
    if stale and not _reload_udev(machine):
        return 1
    if usbfs_low:
        machine.path(USBFS_PARAMETER).write_text(f"{USBFS_MEMORY_MB}\n")
        print(f"Raised usbfs_memory_mb to {USBFS_MEMORY_MB} until the next boot.")
    print("Done. If a device still can't be opened, replug it.")
    return 0


def _reload_udev(machine: Machine) -> bool:
    for command in (["udevadm", "control", "--reload-rules"], ["udevadm", "trigger"]):
        try:
            result = machine.run(command)
        except FileNotFoundError:
            print("udevadm wasn't found, so the new rules aren't loaded. Reboot.")
            return False
        if result.returncode != 0:
            print(f"`{' '.join(command)}` failed: {result.stderr.strip()}")
            return False
    print("Reloaded the udev rules.")
    return True
