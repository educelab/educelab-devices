import pickle

import numpy as np
import pytest

from educelab.devices import DeviceInfo
from educelab.devices.errors import DeviceError, PrintError
from educelab.devices.printers import (
    CutMode,
    ImageKind,
    Media,
    Printer,
    PrinterCapabilities,
)

TAPE = Media(kind="tape", width_mm=12.0, printable_height=10)


class StubPrinter(Printer):
    def __init__(self, cut_modes=frozenset(CutMode)) -> None:
        super().__init__()
        self.calls: list[tuple] = []
        self.media_reads = 0
        self._caps = PrinterCapabilities(
            resolution_dpi=(180.0, 180.0),
            cut_modes=cut_modes,
            image_kinds=frozenset({ImageKind.BILEVEL, ImageKind.GRAYSCALE}),
        )

    @property
    def info(self) -> DeviceInfo:
        return DeviceInfo(backend="test", model="StubPrinter")

    @property
    def capabilities(self) -> PrinterCapabilities:
        return self._caps

    def _open(self) -> None:
        pass

    def _close(self) -> None:
        pass

    def _media(self) -> Media | None:
        self.media_reads += 1
        return TAPE

    def _print(self, images, kind, cut, media) -> None:
        self.calls.append((images, kind, cut, media))


@pytest.fixture
def printer():
    with StubPrinter() as device:
        yield device


@pytest.mark.parametrize(
    ("image", "kind"),
    [
        (np.zeros((4, 5), dtype=bool), ImageKind.BILEVEL),
        (np.zeros((4, 5), dtype=np.uint8), ImageKind.GRAYSCALE),
        (np.zeros((4, 5, 3), dtype=np.uint8), ImageKind.COLOR),
        (np.zeros((4, 5, 4), dtype=np.uint8), None),
        (np.zeros((4, 5), dtype=np.int8), None),
        (np.zeros(5, dtype=bool), None),
        ([[True]], None),
    ],
)
def test_image_kind_of(image, kind):
    assert ImageKind.of(image) is kind


def test_driver_gets_the_batch_kind_cut_and_media(printer):
    images = [np.ones((3, 4), dtype=np.uint8), np.zeros((10, 2), dtype=np.uint8)]
    printer.print(images, cut="end")
    [(batch, kind, cut, media)] = printer.calls
    assert batch == tuple(images)
    assert kind is ImageKind.GRAYSCALE
    assert cut is CutMode.END
    assert media is TAPE


def test_print_accepts_any_sequence(printer):
    printer.print(tuple(np.ones((2, 2), dtype=bool) for _ in range(3)))
    assert len(printer.calls[0][0]) == 3


def test_type_errors_come_before_reading_media(printer):
    with pytest.raises(TypeError):
        printer.print([np.zeros((2, 2), dtype=np.float32)])
    assert printer.media_reads == 0
    assert printer.calls == []


def test_unlisted_cut_mode_names_the_mode():
    with StubPrinter(cut_modes=frozenset({CutMode.END})) as printer:
        with pytest.raises(ValueError, match="each"):
            printer.print([np.ones((2, 2), dtype=bool)])
        assert printer.calls == []


def test_too_tall_image_names_the_limit(printer):
    with pytest.raises(ValueError, match="at most 10"):
        printer.print([np.ones((2, 2), dtype=bool), np.ones((11, 2), dtype=bool)])
    assert printer.calls == []


def test_print_error_is_a_device_error_that_keeps_its_count():
    error = PrintError("tape ran out", printed=3)
    assert isinstance(error, DeviceError)
    copy = pickle.loads(pickle.dumps(error))
    assert (str(copy), copy.printed) == ("tape ran out", 3)
    assert PrintError("no media").printed == 0
