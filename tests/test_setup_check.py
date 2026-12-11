import os
import re
import types
from pathlib import Path

import pytest

from educelab.devices.app import _checks, setup
from educelab.devices.app._setup_files import (
    UDEV_RULES,
    USBFS_PARAMETER,
    shipped_text,
)
from educelab.devices.app.cli import main
from fakes.machine import FakeRunner, fake_machine

# --- helpers -----------------------------------------------------------------


def _write(machine, path, text):
    target = machine.path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    return target


def _usb_device(machine, name, vid, pid, bus=1, dev=4):
    """A sysfs entry and its device node; returns the node."""
    for attribute, value in (
        ("idVendor", vid),
        ("idProduct", pid),
        ("busnum", str(bus)),
        ("devnum", str(dev)),
    ):
        _write(machine, f"/sys/bus/usb/devices/{name}/{attribute}", value + "\n")
    return _write(machine, f"/dev/bus/usb/{bus:03d}/{dev:03d}", "")


def _set_up_linux(machine):
    """A Linux machine with the rules installed and usbfs raised."""
    _write(machine, UDEV_RULES.target, shipped_text(UDEV_RULES))
    _write(machine, USBFS_PARAMETER, "1000\n")
    _write(machine, "/etc/group", "dialout:x:18:lab\n")
    _write(machine, "/etc/os-release", 'ID=fedora\nNAME="Fedora Linux"\n')


def _report(reports, backend):
    (report,) = [r for r in reports if r.backend == backend]
    return report


def _texts(findings, ok=None):
    return [f.text for f in findings if ok is None or f.ok is ok]


@pytest.fixture
def linux(tmp_path):
    machine = fake_machine(tmp_path, groups={"lab", "dialout"})
    _set_up_linux(machine)
    return machine


def _missing_all_sdks(machine):
    machine.import_module.missing(
        "PySpin", "gi", "genicam", "gphoto2", "brainstem", "serial", "bleak", "usb"
    )


# --- Python packages ---------------------------------------------------------


def test_a_missing_package_is_not_installed_and_names_the_extra(linux):
    _missing_all_sdks(linux)
    report = _checks.check_backend(linux, "gentl")
    assert report.state is _checks.State.NOT_INSTALLED
    assert 'pip install "educelab-devices[gentl]"' in report.fix


def test_pyspin_missing_points_to_the_guide(linux):
    _missing_all_sdks(linux)
    report = _checks.check_backend(linux, "spinnaker")
    assert report.state is _checks.State.NOT_INSTALLED
    assert report.fix.endswith("setup/fedora/#spinnaker")


def test_spinnaker_needs_python_3_12(linux):
    linux.python_version = (3, 13)
    _missing_all_sdks(linux)
    report = _checks.check_backend(linux, "spinnaker")
    assert report.state is _checks.State.NOT_SUPPORTED
    assert "3.12" in report.reason


def _fake_pyspin(machine, version):
    released = []

    class System:
        @staticmethod
        def GetInstance():
            return System()

        def GetLibraryVersion(self):
            return types.SimpleNamespace(
                major=version[0], minor=version[1], type=version[2], build=version[3]
            )

        def ReleaseInstance(self):
            released.append(True)

    machine.import_module.module("PySpin", System=System)
    return released


def test_spinnaker_reports_the_sdk_version_and_releases_the_system(linux):
    released = _fake_pyspin(linux, (4, 4, 0, 246))
    report = _checks.check_backend(linux, "spinnaker")
    assert report.state is _checks.State.READY
    assert "Spinnaker SDK 4.4.0.246" in _texts(report.findings, ok=True)
    assert released == [True]


def test_spinnaker_older_than_4_4_is_not_ready(linux):
    _fake_pyspin(linux, (4, 2, 0, 46))
    report = _checks.check_backend(linux, "spinnaker")
    assert report.state is _checks.State.NOT_READY
    (problem,) = [f for f in report.findings if f.ok is False]
    assert "4.2.0.46" in problem.text and "4.4.0" in problem.text


def test_a_package_that_fails_to_import_is_not_ready(linux):
    linux.import_module.modules["brainstem"] = ImportError(
        "This Linux platform/architecture is not supported"
    )
    report = _checks.check_backend(linux, "acroname")
    assert report.state is _checks.State.NOT_READY
    assert any("not supported" in t for t in _texts(report.findings, ok=False))


