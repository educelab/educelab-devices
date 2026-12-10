"""What ``el-devices setup`` reads from and changes on the machine.

Everything goes through one `Machine`, so tests can stand in a fake
filesystem root, environment, importer and command runner.
"""

import getpass
import importlib
import os
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from types import ModuleType


def _run(command: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(command), capture_output=True, text=True, check=False, timeout=30
    )


def _group_names() -> set[str]:
    # The process's groups, not /etc/group: a new group needs a new login.
    try:
        import grp
    except ImportError:  # Windows
        return set()
    names = set()
    # getgroups() may leave out the primary group.
    for gid in {*os.getgroups(), os.getgid()}:
        try:
            names.add(grp.getgrgid(gid).gr_name)
        except KeyError:
            continue
    return names


def _user() -> str:
    try:
        return getpass.getuser()
    except (KeyError, OSError):  # no passwd entry, e.g. a container's arbitrary uid
        return str(os.getuid()) if hasattr(os, "getuid") else "unknown"


def _can_open(path: Path) -> bool:
    return os.access(path, os.R_OK | os.W_OK)


@dataclass
class Machine:
    """The machine ``setup`` inspects.

    Attributes:
        platform: ``sys.platform``.
        root: The filesystem root that absolute paths are read under.
        is_root: Whether the process may write system files.
        executable: The Python running ``el-devices``.
        environ: Environment variables.
        python_version: ``(major, minor)``.
        user: The current user's name.
        run: Runs a command and returns its result; never raises for a
            nonzero exit.
        import_module: Imports a module by name.
        group_names: The current process's group names.
        can_open: Whether this user can read and write a device node.
    """

    platform: str
    root: Path
    is_root: bool
    executable: str
    environ: Mapping[str, str]
    python_version: tuple[int, int]
    user: str
    run: Callable[[Sequence[str]], subprocess.CompletedProcess[str]]
    import_module: Callable[[str], ModuleType]
    group_names: Callable[[], set[str]]
    can_open: Callable[[Path], bool]

    @classmethod
    def current(cls) -> "Machine":
        geteuid = getattr(os, "geteuid", None)
        return cls(
            platform=sys.platform,
            root=Path("/"),
            is_root=geteuid is not None and geteuid() == 0,
            executable=sys.executable,
            environ=os.environ,
            python_version=(sys.version_info.major, sys.version_info.minor),
            user=_user(),
            run=_run,
            import_module=importlib.import_module,
            group_names=_group_names,
            can_open=_can_open,
        )

    def path(self, absolute: PurePosixPath | str) -> Path:
        """``absolute`` under this machine's root."""
        return self.root / str(absolute).lstrip("/")
