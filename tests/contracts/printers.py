import numpy as np
import pytest

from contracts.device import DeviceContract
from educelab.devices.errors import NotConnected, PrintError
from educelab.devices.printers import (
    CutMode,
    ImageKind,
    Media,
    PrinterCapabilities,
)

# Short images keep hardware runs cheap: a few millimetres of print per image.
COLUMNS = 24


def make_image(kind: ImageKind, rows: int, columns: int = COLUMNS) -> np.ndarray:
    """A striped test image of ``kind``."""
    ink = np.zeros((rows, columns), dtype=bool)
    ink[:, ::4] = True
    ink[::4, :] = True
    if kind is ImageKind.BILEVEL:
        return ink
    gray = np.where(ink, 0, 255).astype(np.uint8)
    if kind is ImageKind.GRAYSCALE:
        return gray
    return np.stack([gray] * 3, axis=-1)


class PrinterContract(DeviceContract):
    """Rules every `Printer` follows.

    Subclasses for a device with media loaded. Override `batches_sent` when the
    test can see what reached the printer, and `make_device_without_media`
    when it can unload the media.
    """

    def batches_sent(self, device) -> int | None:
        """How many batches reached the printer, or ``None`` if unobservable."""
        return None

    @pytest.fixture
    def make_device_without_media(self):
        pytest.skip("this test can't unload the printer's media")

    def _rows(self, device) -> int:
        media = device.media()
        assert media is not None, "the contract needs media loaded"
        return min(media.printable_height, 32)

    def _cut(self, device) -> CutMode:
        return min(device.capabilities.cut_modes)

    def _assert_nothing_sent(self, device, before):
        if before is not None:
            assert self.batches_sent(device) == before

    def test_capabilities(self, device):
        caps = device.capabilities
        assert isinstance(caps, PrinterCapabilities)
        across, along = caps.resolution_dpi
        assert across > 0 and along > 0
        assert caps.cut_modes and caps.cut_modes <= set(CutMode)
        assert caps.image_kinds and caps.image_kinds <= set(ImageKind)

    def test_media_is_reported(self, device):
        media = device.media()
        assert isinstance(media, Media)
        assert media.kind
        assert media.width_mm > 0
        assert media.printable_height > 0

    def test_prints_each_listed_kind(self, device):
        rows = self._rows(device)
        for kind in sorted(device.capabilities.image_kinds):
            before = self.batches_sent(device)
            device.print([make_image(kind, rows)], cut=self._cut(device))
            if before is not None:
                assert self.batches_sent(device) == before + 1

    @pytest.mark.parametrize("cut", list(CutMode))
    def test_prints_a_batch_with_each_listed_cut_mode(self, device, cut):
        if cut not in device.capabilities.cut_modes:
            pytest.skip(f"{cut} is not listed")
        kind = min(device.capabilities.image_kinds)
        rows = self._rows(device)
        device.print([make_image(kind, rows), make_image(kind, rows)], cut=cut)

    def test_full_height_image_prints(self, device):
        kind = min(device.capabilities.image_kinds)
        height = device.media().printable_height
        device.print([make_image(kind, height)], cut=self._cut(device))

    def test_bare_array_raises_type_error(self, device):
        kind = min(device.capabilities.image_kinds)
        before = self.batches_sent(device)
        with pytest.raises(TypeError):
            device.print(make_image(kind, self._rows(device)))
        self._assert_nothing_sent(device, before)

    @pytest.mark.parametrize(
        "image",
        [
            np.ones((8, 8), dtype=np.float64),
            np.ones((8, 8), dtype=np.uint16),
            np.ones(8, dtype=bool),
            np.ones((8, 8, 3), dtype=bool),
            np.ones((8, 8, 4), dtype=np.uint8),
            [[True, False], [False, True]],
        ],
        ids=["float", "uint16", "1-d", "bool-3d", "rgba", "list"],
    )
    def test_image_of_no_kind_raises_type_error(self, device, image):
        before = self.batches_sent(device)
        with pytest.raises(TypeError):
            device.print([image])
        self._assert_nothing_sent(device, before)

    def test_unlisted_kind_raises_type_error(self, device):
        unlisted = set(ImageKind) - device.capabilities.image_kinds
        if not unlisted:
            pytest.skip("every image kind is listed")
        before = self.batches_sent(device)
        for kind in unlisted:
            with pytest.raises(TypeError):
                device.print([make_image(kind, self._rows(device))])
        self._assert_nothing_sent(device, before)

    def test_mixed_kinds_raise_value_error(self, device):
        kinds = sorted(device.capabilities.image_kinds)
        if len(kinds) < 2:
            pytest.skip("only one image kind is listed")
        rows = self._rows(device)
        before = self.batches_sent(device)
        with pytest.raises(ValueError):
            device.print([make_image(kinds[0], rows), make_image(kinds[1], rows)])
        self._assert_nothing_sent(device, before)

    def test_empty_batch_raises_value_error(self, device):
        before = self.batches_sent(device)
        with pytest.raises(ValueError):
            device.print([])
        self._assert_nothing_sent(device, before)

    @pytest.mark.parametrize("shape", [(0, COLUMNS), (8, 0)])
    def test_empty_image_raises_value_error(self, device, shape):
        kind = min(device.capabilities.image_kinds)
        image = make_image(kind, 8)[: shape[0], : shape[1]]
        before = self.batches_sent(device)
        with pytest.raises(ValueError):
            device.print([image])
        self._assert_nothing_sent(device, before)

    def test_image_taller_than_media_raises_value_error(self, device):
        kind = min(device.capabilities.image_kinds)
        height = device.media().printable_height
        before = self.batches_sent(device)
        with pytest.raises(ValueError):
            device.print([make_image(kind, height + 1)])
        self._assert_nothing_sent(device, before)

    def test_unlisted_cut_mode_raises_value_error(self, device):
        unlisted = set(CutMode) - device.capabilities.cut_modes
        kind = min(device.capabilities.image_kinds)
        before = self.batches_sent(device)
        for cut in [*unlisted, "sideways"]:
            with pytest.raises(ValueError):
                device.print([make_image(kind, self._rows(device))], cut=cut)
        self._assert_nothing_sent(device, before)

    def test_no_media_reports_none_and_print_raises(self, make_device_without_media):
        with make_device_without_media() as device:
            assert device.media() is None
            kind = min(device.capabilities.image_kinds)
            before = self.batches_sent(device)
            with pytest.raises(PrintError) as raised:
                device.print([make_image(kind, 8)], cut=self._cut(device))
            assert raised.value.printed == 0
            self._assert_nothing_sent(device, before)

    def test_closed_printer_raises_not_connected(self, make_device):
        printer = make_device()
        with pytest.raises(NotConnected):
            printer.media()
        with pytest.raises(NotConnected):
            printer.print([make_image(ImageKind.BILEVEL, 8)])
