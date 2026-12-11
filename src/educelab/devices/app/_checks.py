"""The checks behind ``el-devices setup check``.

Checks never open a device: opening a serial port resets the lab's Arduino
boards, and opening a camera can fight another program for it. They import
SDKs and read files, environment variables and sysfs, through a `Machine`.
"""

import enum
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

from educelab.devices.app._machine import Machine
from educelab.devices.app._setup_files import (
    UDEV_RULES,
    USBFS_MEMORY_MB,
    USBFS_PARAMETER,
    installed_text,
    shipped_text,
    usbfs_is_enough,
)
from educelab.devices.app._usb import KnownDevice, known_device

DOCS_URL = "https://educelab.github.io/educelab-devices/"
INSTALL_RULES = "el-devices setup install-rules"

_CAMERAS = frozenset({"spinnaker", "aravis", "gentl"})
_USB = _CAMERAS | {"gphoto2", "acroname", "ptouch"}
_SERIAL = frozenset({"misha", "misha-visnir", "xlc", "xcarve"})


class State(enum.Enum):
    READY = "ready"
    NOT_READY = "not ready"
    NOT_INSTALLED = "not installed"
    NOT_SUPPORTED = "not supported"


@dataclass(frozen=True)
class Finding:
    """One thing a check found.

    Attributes:
        text: What was found.
        ok: True if fine, False if a problem, None for a note.
        fix: A command or guide link that fixes a problem.
        affects: For machine checks, the backends that need this.
    """

    text: str
    ok: bool | None = True
    fix: str | None = None
    affects: frozenset[str] = frozenset()


@dataclass
class Report:
    """What one backend's check found.

    Attributes:
        backend: The backend's name, as ``el-devices discover`` prints it.
        findings: What the check found.
        unavailable: NOT_INSTALLED or NOT_SUPPORTED when the check stopped
            early, else None.
        reason: Why it's unavailable.
        fix: How to install it, when it's NOT_INSTALLED.
    """

    backend: str
    findings: list[Finding] = field(default_factory=list)
    unavailable: State | None = None
    reason: str = ""
    fix: str | None = None

    @property
    def state(self) -> State:
        if self.unavailable is not None:
            return self.unavailable
        if any(f.ok is False for f in self.findings):
            return State.NOT_READY
        return State.READY

    def ok(self, text: str) -> None:
        self.findings.append(Finding(text))

    def problem(self, text: str, fix: str | None = None) -> None:
        self.findings.append(Finding(text, ok=False, fix=fix))

    def note(self, text: str, fix: str | None = None) -> None:
        self.findings.append(Finding(text, ok=None, fix=fix))

    def not_installed(self, fix: str, reason: str = "") -> "Report":
        self.unavailable, self.fix, self.reason = State.NOT_INSTALLED, fix, reason
        return self

    def not_supported(self, reason: str) -> "Report":
        self.unavailable, self.reason = State.NOT_SUPPORTED, reason
        return self


# --- guide links -------------------------------------------------------------


def _os_release(machine: Machine) -> set[str]:
    try:
        text = machine.path("/etc/os-release").read_text()
    except OSError:
        return set()
    ids: set[str] = set()
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key in ("ID", "ID_LIKE"):
            ids.update(value.strip().strip('"').split())
    return ids


def _guide_page(machine: Machine) -> str | None:
    if machine.platform == "darwin":
        return "macos"
    if machine.platform == "win32":
        return "windows"
    ids = _os_release(machine)
    if "fedora" in ids:
        return "fedora"
    if ids & {"ubuntu", "debian"}:
        return "ubuntu"
    return None


def guide(machine: Machine, anchor: str) -> str:
    """A link to a section of this platform's setup guide."""
    page = _guide_page(machine)
    if page is None:
        return f"{DOCS_URL}setup/"
    return f"{DOCS_URL}setup/{page}/#{anchor}"


def _pip(extra: str) -> str:
    return f'pip install "educelab-devices[{extra}]"'


# --- backends ----------------------------------------------------------------