def test_brainstem_native_library_failure_is_named(linux):
    linux.import_module.modules["brainstem"] = OSError("VCRUNTIME140.dll not found")
    report = _checks.check_backend(linux, "acroname")
    assert report.state is _checks.State.NOT_READY
    (problem,) = [f for f in report.findings if f.ok is False]
    assert "native library" in problem.text
    assert problem.fix.endswith("#acroname")


@pytest.mark.parametrize(
    ("backend", "reason"),
    [("gphoto2", "Windows"), ("ptouch", "Windows"), ("aravis", "MSYS2")],
)
def test_backends_that_windows_lacks_are_not_supported(tmp_path, backend, reason):
    machine = fake_machine(tmp_path, platform="win32")
    _missing_all_sdks(machine)
    report = _checks.check_backend(machine, backend)
    assert report.state is _checks.State.NOT_SUPPORTED
    assert reason in report.reason


# --- Aravis ------------------------------------------------------------------


def _fake_gi(machine, *, typelib=True, library=True, versions=True):
    def require_version(namespace, version):
        if not typelib:
            raise ValueError(f"Namespace {namespace} not available")

    machine.import_module.module(
        "gi", __version__="3.58.1", require_version=require_version
    )
    if library:
        getters = (
            {
                "get_major_version": lambda: 0,
                "get_minor_version": lambda: 8,
                "get_micro_version": lambda: 36,
            }
            if versions
            else {}
        )
        machine.import_module.module("gi.repository.Aravis", **getters)
    else:
        machine.import_module.modules["gi.repository.Aravis"] = ImportError(
            "libaravis-0.8.so.0: cannot open shared object file"
        )


def test_aravis_ready(linux):
    _fake_gi(linux)
    report = _checks.check_backend(linux, "aravis")
    assert report.state is _checks.State.READY
    assert "Aravis 0.8.36" in _texts(report.findings, ok=True)
    assert "PyGObject 3.58.1" in _texts(report.findings, ok=True)


def test_aravis_without_version_functions_is_still_ready(linux):
    _fake_gi(linux, versions=False)
    report = _checks.check_backend(linux, "aravis")
    assert report.state is _checks.State.READY
    assert "Aravis (the typelib doesn't report its version)" in _texts(
        report.findings, ok=True
    )


def test_aravis_missing_typelib_names_gi_typelib_path(linux):
    _fake_gi(linux, typelib=False)
    linux.environ = {"GI_TYPELIB_PATH": "/usr/local/lib64/girepository-1.0"}
    report = _checks.check_backend(linux, "aravis")
    assert report.state is _checks.State.NOT_READY
    (problem,) = [f for f in report.findings if f.ok is False]
    assert "typelib" in problem.text
    assert "/usr/local/lib64/girepository-1.0" in problem.text


def test_aravis_library_that_wont_load_is_not_ready(linux):
    _fake_gi(linux, library=False)
    report = _checks.check_backend(linux, "aravis")
    assert report.state is _checks.State.NOT_READY
    assert any("libaravis" in t for t in _texts(report.findings, ok=False))


# --- GenTL -------------------------------------------------------------------


def _fake_genicam(machine, broken=()):
    class GenericException(Exception):
        pass

    class Producer:
        def open(self, path):
            if Path(path).name in broken:
                raise GenericException(f"can't load {path}")

        def close(self):
            pass

    gentl = types.SimpleNamespace(
        GenTLProducer=types.SimpleNamespace(create_producer=Producer),
        GenericException=GenericException,
    )
    machine.import_module.module("genicam", gentl=gentl)
    machine.import_module.module("genicam.gentl")


def _producers(tmp_path, *names):
    folder = tmp_path / "cti"
    folder.mkdir()
    for name in names:
        (folder / name).write_text("")
    return folder


def test_gentl_lists_producers_that_load(linux, tmp_path):
    _fake_genicam(linux)
    folder = _producers(tmp_path, "ids_u3vgentl.cti")
    linux.environ = {"GENICAM_GENTL64_PATH": str(folder)}
    report = _checks.check_backend(linux, "gentl")
    assert report.state is _checks.State.READY
    assert any("ids_u3vgentl.cti" in t for t in _texts(report.findings, ok=True))


