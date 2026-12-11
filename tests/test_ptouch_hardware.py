"""PT-1950/1960 tests against a real printer: ``pytest -m hardware tests/test_ptouch_hardware.py``.

Uses the one printer attached, or ``PTOUCH_SERIAL_NUMBER`` to pick one. Load
tape first; a run prints seven strips, about 30 cm of tape. The no-media test is
skipped, since it would need the cassette taken out mid-run.
"""

import os

import numpy as np
import pytest

from contracts import PrinterContract
from educelab.devices.errors import DeviceNotFound
from educelab.devices.printers import CutMode
from educelab.devices.printers.ptouch import DPI, PTouchPrinter

pytestmark = pytest.mark.hardware


def make() -> PTouchPrinter:
    return PTouchPrinter(os.environ.get("PTOUCH_SERIAL_NUMBER"))


@pytest.fixture(scope="module", autouse=True)
def attached():
    try:
        with make() as printer:
            media = printer.media()
    except (DeviceNotFound, ImportError) as exc:
        pytest.skip(f"no PT-1950/1960: {exc}")
    if media is None:
        pytest.skip("load a tape cassette first")
    print(f"\n{media}")


class TestPTouchHardware(PrinterContract):
    @pytest.fixture
    def make_device(self):
        return make


def test_two_label_batch_over_4_kb_prints_both(attached):
    # pt-1950-protocol.md, Sending a job: jobs over about 4 KB print only when
    # status is read while they're sent. Random dots barely compress.
    with make() as printer:
        rows = printer.media().printable_height
        columns = round(25 / 25.4 * DPI)
        rng = np.random.default_rng(0)
        labels = [rng.random((rows, columns)) < 0.5 for _ in range(2)]
        printer.print(labels, cut=CutMode.END)
