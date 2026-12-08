import re
import shutil
import subprocess

import pytest

from educelab.devices.app import _usb
from educelab.devices.app._setup_files import (
    UDEV_RULES,
    USBFS_CONFIG,
    shipped_text,
)

# KEY, optional {attribute}, operator, quoted value.
_ASSIGNMENT = re.compile(r'^([A-Z_]+)(\{[^}]+\})?(==|!=|\+=|-=|:=|=)"([^"]*)"$')
_KEYS = {"SUBSYSTEM", "ATTR", "ATTRS", "MODE", "TAG", "GROUP", "ENV", "ACTION"}


def _rule_lines(text: str) -> list[str]:
    lines = [line.strip() for line in text.splitlines()]
    return [line for line in lines if line and not line.startswith("#")]


def _parse(line: str) -> list[tuple[str, str | None, str, str]]:
    fields = []
    for token in (t.strip() for t in line.split(",")):
        match = _ASSIGNMENT.match(token)
        assert match, f"not a udev assignment: {token!r} in {line!r}"
        key, attribute, operator, value = match.groups()
        assert key in _KEYS, f"unexpected key {key} in {line!r}"
        fields.append((key, attribute and attribute[1:-1], operator, value))
    return fields


def test_rules_file_parses_as_udev_rules():
    lines = _rule_lines(shipped_text(UDEV_RULES))
    assert lines
    for line in lines:
        _parse(line)


def test_rules_cover_every_known_usb_device_and_nothing_else():
    covered = set()
    for line in _rule_lines(shipped_text(UDEV_RULES)):
        fields = {(key, attr): value for key, attr, _, value in _parse(line)}
        assert fields[("SUBSYSTEM", None)] == "usb"
        assert fields[("MODE", None)] == "0666"
        covered.add((fields[("ATTR", "idVendor")], fields.get(("ATTR", "idProduct"))))
    expected = {(d.vendor_id, d.product_id) for d in _usb.KNOWN_DEVICES}
    assert covered == expected


def test_rules_match_the_device_itself_not_its_parents():
    # ATTRS would also match every device plugged into an Acroname hub.
    assert "ATTRS{" not in shipped_text(UDEV_RULES)


def test_known_devices_include_the_lab_vendors():
    ids = {(d.vendor_id, d.product_id) for d in _usb.KNOWN_DEVICES}
    lab = {("1e10", None), ("1409", None), ("24ff", None), ("04b0", None)}
    assert lab <= ids
    assert ("04f9", "2019") in ids
    # Brother also makes scanners and other printers.
    assert ("04f9", None) not in ids


def test_known_device_ids_are_lowercase_hex():
    for device in _usb.KNOWN_DEVICES:
        assert re.fullmatch(r"[0-9a-f]{4}", device.vendor_id)
        assert device.product_id is None or re.fullmatch(
            r"[0-9a-f]{4}", device.product_id
        )


def test_usbfs_config_raises_usbfs_memory_to_1000():
    lines = _rule_lines(shipped_text(USBFS_CONFIG))
    assert lines == ["w /sys/module/usbcore/parameters/usbfs_memory_mb - - - - 1000"]


@pytest.mark.skipif(shutil.which("udevadm") is None, reason="needs udevadm")
def test_udevadm_accepts_the_rules(tmp_path):
    path = tmp_path / "70-educelab-devices.rules"
    path.write_text(shipped_text(UDEV_RULES))
    result = subprocess.run(
        ["udevadm", "verify", str(path)], capture_output=True, text=True, check=False
    )
    if "verify" in result.stderr and "Unknown command" in result.stderr:
        pytest.skip("udevadm predates `verify` (systemd 254)")
    assert result.returncode == 0, result.stderr