def test_gentl_without_producers_is_not_ready(linux):
    _fake_genicam(linux)
    report = _checks.check_backend(linux, "gentl")
    assert report.state is _checks.State.NOT_READY
    (problem,) = [f for f in report.findings if f.ok is False]
    assert "GENICAM_GENTL64_PATH" in problem.text and "not set" in problem.text


def test_gentl_names_a_producer_that_fails_and_uses_the_rest(linux, tmp_path):
    _fake_genicam(linux, broken={"broken.cti"})
    folder = _producers(tmp_path, "broken.cti", "good.cti")
    linux.environ = {"GENICAM_GENTL64_PATH": str(folder)}
    report = _checks.check_backend(linux, "gentl")
    assert report.state is _checks.State.READY
    assert any("broken.cti" in t for t in _texts(report.findings, ok=None))


def test_gentl_with_only_failing_producers_is_not_ready(linux, tmp_path):
    _fake_genicam(linux, broken={"broken.cti"})
    folder = _producers(tmp_path, "broken.cti")
    linux.environ = {"GENICAM_GENTL64_PATH": str(folder)}
    report = _checks.check_backend(linux, "gentl")
    assert report.state is _checks.State.NOT_READY


def test_gentl_warns_about_the_ids_proxy_beside_its_producer(linux, tmp_path):
    _fake_genicam(linux)
    folder = _producers(tmp_path, "ids_proxygentl.cti", "ids_u3vgentl.cti")
    linux.environ = {"GENICAM_GENTL64_PATH": str(folder)}
    report = _checks.check_backend(linux, "gentl")
    assert report.state is _checks.State.NOT_READY
    (problem,) = [f for f in report.findings if f.ok is False]
    assert "ids_proxygentl.cti" in problem.text
    assert problem.fix.endswith("#gentl")


def test_gentl_path_may_name_a_producer_file(linux, tmp_path):
    _fake_genicam(linux)
    folder = _producers(tmp_path, "ids_proxygentl.cti", "ids_u3vgentl.cti")
    linux.environ = {"GENICAM_GENTL64_PATH": str(folder / "ids_u3vgentl.cti")}
    report = _checks.check_backend(linux, "gentl")
    assert report.state is _checks.State.READY


# --- other backends ----------------------------------------------------------


def _fake_comports(machine, *ports):
    machine.import_module.module("serial")
    machine.import_module.module(
        "serial.tools.list_ports",
        comports=lambda: [
            types.SimpleNamespace(
                device=device, vid=vid, pid=pid, serial_number=serial, description=""
            )
            for device, vid, pid, serial in ports
        ],
    )


def test_misha_lists_named_panels_and_flags_unnamed_bridges(linux):
    _fake_comports(
        linux,
        ("/dev/ttyUSB0", 0x10C4, 0xEA60, "MISHA_2108d7a8"),
        ("/dev/ttyUSB1", 0x10C4, 0xEA60, "a1b2c3d4e5f6"),
    )
    report = _checks.check_backend(linux, "misha")
    assert report.state is _checks.State.READY
    assert any(
        "1 named original MISHA panel" in t for t in _texts(report.findings, ok=True)
    )
    (note,) = [f for f in report.findings if f.ok is None]
    assert "/dev/ttyUSB1" in note.text and note.fix.endswith("#serial")


def _both_led_sets_and_an_unnamed_bridge(machine):
    _fake_comports(
        machine,
        ("/dev/ttyUSB0", 0x10C4, 0xEA60, "MISHA_2108d7a8"),
        ("/dev/ttyUSB1", 0x10C4, 0xEA60, "MISHA_VISNIR_bc4a3981"),
        ("/dev/ttyUSB2", 0x10C4, 0xEA60, "a1b2c3d4e5f6"),
    )


@pytest.mark.parametrize(
    ("backend", "listed", "what"),
    [
        ("misha", "/dev/ttyUSB0", "1 named original MISHA panel"),
        ("misha-visnir", "/dev/ttyUSB1", "1 named MISHA VIS-NIR panel"),
    ],
)
def test_each_misha_led_set_lists_only_its_own_panels(linux, backend, listed, what):
    _both_led_sets_and_an_unnamed_bridge(linux)
    report = _checks.check_backend(linux, backend)
    assert report.state is _checks.State.READY
    (found,) = [t for t in _texts(report.findings, ok=True) if what in t]
    assert f"({listed})" in found


