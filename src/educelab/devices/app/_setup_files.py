"""Setup files shipped with the package, and where they're installed on Linux."""

from dataclasses import dataclass
from importlib.resources import files
from pathlib import PurePosixPath


@dataclass(frozen=True)
class ShippedFile:
    """A file in ``app/_files`` and the absolute path it's installed to."""

    name: str
    target: PurePosixPath


UDEV_RULES = ShippedFile(
    "70-educelab-devices.rules",
    PurePosixPath("/etc/udev/rules.d/70-educelab-devices.rules"),
)
# A tmpfiles.d line rather than modprobe.d options: usbcore is usually built
# into the kernel, where modprobe.d options are never read.
USBFS_CONFIG = ShippedFile(
    "educelab-devices-usbfs.conf",
    PurePosixPath("/etc/tmpfiles.d/educelab-devices-usbfs.conf"),
)
SHIPPED = (UDEV_RULES, USBFS_CONFIG)

USBFS_PARAMETER = PurePosixPath("/sys/module/usbcore/parameters/usbfs_memory_mb")
USBFS_MEMORY_MB = 1000


def shipped_text(shipped: ShippedFile) -> str:
    """The contents of a shipped file."""
    return files("educelab.devices.app").joinpath("_files", shipped.name).read_text()