def _import(machine: Machine, name: str) -> ModuleType | None:
    """``name``, or None if it isn't installed. Other failures propagate."""
    try:
        return machine.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name not in (None, name):
            raise
        return None


def _version(module: Any) -> str:
    version = getattr(module, "__version__", None)
    return f" {version}" if version else ""


def check_spinnaker(machine: Machine) -> Report:
    from educelab.devices.cameras.spinnaker import MIN_SPINNAKER_VERSION

    report = Report("spinnaker")
    if machine.python_version != (3, 12):
        python = ".".join(map(str, machine.python_version))
        return report.not_supported(
            f"PySpin has wheels for Python 3.12 only; this is Python {python}"
        )
    try:
        pyspin = _import(machine, "PySpin")
    except (ImportError, OSError) as exc:
        report.problem(f"PySpin didn't import: {exc}", guide(machine, "spinnaker"))
        return report
    if pyspin is None:
        return report.not_installed(
            guide(machine, "spinnaker"), "PySpin comes with the Spinnaker SDK"
        )
    report.ok("Python 3.12")
    try:
        system = pyspin.System.GetInstance()
        try:
            v = system.GetLibraryVersion()
        finally:
            system.ReleaseInstance()
    except Exception as exc:  # noqa: BLE001
        report.problem(f"the Spinnaker SDK didn't start: {exc}")
        return report
    found = f"{v.major}.{v.minor}.{v.type}.{v.build}"
    if (v.major, v.minor, v.type) < MIN_SPINNAKER_VERSION:
        needed = ".".join(map(str, MIN_SPINNAKER_VERSION))
        report.problem(
            f"Spinnaker SDK {found} is installed; {needed} or newer is needed",
            guide(machine, "spinnaker"),
        )
    else:
        report.ok(f"Spinnaker SDK {found}")
    return report


def check_aravis(machine: Machine) -> Report:
    from educelab.devices.cameras.aravis import ARAVIS_VERSION

    report = Report("aravis")
    fix = guide(machine, "aravis")
    try:
        gi = _import(machine, "gi")
    except (ImportError, OSError) as exc:
        report.problem(f"PyGObject didn't import: {exc}", fix)
        return report
    if gi is None:
        if machine.platform == "win32":
            return report.not_supported("Aravis runs on Windows only through MSYS2")
        return report.not_installed(fix, "Aravis and PyGObject are installed by hand")
    report.ok(f"PyGObject{_version(gi)}")
    try:
        gi.require_version("Aravis", ARAVIS_VERSION)
    except ValueError as exc:
        typelib_path = machine.environ.get("GI_TYPELIB_PATH")
        where = (
            f"GI_TYPELIB_PATH is {typelib_path}"
            if typelib_path
            else "GI_TYPELIB_PATH isn't set"
        )
        report.problem(
            f"the Aravis {ARAVIS_VERSION} typelib isn't found ({exc}; {where})", fix
        )
        return report
    try:
        aravis = machine.import_module("gi.repository.Aravis")
    except (ImportError, OSError) as exc:
        report.problem(f"the Aravis library didn't load: {exc}", fix)
        return report
    getters = [
        getattr(aravis, f"get_{part}_version", None)
        for part in ("major", "minor", "micro")
    ]
    versions = [str(get()) for get in getters if callable(get)]
    if len(versions) == len(getters):
        report.ok("Aravis " + ".".join(versions))
    else:
        report.ok("Aravis (the typelib doesn't report its version)")
    return report