@pytest.mark.parametrize("backend", ["misha", "misha-visnir"])
def test_a_named_panel_of_the_other_led_set_isnt_called_unnamed(linux, backend):
    _both_led_sets_and_an_unnamed_bridge(linux)
    report = _checks.check_backend(linux, backend)
    (note,) = [f for f in report.findings if f.ok is None]
    assert "/dev/ttyUSB2" in note.text


def test_an_unnamed_bridge_is_noted_once_for_both_misha_backends(command, capsys):
    _missing_all_sdks(command)
    _both_led_sets_and_an_unnamed_bridge(command)
    main(["setup", "check", "--backend", "misha", "--backend", "misha-visnir"])
    out = capsys.readouterr().out
    assert out.count("without a MISHA name") == 1
    assert "MISHA_VISNIR_" in out


def test_ptouch_without_libusb_is_not_ready(linux):
    linux.import_module.module("usb")
    linux.import_module.module(
        "usb.backend.libusb1", get_backend=lambda find_library=None: None
    )
    report = _checks.check_backend(linux, "ptouch")
    assert report.state is _checks.State.NOT_READY
    (problem,) = [f for f in report.findings if f.ok is False]
    assert "libusb" in problem.text and "dnf install libusb1" in problem.fix


def test_ptouch_finds_homebrews_libusb_on_macos(tmp_path):
    machine = fake_machine(tmp_path, platform="darwin")
    _write(machine, "/opt/homebrew/lib/libusb-1.0.dylib", "")
    seen = []

    def get_backend(find_library=None):
        if find_library is None:
            return None
        seen.append(find_library("usb-1.0"))
        return object()

    machine.import_module.module("usb")
    machine.import_module.module("usb.backend.libusb1", get_backend=get_backend)
    report = _checks.check_backend(machine, "ptouch")
    assert report.state is _checks.State.READY
    assert seen == [str(machine.path("/opt/homebrew/lib/libusb-1.0.dylib"))]


def test_foldio360_notes_what_it_cant_check(linux):
    linux.import_module.module("bleak")
    report = _checks.check_backend(linux, "foldio360")
    assert report.state is _checks.State.READY
    (note,) = [f for f in report.findings if f.ok is None]
    assert "Bluetooth" in note.text


# --- machine checks ----------------------------------------------------------


def test_set_up_linux_machine_has_no_problems(linux):
    assert [f for f in _checks.check_machine(linux) if f.ok is False] == []


def test_unopenable_known_devices_are_named_with_their_backends(linux):
    node = _usb_device(linux, "2-1", "1e10", "3300", bus=2, dev=4)
    _usb_device(linux, "1-3", "24ff", "0013", bus=1, dev=7)
    _usb_device(linux, "1-4", "046d", "c52b", bus=1, dev=8)  # a mouse
    linux.can_open = lambda path: path != node
    (problem,) = [f for f in _checks.check_machine(linux) if f.ok is False]
    assert "FLIR 1e10:3300" in problem.text
    assert "/dev/bus/usb/002/004" in problem.text
    assert "Acroname" not in problem.text
    assert problem.affects == {"spinnaker", "aravis", "gentl"}
    assert "el-devices setup install-rules" in problem.fix


def test_brother_matches_only_the_pt_1950(linux):
    node = _usb_device(linux, "1-2", "04f9", "0042")  # a Brother scanner
    linux.can_open = lambda path: path != node
    assert [f for f in _checks.check_machine(linux) if f.ok is False] == []


def test_missing_rules_file_is_only_a_note_when_devices_open(linux):
    linux.path(UDEV_RULES.target).unlink()
    findings = _checks.check_machine(linux)
    assert [f for f in findings if f.ok is False] == []
    (note,) = [f for f in findings if f.ok is None]
    assert "udev rules" in note.text
    assert "el-devices setup install-rules" in note.fix


def test_other_rules_file_is_only_a_note_when_devices_open(linux):
    _write(linux, UDEV_RULES.target, "# someone else's rules\n")
    findings = _checks.check_machine(linux)
    assert [f for f in findings if f.ok is False] == []
    (note,) = [f for f in findings if f.ok is None]
    assert "differ" in note.text


