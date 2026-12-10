import pytest

from educelab.devices.app import setup
from educelab.devices.app._setup_files import (
    SHIPPED,
    UDEV_RULES,
    USBFS_PARAMETER,
    shipped_text,
)
from educelab.devices.app.cli import main
from fakes.machine import FakeRunner, fake_machine

RELOAD = ["udevadm", "control", "--reload-rules"]
TRIGGER = ["udevadm", "trigger"]


@pytest.fixture
def root(tmp_path):
    parameter = tmp_path / str(USBFS_PARAMETER).lstrip("/")
    parameter.parent.mkdir(parents=True)
    parameter.write_text("16\n")
    return tmp_path


def _installed(machine):
    return {s.name: machine.path(s.target) for s in SHIPPED}


def _usbfs(machine):
    return machine.path(USBFS_PARAMETER).read_text().strip()


def test_installs_the_files_reloads_udev_and_raises_usbfs_as_root(root, capsys):
    machine = fake_machine(root, is_root=True)
    assert setup.install_rules(machine) == 0
    for shipped in SHIPPED:
        assert machine.path(shipped.target).read_text() == shipped_text(shipped)
    assert machine.run.commands == [RELOAD, TRIGGER]
    assert _usbfs(machine) == "1000"
    out = capsys.readouterr().out
    assert str(UDEV_RULES.target) in out
    assert "replug" in out.lower()


def test_without_root_prints_the_sudo_command_and_writes_nothing(root, capsys):
    machine = fake_machine(root, is_root=False)
    assert setup.install_rules(machine) == 1
    assert not any(path.exists() for path in _installed(machine).values())
    assert machine.run.commands == []
    assert _usbfs(machine) == "16"
    out = capsys.readouterr().out
    # sudo drops the venv from PATH, so the command names the venv's Python.
    assert "sudo /home/lab/.venv/bin/python -m educelab.devices" in out
    assert "setup install-rules" in out


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_refuses_off_linux(root, capsys, platform):
    machine = fake_machine(root, platform=platform, is_root=True)
    assert setup.install_rules(machine) == 1
    assert not any(path.exists() for path in _installed(machine).values())
    assert machine.run.commands == []
    assert "Linux" in capsys.readouterr().out


def test_up_to_date_machine_needs_nothing_and_no_root(root, capsys):
    machine = fake_machine(root, is_root=True)
    setup.install_rules(machine)
    capsys.readouterr()
    again = fake_machine(root, is_root=False)
    assert setup.install_rules(again) == 0
    assert again.run.commands == []
    assert "already" in capsys.readouterr().out


def test_raises_usbfs_when_only_the_live_value_is_low(root):
    machine = fake_machine(root, is_root=True)
    setup.install_rules(machine)
    machine.path(USBFS_PARAMETER).write_text("16\n")
    rerun = fake_machine(root, is_root=True)
    assert setup.install_rules(rerun) == 0
    assert _usbfs(rerun) == "1000"


def test_leaves_unlimited_usbfs_alone(root):
    machine = fake_machine(root, is_root=True)
    machine.path(USBFS_PARAMETER).write_text("0\n")
    assert setup.install_rules(machine) == 0
    assert _usbfs(machine) == "0"


def test_works_without_the_usbfs_parameter(tmp_path):
    machine = fake_machine(tmp_path, is_root=True)
    assert setup.install_rules(machine) == 0
    assert machine.path(UDEV_RULES.target).exists()


def test_reports_missing_udevadm(root, capsys):
    machine = fake_machine(root, is_root=True, run=FakeRunner(missing={"udevadm"}))
    assert setup.install_rules(machine) == 1
    assert "udevadm" in capsys.readouterr().out


def test_reports_a_failed_reload(root, capsys):
    runner = FakeRunner()
    runner.fail("udevadm control --reload-rules", stderr="bad rule")
    machine = fake_machine(root, is_root=True, run=runner)
    assert setup.install_rules(machine) == 1
    assert "bad rule" in capsys.readouterr().out


def test_cli_runs_install_rules_on_this_machine(root, monkeypatch):
    machine = fake_machine(root, is_root=True)
    monkeypatch.setattr(setup.Machine, "current", classmethod(lambda cls: machine))
    assert main(["setup", "install-rules"]) == 0
    assert machine.path(UDEV_RULES.target).exists()


def test_setup_needs_a_subcommand():
    with pytest.raises(SystemExit) as info:
        main(["setup"])
    assert info.value.code == 2
