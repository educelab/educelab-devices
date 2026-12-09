"""The printer role, its media and image kinds."""

from abc import abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

import numpy as np

from educelab.devices.device import Device, synchronized
from educelab.devices.errors import PrintError

__all__ = ["CutMode", "ImageKind", "Media", "Printer", "PrinterCapabilities"]


class CutMode(StrEnum):
    """Where a printer cuts the media during a batch."""

    EACH = "each"
    """After every image."""
    END = "end"
    """Once, after the batch's last image."""
    MARKS = "marks"
    """Once, after the batch's last image, with a cut mark printed between images."""


class ImageKind(StrEnum):
    """How an image's pixels say what to print. Each kind has one array layout.

    Rows run across the media and columns along it (ADR 0010).
    """

    BILEVEL = "bilevel"
    """2-D ``bool``; ``True`` is ink."""
    GRAYSCALE = "grayscale"
    """2-D ``uint8``; 0 is black and 255 is no ink."""
    COLOR = "color"
    """``uint8`` of shape (rows, columns, 3), in RGB order."""

    @classmethod
    def of(cls, image: object) -> "ImageKind | None":
        """The kind whose layout ``image`` has, or ``None`` if it has none."""
        if not isinstance(image, np.ndarray):
            return None
        if image.dtype == np.bool_ and image.ndim == 2:
            return cls.BILEVEL
        if image.dtype == np.uint8:
            if image.ndim == 2:
                return cls.GRAYSCALE
            if image.ndim == 3 and image.shape[2] == 3:
                return cls.COLOR
        return None


@dataclass(frozen=True)
class Media:
    """The media loaded in a printer.

    Attributes:
        kind: The media as the printer names it, e.g. ``"laminated tape"``.
        width_mm: Width of the media in millimetres.
        printable_height: Dots across the media an image may use: the most
            rows an image can have.
        length_mm: Length of each piece for pre-cut media, or ``None`` for
            continuous media, whose length each image sets.
    """

    kind: str
    width_mm: float
    printable_height: int
    length_mm: float | None = None


@dataclass(frozen=True)
class PrinterCapabilities:
    """What a printer model can do, independent of the loaded media.

    Attributes:
        resolution_dpi: Dots per inch across and along the media.
        cut_modes: The cut modes `Printer.print()` accepts.
        image_kinds: The image kinds `Printer.print()` accepts.
    """

    resolution_dpi: tuple[float, float]
    cut_modes: frozenset[CutMode]
    image_kinds: frozenset[ImageKind]


class Printer(Device):
    """A device that prints images onto the loaded media.

    Images are numpy arrays of an `ImageKind` the printer lists in its
    `capabilities`. Rows run across the media, with row 0 at the top of the
    printable area when the print reads left to right, and column 0 prints
    first. The printer never lays out or converts images (ADR 0010).

    Drivers declare `capabilities` and implement `_media()` and `_print()`.
    The base validates every batch before the driver sees it.
    """

    @property
    @abstractmethod
    def capabilities(self) -> PrinterCapabilities:
        """What this printer model can do."""

    @synchronized
    def media(self) -> Media | None:
        """The loaded media, read from the printer, or ``None`` if none is loaded."""
        return self._media()

    @synchronized
    def print(
        self, images: Sequence[np.ndarray], cut: CutMode | str = CutMode.EACH
    ) -> None:
        """Print ``images`` in order as one batch, and return once it's done.

        Everything is checked before anything is sent to the printer.

        Args:
            images: Images of one `ImageKind` the printer lists, none taller
                than the media's `Media.printable_height`. Shorter images
                sit at the top of the printable area.
            cut: Cut after each image, or only after the last, with or
                without cut marks between images.

        Raises:
            TypeError: ``images`` is a single array rather than a sequence of
                them, or an image has no kind or one the printer doesn't list.
            ValueError: The batch or an image is empty, the images are of
                different kinds, an image is taller than the media's printable
                height, or the printer doesn't list ``cut``.
            PrintError: No media is loaded, or the printer reported an error.
                Its ``printed`` counts the images confirmed before the error.
            DeviceTimeout: The printer didn't report the batch done in time.
        """
        batch, kind = self._check_images(images)
        cut = self._check_cut(cut)
        media = self._media()
        if media is None:
            raise PrintError(f"{self!r} has no media loaded")
        for i, image in enumerate(batch):
            if image.shape[0] > media.printable_height:
                raise ValueError(
                    f"image {i} has {image.shape[0]} rows; the loaded {media.kind} "
                    f"takes at most {media.printable_height}"
                )
        self._print(batch, kind, cut, media)

    def _check_images(
        self, images: Sequence[np.ndarray]
    ) -> tuple[tuple[np.ndarray, ...], ImageKind]:
        if isinstance(images, np.ndarray):
            raise TypeError("print() takes a sequence of images; pass [image]")
        batch = tuple(images)
        if not batch:
            raise ValueError("print() needs at least one image")
        listed = self.capabilities.image_kinds
        kinds = []
        for i, image in enumerate(batch):
            kind = ImageKind.of(image)
            if kind is None:
                raise TypeError(f"image {i} {_describe(image)} matches no ImageKind")
            if kind not in listed:
                raise TypeError(
                    f"{self!r} doesn't print {kind} images; it takes "
                    f"{', '.join(sorted(listed))}"
                )
            if image.shape[0] == 0 or image.shape[1] == 0:
                raise ValueError(f"image {i} is empty: shape {image.shape}")
            kinds.append(kind)
        if len(set(kinds)) > 1:
            raise ValueError(f"a batch takes one image kind, not {sorted(set(kinds))}")
        return batch, kinds[0]

    def _check_cut(self, cut: CutMode | str) -> CutMode:
        mode = CutMode(cut)
        if mode not in self.capabilities.cut_modes:
            raise ValueError(f"{self!r} can't cut {mode}")
        return mode

    @abstractmethod
    def _media(self) -> Media | None:
        """Read the loaded media from the printer."""

    @abstractmethod
    def _print(
        self,
        images: tuple[np.ndarray, ...],
        kind: ImageKind,
        cut: CutMode,
        media: Media,
    ) -> None:
        """Print a validated batch and wait until the printer reports it done."""


def _describe(image: object) -> str:
    if isinstance(image, np.ndarray):
        return f"(dtype {image.dtype}, shape {image.shape})"
    return f"({type(image).__name__})"
