"""``el-devices setup``: check a machine for the backends, and install the
setup files the package ships."""

import argparse
from collections.abc import Sequence
from typing import TYPE_CHECKING

from educelab.devices.app._machine import Machine
from educelab.devices.app._setup_files import (
    SHIPPED,
    USBFS_MEMORY_MB,
    USBFS_PARAMETER,
    ShippedFile,
    shipped_text,
)

if TYPE_CHECKING:
    from educelab.devices.app import _checks

# The names `el-devices discover` prints; _checks.BACKENDS has the same keys.
BACKEND_NAMES = (
    "acroname",
    "aravis",
    "foldio360",
    "gentl",
    "gphoto2",
    "misha",
    "ptouch",
    "spinnaker",
    "xcarve",
    "xlc",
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
    check_parser = commands.add_parser(
        "check",
        help="report what each backend needs that this machine lacks",
        description="Report, for each backend, what's present and what's "
        "missing, with the command or guide section that fixes each problem. "
        "Never opens a device. Exits 1 if an installed backend (or, with "
        "--backend, a requested one) isn't ready.",
    )
    check_parser.add_argument(
        "--backend",
        action="append",
        choices=BACKEND_NAMES,
        metavar="NAME",
        help="check only this backend (repeatable): " + ", ".join(BACKEND_NAMES),
    )
    check_parser.set_defaults(func=lambda args: check(Machine.current(), args.backend))
    install = commands.add_parser(
        "install-rules",
        help="install the udev rules and usbfs setting (Linux, needs root)",
        description="Install the shipped udev rules and usbfs setting, reload "
        "udev, and raise usbfs memory now. Without root, print the sudo "
        "command instead.",
    )
    install.set_defaults(func=lambda args: install_rules(Machine.current()))


def check(machine: Machine, backends: Sequence[str] | None) -> int:
    """Print what each backend needs on this machine.

    Args:
        backends: The backends to check, or None for every one.

    Returns:
        The exit status: 1 if a requested backend isn't ready, or, when none
        was requested, if an installed backend isn't; else 0.
    """
    from educelab.devices.app import _checks

    names = list(dict.fromkeys(backends)) if backends else list(BACKEND_NAMES)
    reports = [_checks.check_backend(machine, name) for name in names]
    # Machine checks for the backends asked about, or else the installed ones.
    relevant = {r.backend for r in reports if backends or r.unavailable is None}
    findings = [f for f in _checks.check_machine(machine) if f.affects & relevant]

    failed = False
    for report in reports:
        state = report.state
        blocked = report.unavailable is None and any(
            f.ok is False and report.backend in f.affects for f in findings
        )
        if state is _checks.State.READY and blocked:
            state = _checks.State.NOT_READY
        heading = f"{report.backend}: {state.value}"
        print(heading + (f" ({report.reason})" if report.reason else ""))
        if report.fix:
            _print_fix(report.fix)
        for finding in report.findings:
            _print_finding(finding)
        if blocked:
            print("  FAIL  needs the machine fixes below")
        if backends:
            failed |= state is not _checks.State.READY
        else:
            failed |= state is _checks.State.NOT_READY
    if findings:
        print("\nmachine:")
        for finding in findings:
            _print_finding(finding)
    return 1 if failed else 0


def _print_finding(finding: "_checks.Finding") -> None:
    label = {True: "ok", False: "FAIL", None: "note"}[finding.ok]
    first, *rest = finding.text.splitlines()
    print(f"  {label:<4}  {first}")
    for line in rest:
        print(f"        {line}")
    if finding.fix:
        _print_fix(finding.fix, "see" if finding.ok is None else "fix")


def _print_fix(fix: str, label: str = "fix") -> None:
    first, *rest = fix.splitlines()
    print(f"        {label}: {first}")
    for line in rest:
        print(f"             {line}")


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
