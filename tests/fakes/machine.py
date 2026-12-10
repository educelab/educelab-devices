"""A `Machine` for ``el-devices setup`` tests: a temporary root and fakes."""

import importlib
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

from educelab.devices.app._machine import Machine


@dataclass
class FakeRunner:
    """Records commands and answers each with a canned result."""

    results: dict[str, subprocess.CompletedProcess[str]] = field(default_factory=dict)
    missing: set[str] = field(default_factory=set)
    commands: list[list[str]] = field(default_factory=list)

    def __call__(self, command: Sequence[str]) -> subprocess.CompletedProcess[str]:
        command = list(command)
        self.commands.append(command)
        if command[0] in self.missing:
            raise FileNotFoundError(command[0])
        key = " ".join(command)
        return self.results.get(key, subprocess.CompletedProcess(command, 0, "", ""))

    def fail(self, command: str, code: int = 1, stderr: str = "") -> None:
        self.results[command] = subprocess.CompletedProcess(
            command.split(), code, "", stderr
        )


class FakeImporter:
    """Imports real modules unless told a name is missing or replaced."""

    def __init__(self) -> None:
        self.modules: dict[str, ModuleType | Exception] = {}

    def __call__(self, name: str) -> ModuleType:
        found = self.modules.get(name)
        if isinstance(found, Exception):
            raise found
        if found is not None:
            return found
        return importlib.import_module(name)

    def missing(self, *names: str) -> None:
        for name in names:
            self.modules[name] = ModuleNotFoundError(f"No module named {name!r}")

    def module(self, name: str, **attributes: Any) -> ModuleType:
        module = ModuleType(name)
        vars(module).update(attributes)
        self.modules[name] = module
        return module


def fake_machine(root: Path, **overrides: Any) -> Machine:
    """A Linux machine run by a non-root user, rooted at ``root``."""
    unopenable: set[Path] = overrides.pop("unopenable", set())
    groups: set[str] = overrides.pop("groups", {"lab"})
    values: dict[str, Any] = {
        "platform": "linux",
        "root": root,
        "is_root": False,
        "executable": "/home/lab/.venv/bin/python",
        "environ": {},
        "python_version": (3, 12),
        "user": "lab",
        "run": FakeRunner(),
        "import_module": FakeImporter(),
        "group_names": lambda: set(groups),
        "can_open": lambda path: path not in unopenable,
    }
    values.update(overrides)
    return Machine(**values)
