import numpy as np
import pytest

from contracts import PrinterContract
from contracts.printers import make_image
from educelab.devices.errors import PrintError
from educelab.devices.printers import (
    CutMode,
    ImageKind,
    Media,
    PrinterCapabilities,
    SimulatedPrinter,
)

EVERY_KIND = PrinterCapabilities(
    resolution_dpi=(300.0, 300.0),
    cut_modes=frozenset({CutMode.END}),
    image_kinds=frozenset(ImageKind),
)


class TestSimulatedPrinter(PrinterContract):
    def batches_sent(self, device):
        return len(device.printed)

    @pytest.fixture
    def make_device(self):
        return SimulatedPrinter

    @pytest.fixture
    def make_device_without_media(self):
        return lambda: SimulatedPrinter(media=None)


class TestSimulatedColorPrinter(TestSimulatedPrinter):
    @pytest.fixture
    def make_device(self):
        return lambda: SimulatedPrinter(capabilities=EVERY_KIND)

    @pytest.fixture
    def make_device_without_media(self):
        return lambda: SimulatedPrinter(media=None, capabilities=EVERY_KIND)


def test_keeps_each_batch_with_its_cut_mode():
    first = make_image(ImageKind.BILEVEL, 8)
    second = make_image(ImageKind.BILEVEL, 12)
    with SimulatedPrinter() as printer:
        printer.print([first, second], cut=CutMode.END)
        printer.print([first])
    assert [batch.cut for batch in printer.printed] == [CutMode.END, CutMode.EACH]
    assert [len(batch.images) for batch in printer.printed] == [2, 1]
    assert np.array_equal(printer.printed[0].images[1], second)


def test_keeps_copies_of_the_images():
    image = make_image(ImageKind.BILEVEL, 8)
    with SimulatedPrinter() as printer:
        printer.print([image])
    image[:] = False
    assert printer.printed[0].images[0].any()


def test_cut_mode_can_be_given_as_a_string():
    with SimulatedPrinter() as printer:
        printer.print([make_image(ImageKind.BILEVEL, 8)], cut="end")
    assert printer.printed[0].cut is CutMode.END


def test_load_changes_the_media():
    narrow = Media(kind="tape", width_mm=6.0, printable_height=16)
    with SimulatedPrinter() as printer:
        printer.load(narrow)
        assert printer.media() == narrow
        with pytest.raises(ValueError):
            printer.print([make_image(ImageKind.BILEVEL, 17)])
        printer.load(None)
        with pytest.raises(PrintError):
            printer.print([make_image(ImageKind.BILEVEL, 8)])