def check_gentl(machine: Machine) -> Report:
    from educelab.devices.cameras.gentl import PRODUCER_PATH_VARIABLE, find_producers

    report = Report("gentl")
    fix = guide(machine, "gentl")
    try:
        genicam = _import(machine, "genicam")
        if genicam is not None:
            machine.import_module("genicam.gentl")
    except (ImportError, OSError) as exc:
        report.problem(f"genicam didn't import: {exc}", fix)
        return report
    if genicam is None:
        return report.not_installed(_pip("gentl"))
    report.ok(f"genicam{_version(genicam)}")

    producers = find_producers(machine.environ)
    if not producers:
        listed = machine.environ.get(PRODUCER_PATH_VARIABLE) or "not set"
        report.problem(f"no GenTL producer in {PRODUCER_PATH_VARIABLE} ({listed})", fix)
        return report
    names = {Path(p).name.lower() for p in producers}
    if {"ids_proxygentl.cti", "ids_u3vgentl.cti"} <= names:
        report.problem(
            "IDS peak's ids_proxygentl.cti is beside ids_u3vgentl.cti, so IDS "
            "cameras load twice; name ids_u3vgentl.cti itself in "
            f"{PRODUCER_PATH_VARIABLE}",
            fix,
        )
    loaded = 0
    for path in producers:
        try:
            producer = genicam.gentl.GenTLProducer.create_producer()
            producer.open(path)
            producer.close()
        except Exception as exc:  # noqa: BLE001
            report.note(f"producer {path} doesn't load, so it's skipped: {exc}")
        else:
            loaded += 1
            report.ok(f"producer {path}")
    if not loaded:
        report.problem("no GenTL producer loads", fix)
    return report


def check_gphoto2(machine: Machine) -> Report:
    report = Report("gphoto2")
    if machine.platform == "win32":
        return report.not_supported("libgphoto2 isn't available on Windows")
    try:
        gp = _import(machine, "gphoto2")
    except (ImportError, OSError) as exc:
        report.problem(f"gphoto2 didn't import: {exc}", guide(machine, "gphoto2"))
        return report
    if gp is None:
        return report.not_installed(_pip("gphoto2"))
    report.ok(f"python-gphoto2{_version(gp)}")
    return report


def check_acroname(machine: Machine) -> Report:
    report = Report("acroname")
    fix = guide(machine, "acroname")
    try:
        brainstem = _import(machine, "brainstem")
    except OSError as exc:
        report.problem(f"brainstem can't load its native library: {exc}", fix)
        return report
    except ImportError as exc:
        report.problem(f"brainstem didn't import: {exc}", fix)
        return report
    if brainstem is None:
        return report.not_installed(_pip("acroname"))
    report.ok(f"brainstem{_version(brainstem)}")
    return report


def check_foldio360(machine: Machine) -> Report:
    report = Report("foldio360")
    try:
        bleak = _import(machine, "bleak")
    except (ImportError, OSError) as exc:
        report.problem(f"bleak didn't import: {exc}", guide(machine, "foldio360"))
        return report
    if bleak is None:
        return report.not_installed(_pip("foldio360"))
    report.ok(f"bleak{_version(bleak)}")
    report.note(
        "the Bluetooth adapter and permission can't be checked without "
        "scanning; run `el-devices foldio scan`",
        guide(machine, "foldio360"),
    )
    return report


def check_ptouch(machine: Machine) -> Report:
    from educelab.devices.printers.ptouch import HOMEBREW_LIBUSB

    report = Report("ptouch")
    fix = guide(machine, "ptouch")
    if machine.platform == "win32":
        return report.not_supported(
            "Brother's Windows driver holds the printer (issue #60)"
        )
    try:
        usb = _import(machine, "usb")
        if usb is not None:
            libusb1 = machine.import_module("usb.backend.libusb1")
    except (ImportError, OSError) as exc:
        report.problem(f"pyusb didn't import: {exc}", fix)
        return report
    if usb is None:
        return report.not_installed(_pip("usb"))
    report.ok(f"pyusb{_version(usb)}")
    if libusb1.get_backend() is not None:
        report.ok("libusb")
        return report
    if machine.platform == "darwin":
        for candidate in HOMEBREW_LIBUSB:
            path = str(machine.path(candidate))
            if Path(path).exists() and libusb1.get_backend(
                find_library=lambda _, p=path: p
            ):
                report.ok(f"libusb from {candidate}")
                return report
    report.problem(
        "pyusb finds no libusb",
        "brew install libusb (macOS), sudo apt install libusb-1.0-0 (Debian, "
        "Ubuntu), sudo dnf install libusb1 (Fedora)",
    )
    return report


