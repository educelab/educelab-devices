"""A printer with no hardware behind it."""

import logging
from dataclasses import dataclass

import numpy as np

from educelab.devices.device import DeviceInfo
from educelab.devices.printers.base import (
    CutMode,
    ImageKind,
    Media,
    Printer,
    PrinterCapabilities,
)

__all__ = ["PrintedBatch", "SimulatedPrinter"]

logger = logging.getLogger(__name__)

TAPE = Media(kind="tape", width_mm=12.0, printable_height=64)
BILEVEL_PRINTER = PrinterCapabilities(
    resolution_dpi=(180.0, 180.0),
    cut_modes=frozenset(CutMode),
    image_kinds=frozenset({ImageKind.BILEVEL}),
)


@dataclass(frozen=True)
class PrintedBatch:
    """One batch a `SimulatedPrinter` printed: copies of its images, and the cut."""

    images: tuple[np.ndarray, ...]
    cut: CutMode


class SimulatedPrinter(Printer):
    """A printer that keeps each batch it prints in `printed`.

    Args:
        media: The loaded media, or ``None`` for none, which makes `print()`
            raise `PrintError`. Change it later with `load()`.
        capabilities: What the printer accepts. The default takes bilevel
            images at 180 dpi and every cut mode.
    """

    def __init__(
        self,
        media: Media | None = TAPE,
        capabilities: PrinterCapabilities = BILEVEL_PRINTER,
    ) -> None:
        super().__init__()
        self._loaded = media
        self._capabilities = capabilities
        self.printed: list[PrintedBatch] = []

    @property
    def info(self) -> DeviceInfo:
        return DeviceInfo(backend="simulated", model="SimulatedPrinter")

    @property
    def capabilities(self) -> PrinterCapabilities:
        return self._capabilities

    def load(self, media: Media | None) -> None:
        """Change the loaded media, as swapping a cassette would."""
        with self._lock:
            self._loaded = media

    def _open(self) -> None:
        pass

    def _close(self) -> None:
        pass

    def _media(self) -> Media | None:
        return self._loaded

    def _print(
        self,
        images: tuple[np.ndarray, ...],
        kind: ImageKind,
        cut: CutMode,
        media: Media,
    ) -> None:
        logger.debug("printing %d %s images, cut %s", len(images), kind, cut)
        self.printed.append(PrintedBatch(tuple(np.copy(i) for i in images), cut))