def test_missing_rules_file_with_a_blocked_device_is_a_problem(linux):
    linux.path(UDEV_RULES.target).unlink()
    node = _usb_device(linux, "2-1", "1e10", "3300", bus=2, dev=4)
    linux.can_open = lambda path: path != node
    (problem,) = [f for f in _checks.check_machine(linux) if f.ok is False]
    assert "can't open" in problem.text
    assert "el-devices setup install-rules" in problem.fix


@pytest.mark.parametrize(("value", "ok"), [("16", False), ("1000", True), ("0", True)])
def test_usbfs_memory(linux, value, ok):
    _write(linux, USBFS_PARAMETER, value + "\n")
    (finding,) = [f for f in _checks.check_machine(linux) if "usbfs" in f.text]
    assert finding.ok is ok
    assert finding.affects == {"spinnaker", "aravis", "gentl"}


def test_user_outside_the_serial_group_is_told_to_join_and_reboot(tmp_path):
    machine = fake_machine(tmp_path, groups={"lab"})
    _set_up_linux(machine)
    _write(machine, "/etc/group", "dialout:x:18:\n")
    (problem,) = [f for f in _checks.check_machine(machine) if f.ok is False]
    assert "dialout" in problem.text
    assert "sudo usermod -aG dialout lab" in problem.fix
    assert "reboot" in problem.fix.lower()
    assert problem.affects == {"misha", "misha-visnir", "xlc", "xcarve"}


def test_user_added_to_the_group_since_login_is_told_to_reboot(tmp_path):
    machine = fake_machine(tmp_path, groups={"lab"})
    _set_up_linux(machine)  # /etc/group lists lab in dialout
    (problem,) = [f for f in _checks.check_machine(machine) if f.ok is False]
    assert "since" in problem.text
    assert "usermod" not in problem.fix


def test_arch_uses_uucp(tmp_path):
    machine = fake_machine(tmp_path, groups={"lab", "uucp"})
    _set_up_linux(machine)
    _write(machine, "/etc/group", "uucp:x:14:lab\n")
    (finding,) = [f for f in _checks.check_machine(machine) if "uucp" in f.text]
    assert finding.ok is True


def test_ptpcamerad_running_on_macos_is_a_problem_for_gphoto2(tmp_path):
    machine = fake_machine(tmp_path, platform="darwin")
    (problem,) = [f for f in _checks.check_machine(machine) if f.ok is False]
    assert "ptpcamerad" in problem.text
    assert "killall -9 ptpcamerad" in problem.fix
    assert problem.affects == {"gphoto2"}
    assert machine.run.commands == [["pgrep", "-x", "ptpcamerad"]]


def test_macos_without_ptpcamerad_has_no_problems(tmp_path):
    runner = FakeRunner()
    runner.fail("pgrep -x ptpcamerad")
    machine = fake_machine(tmp_path, platform="darwin", run=runner)
    assert [f for f in _checks.check_machine(machine) if f.ok is False] == []


def test_windows_has_no_machine_checks(tmp_path):
    machine = fake_machine(tmp_path, platform="win32")
    assert _checks.check_machine(machine) == []
    assert machine.run.commands == []


@pytest.mark.parametrize(
    ("os_release", "page"),
    [
        ("ID=fedora\n", "setup/fedora/"),
        ("ID=ubuntu\nID_LIKE=debian\n", "setup/ubuntu/"),
        ('ID=pop\nID_LIKE="ubuntu debian"\n', "setup/ubuntu/"),
        ("ID=arch\n", None),
    ],
)
def test_guide_links_go_to_the_distribution_page(tmp_path, os_release, page):
    machine = fake_machine(tmp_path)
    _write(machine, "/etc/os-release", os_release)
    link = _checks.guide(machine, "aravis")
    if page is None:
        # No page for this distribution: the index helps pick one.
        assert link == f"{_checks.DOCS_URL}setup/"
    else:
        assert link == f"{_checks.DOCS_URL}{page}#aravis"


# --- the command -------------------------------------------------------------


@pytest.fixture
def command(linux, monkeypatch):
    monkeypatch.setattr(setup.Machine, "current", classmethod(lambda cls: linux))
    return linux


def test_check_exits_zero_when_installed_backends_are_ready(command, capsys):
    _missing_all_sdks(command)
    command.import_module.module("bleak")
    assert main(["setup", "check"]) == 0
    out = capsys.readouterr().out
    assert re.search(r"foldio360 +ready", out)
    assert re.search(r"gentl +not installed", out)


