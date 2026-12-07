"""Errors raised by devices.

Every error a device raises for a hardware or connection problem is a
`DeviceError`. Invalid arguments raise the usual built-ins: `KeyError` for an
unknown channel, axis, port, or setting name, and `ValueError` for an
out-of-range value.
"""

import importlib
from collections.abc import Mapping
from types import ModuleType
from typing import Literal

__all__ = [
    "CommandRejected",
    "DeviceBusy",
    "DeviceError",
    "DeviceNotFound",
    "DeviceTimeout",
    "FocusLimitReached",
    "NotConnected",
    "PositionError",
    "PreviewError",
    "PrintError",
    "StreamStalled",
    "import_optional",
]


class DeviceError(Exception):
    """Base class for errors raised by devices."""


class DeviceNotFound(DeviceError):
    """The device could not be found or opened at the given address."""


class NotConnected(DeviceError):
    """The device is not open, or its connection was lost."""


class DeviceTimeout(DeviceError, TimeoutError):
    """The device did not respond or finish within the allowed time."""


class StreamStalled(DeviceTimeout):
    """A camera stopped sending frames while it was free-running.

    ``counters`` holds what the camera and its library counted when the stall
    was found (for a GenICam camera, its ``diagnostics()``), or is empty if
    they couldn't be read.
    """

    def __init__(self, message: str, counters: Mapping[str, int] | None = None):
        super().__init__(message)
        self.counters = dict(counters or {})

    def __reduce__(self) -> tuple[type, tuple[str, dict[str, int]]]:
        # Keeps the counters through pickling, e.g. across a process pool.
        return type(self), (str(self), self.counters)


class CommandRejected(DeviceError):
    """The device received a command and refused it."""


class DeviceBusy(DeviceError):
    """The device is held by another process or is busy with another operation."""


class PositionError(DeviceError):
    """A stage cannot reach or trust a position.

    Raised for targets outside an axis's limits, moves on a stage that needs
    homing first, and moves interrupted by `stop()`.
    """


class PreviewError(DeviceError):
    """A camera call doesn't fit the camera's preview state.

    Raised for `preview_frame()` when the camera isn't previewing, and for
    captures while it is. Stop the preview, capture, and start it again.
    """


class PrintError(DeviceError):
    """A printer reported an error, or had no media to print on.

    ``printed`` is how many of the batch's images the printer confirmed before
    the error. At least that many came out; a printer that confirms a batch
    only as a whole may have printed more.
    """

    def __init__(self, message: str, printed: int = 0):
        super().__init__(message)
        self.printed = printed

    def __reduce__(self) -> tuple[type, tuple[str, int]]:
        return type(self), (str(self), self.printed)


class FocusLimitReached(DeviceError):
    """A focus drive hit its near or far limit before finishing a move."""

    def __init__(self, limit: Literal["near", "far"], message: str | None = None):
        self.limit = limit
        super().__init__(message or f"focus drive reached its {limit} limit")


def import_optional(
    name: str, *, extra: str | None = None, hint: str | None = None
) -> ModuleType:
    """Import a vendor SDK, or explain how to install it.

    Backends call this at the point of use so importing a subpackage never
    needs the SDK.

    Args:
        name: Module to import, e.g. ``"serial"``.
        extra: The ``educelab-devices`` extra that provides it.
        hint: Install instructions for SDKs that no extra provides (PySpin).

    Raises:
        ImportError: The module could not be imported. The original error is
            chained, since some SDKs fail at import for reasons other than
            being absent.
    """
    if extra is None and hint is None:
        raise ValueError("import_optional() needs an extra or a hint")
    try:
        return importlib.import_module(name)
    except ImportError as exc:
        remedy = hint or f"Install it with: pip install 'educelab-devices[{extra}]'"
        raise ImportError(f"Could not import {name!r}. {remedy}", name=name) from exc