def _serial_check(
    backend: str, matches: Callable[[], Iterable[Any]], what: str
) -> Callable[[Machine], Report]:
    def check(machine: Machine) -> Report:
        from educelab.devices._serial import PortInfo

        report = Report(backend)
        try:
            serial = _import(machine, "serial")
            if serial is not None:
                list_ports = machine.import_module("serial.tools.list_ports")
        except (ImportError, OSError) as exc:
            report.problem(f"pyserial didn't import: {exc}", guide(machine, "serial"))
            return report
        if serial is None:
            return report.not_installed(_pip("serial"))
        report.ok(f"pyserial{_version(serial)}")
        ports = [
            PortInfo(p.device, p.vid, p.pid, p.serial_number, p.description)
            for p in list_ports.comports()
        ]
        found = [p for p in ports if any(m.matches(p) for m in matches())]
        listed = ", ".join(p.device for p in found)
        report.ok(f"{len(found)} {what} attached" + (f" ({listed})" if found else ""))
        if backend.startswith("misha"):
            _unnamed_misha(machine, report, ports)
        return report

    return check


def _unnamed_misha(machine: Machine, report: Report, ports: list) -> None:
    from educelab.devices._serial import PortMatch
    from educelab.devices.lights.misha import NAMED_PANELS

    bridges = PortMatch(vid=0x10C4, pid=0xEA60).matching(ports)
    for port in (p for p in bridges if not NAMED_PANELS.matches(p)):
        report.note(
            f"{port.device} is a CP2102N bridge without a MISHA name; if it's "
            "a MISHA panel, name it MISHA_<hex> or MISHA_VISNIR_<hex> so "
            "discovery finds it",
            guide(machine, "serial"),
        )


def _misha_matches() -> Iterable[Any]:
    from educelab.devices.lights.misha import ORIGINAL_PANELS

    return (ORIGINAL_PANELS,)


def _misha_visnir_matches() -> Iterable[Any]:
    from educelab.devices.lights.misha import VISNIR_PANELS

    return (VISNIR_PANELS,)


def _xlc_matches() -> Iterable[Any]:
    from educelab.devices.lights.xlc import BRIDGES

    return BRIDGES


def _xcarve_matches() -> Iterable[Any]:
    from educelab.devices.stages.xcarve import XCONTROLLERS

    return (XCONTROLLERS,)


BACKENDS: dict[str, Callable[[Machine], Report]] = {
    "acroname": check_acroname,
    "aravis": check_aravis,
    "foldio360": check_foldio360,
    "gentl": check_gentl,
    "gphoto2": check_gphoto2,
    "misha": _serial_check("misha", _misha_matches, "named original MISHA panel(s)"),
    "misha-visnir": _serial_check(
        "misha-visnir", _misha_visnir_matches, "named MISHA VIS-NIR panel(s)"
    ),
    "ptouch": check_ptouch,
    "spinnaker": check_spinnaker,
    "xcarve": _serial_check("xcarve", _xcarve_matches, "X-Controller(s)"),
    "xlc": _serial_check("xlc", _xlc_matches, "XLC2 bridge(s)"),
}


def check_backend(machine: Machine, backend: str) -> Report:
    """Check one backend, by its ``el-devices discover`` name."""
    return BACKENDS[backend](machine)


# --- the machine -------------------------------------------------------------


@dataclass(frozen=True)
class UnopenableDevice:
    """An attached USB device from a known vendor this user can't open."""

    known: KnownDevice
    vendor_id: str
    product_id: str
    node: str

    def __str__(self) -> str:
        return f"{self.known.name} {self.vendor_id}:{self.product_id} at {self.node}"