def test_check_exits_one_when_an_installed_backend_has_a_problem(command, capsys):
    _missing_all_sdks(command)
    _fake_genicam(command)
    assert main(["setup", "check"]) == 1
    out = capsys.readouterr().out
    assert re.search(r"gentl +not ready", out)
    assert "fix: https://educelab.github.io/educelab-devices/setup/fedora/#gentl" in out


def test_check_fails_a_requested_backend_that_isnt_installed(command, capsys):
    _missing_all_sdks(command)
    assert main(["setup", "check", "--backend", "gphoto2"]) == 1
    out = capsys.readouterr().out
    assert re.search(r"gphoto2 +not installed", out)
    assert "aravis" not in out


def test_check_fails_a_backend_blocked_by_a_machine_problem(command, capsys):
    _missing_all_sdks(command)
    command.import_module.module("serial")
    _fake_comports(command)
    _write(command, "/etc/group", "dialout:x:18:\n")
    command.group_names = lambda: {"lab"}
    assert main(["setup", "check", "--backend", "misha"]) == 1
    out = capsys.readouterr().out
    assert re.search(r"misha +not ready", out)
    assert "dialout" in out
    # Machine problems for backends that weren't asked about aren't shown.
    assert "usbfs" not in out


def test_check_skips_machine_problems_of_backends_not_installed(command, capsys):
    _missing_all_sdks(command)
    command.import_module.module("bleak")
    command.path(USBFS_PARAMETER).write_text("16\n")
    assert main(["setup", "check"]) == 0
    out = capsys.readouterr().out
    assert "usbfs" not in out
    assert "FAIL" not in out


def test_check_lists_backends_first_and_details_only_for_problems(command, capsys):
    _missing_all_sdks(command)
    _fake_genicam(command)
    command.import_module.module("bleak")
    main(["setup", "check"])
    out = capsys.readouterr().out
    summary, details = out.split("\n\n", 1)
    assert summary.startswith("Backends\n")
    assert re.search(r"foldio360 +ready", summary)
    assert details.startswith("gentl\n")
    assert "foldio360" not in details


def test_check_is_plain_when_not_a_terminal(command, capsys):
    _missing_all_sdks(command)
    main(["setup", "check"])
    assert "\033" not in capsys.readouterr().out


def test_check_colors_when_asked(command, capsys):
    _missing_all_sdks(command)
    main(["setup", "check", "--color", "always"])
    assert "\033[" in capsys.readouterr().out


@pytest.mark.parametrize("env", [{"NO_COLOR": "1"}, {"TERM": "dumb"}])
def test_auto_color_respects_no_color_and_dumb_terminals(command, capsys, env):
    command.environ = env
    assert setup._use_color(command, "auto") is False


def test_check_rejects_unknown_backends(command):
    with pytest.raises(SystemExit) as info:
        main(["setup", "check", "--backend", "nonesuch"])
    assert info.value.code == 2


def test_check_covers_every_discover_backend():
    from educelab.devices.app import discover

    assert set(_checks.BACKENDS) == {b.name for b in discover.BACKENDS}


def test_check_output_is_ascii(command, capsys):
    # Windows consoles with legacy code pages can't print ✓ and ✗.
    _missing_all_sdks(command)
    main(["setup", "check"])
    capsys.readouterr().out.encode("ascii")


def test_find_producers_reads_the_given_environment(tmp_path):
    from educelab.devices.cameras.gentl import find_producers

    folder = _producers(tmp_path, "a.cti", "notes.txt")
    env = {"GENICAM_GENTL64_PATH": os.pathsep.join([str(folder), ""])}
    assert find_producers(env) == [str(folder / "a.cti")]


def test_several_blocked_devices_are_counted_and_each_listed(linux):
    nodes = [
        _usb_device(linux, f"2-{n}", "1e10", "3300", bus=2, dev=n + 3)
        for n in (1, 2, 3)
    ]
    linux.can_open = lambda path: path not in nodes
    (problem,) = [f for f in _checks.check_machine(linux) if f.ok is False]
    first, *listed = problem.text.splitlines()
    assert first == "lab can't open 3 attached USB devices:"
    assert len(listed) == 3