def unopenable_devices(machine: Machine) -> list[UnopenableDevice]:
    """Attached known-vendor USB devices this user can't open (Linux only)."""
    if machine.platform != "linux":
        return []
    devices = machine.path("/sys/bus/usb/devices")
    if not devices.is_dir():
        return []
    found = []
    for entry in sorted(devices.iterdir()):
        try:
            vendor_id = (entry / "idVendor").read_text().strip()
            product_id = (entry / "idProduct").read_text().strip()
        except OSError:
            continue  # interfaces have neither
        known = known_device(vendor_id, product_id)
        if known is None:
            continue
        try:
            bus = int((entry / "busnum").read_text())
            dev = int((entry / "devnum").read_text())
        except (OSError, ValueError):
            continue
        node = f"/dev/bus/usb/{bus:03d}/{dev:03d}"
        path = machine.path(node)
        if path.exists() and not machine.can_open(path):
            found.append(UnopenableDevice(known, vendor_id, product_id, node))
    return found


def check_machine(machine: Machine) -> list[Finding]:
    """Checks that several backends rely on, for this platform."""
    if machine.platform == "linux":
        return [*_linux_findings(machine)]
    if machine.platform == "darwin":
        return [*_macos_findings(machine)]
    return []


def _linux_findings(machine: Machine) -> Iterator[Finding]:
    prep = guide(machine, "machine-prep")
    fix = f"{INSTALL_RULES}\n{prep}"
    installed = installed_text(machine.path(UDEV_RULES.target))
    # Rules from elsewhere (the vendor's SDK, the distro, a manual setup) also
    # work, so only an unopenable device, reported below, is a problem.
    if installed is None:
        yield Finding("the udev rules aren't installed", None, fix, _USB)
    elif installed != shipped_text(UDEV_RULES):
        yield Finding(
            "the udev rules differ from the ones this package ships", None, fix, _USB
        )
    else:
        yield Finding(f"udev rules in {UDEV_RULES.target}", affects=_USB)

    try:
        usbfs: int | None = int(machine.path(USBFS_PARAMETER).read_text())
    except (OSError, ValueError):
        usbfs = None
    if usbfs is not None:
        enough = usbfs_is_enough(usbfs)
        text = f"usbfs_memory_mb is {usbfs}"
        if not enough:
            text += f"; cameras need {USBFS_MEMORY_MB} for whole frames"
        yield Finding(text, enough, None if enough else fix, _CAMERAS)

    blocked = unopenable_devices(machine)
    if blocked:
        listed = "\n".join(f"  {device}" for device in blocked)
        affects = frozenset(b for d in blocked for b in d.known.backends)
        yield Finding(
            f"{machine.user} can't open {len(blocked)} attached USB "
            f"{'device' if len(blocked) == 1 else 'devices'}:\n{listed}",
            False,
            fix,
            affects,
        )

    yield from _serial_group(machine)


def _serial_group(machine: Machine) -> Iterator[Finding]:
    try:
        lines = machine.path("/etc/group").read_text().splitlines()
    except OSError:
        return
    members = {}
    for line in lines:
        parts = line.split(":")
        if len(parts) == 4:
            members[parts[0]] = set(filter(None, parts[3].split(",")))
    # Debian, Ubuntu and Fedora use dialout; Arch uses uucp.
    group = next((g for g in ("dialout", "uucp") if g in members), None)
    if group is None:
        return
    serial = guide(machine, "serial")
    if group in machine.group_names():
        yield Finding(f"{machine.user} is in the {group} group", affects=_SERIAL)
    elif machine.user in members[group]:
        yield Finding(
            f"{machine.user} was added to the {group} group since logging in",
            False,
            f"Reboot: logging out may not be enough.\n{serial}",
            _SERIAL,
        )
    else:
        yield Finding(
            f"{machine.user} isn't in the {group} group, so serial ports won't open",
            False,
            f"sudo usermod -aG {group} {machine.user}, then reboot\n{serial}",
            _SERIAL,
        )


def _macos_findings(machine: Machine) -> Iterator[Finding]:
    try:
        running = machine.run(["pgrep", "-x", "ptpcamerad"]).returncode == 0
    except OSError:
        return
    if running:
        yield Finding(
            "ptpcamerad is running and claims every camera it sees",
            False,
            "quit Image Capture and Photos, run `killall -9 ptpcamerad` once, "
            f"then open the camera straight away\n{guide(machine, 'gphoto2')}",
            frozenset({"gphoto2"}),
        )
