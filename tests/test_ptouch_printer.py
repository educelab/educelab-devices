import threading

import numpy as np
import pytest

from contracts import PrinterContract
from educelab.devices.errors import DeviceTimeout, PrintError
from educelab.devices.printers import CutMode, ImageKind, Media, ptouch
from educelab.devices.printers.ptouch import TAPE_GEOMETRY, PTouchPrinter
from fakes.ptouch import FakePTouch, FakeUsb

TWELVE_MM = TAPE_GEOMETRY[12]


def make(printer: FakePTouch | None = None) -> tuple[PTouchPrinter, FakePTouch]:
    fake = printer or FakePTouch()
    return PTouchPrinter(usb=FakeUsb(fake)), fake


def ink(rows: int = 40, columns: int = 60, seed: int = 0) -> np.ndarray:
    return np.random.default_rng(seed).random((rows, columns)) < 0.4


class TestPTouchPrinter(PrinterContract):
    @pytest.fixture(autouse=True)
    def fake_usb(self, monkeypatch):
        monkeypatch.setattr(ptouch, "load_usb", lambda: FakeUsb(FakePTouch()))

    def batches_sent(self, device):
        return len(device._usb.printers[0].jobs)

    @pytest.fixture
    def make_device(self):
        return lambda: make()[0]

    @pytest.fixture
    def make_device_without_media(self):
        return lambda: make(FakePTouch(tape_mm=None))[0]


def test_media_reports_the_loaded_tape():
    printer, _ = make()
    with printer:
        assert printer.media() == Media("laminated tape", 12.0, TWELVE_MM.dots)


def test_media_follows_a_swapped_cassette():
    printer, fake = make()
    with printer:
        fake.tape_mm = None
        assert printer.media() is None
        fake.tape_mm = 18
        assert printer.media().printable_height == TAPE_GEOMETRY[18].dots


def test_each_image_prints_as_its_own_job_on_the_tape():
    printer, fake = make()
    images = [ink(seed=1), ink(80, 30, seed=2)]
    with printer:
        printer.print(images, cut=CutMode.EACH)
    assert [len(job.pages) for job in fake.jobs] == [1, 1]
    for image, job in zip(images, fake.jobs, strict=True):
        dots = job.pages[0].dots()
        first = TWELVE_MM.first_dot
        assert np.array_equal(dots[first : first + image.shape[0]], image)


def test_end_cut_prints_one_job():
    printer, fake = make()
    with printer:
        printer.print([ink(seed=1), ink(seed=2), ink(seed=3)], cut="end")
    assert [len(job.pages) for job in fake.jobs] == [3]
    assert not fake.jobs[0].chained


def test_marks_cut_prints_one_job_with_cut_marks():
    printer, fake = make()
    with printer:
        printer.print([ink(seed=1), ink(seed=2)], cut="marks")
    [job] = fake.jobs
    assert [page.mode for page in job.pages] == [0x42, 0x42]
    assert not job.chained


def test_a_status_request_precedes_each_job():
    printer, fake = make()
    with printer:
        before = fake.status_requests
        printer.print([ink(), ink()], cut=CutMode.EACH)
    # One for the base's media check, then one before each job.
    assert fake.status_requests - before == 3


def test_large_job_prints_because_status_is_read():
    printer, fake = make()
    big = ink(80, 900, seed=4)
    with printer:
        printer.print([big, big], cut=CutMode.END)
    assert fake.refused_jobs == 0
    assert fake.jobs[0].size > 4096
    assert len(fake.jobs[0].pages) == 2


def test_queued_messages_are_not_taken_for_a_status_reply():
    printer, fake = make()
    with printer:
        printer.print([ink()])
        fake.queue_raw(fake.status(kind=0x02, err1=0x04))  # a stale error
        printer.print([ink()])
    assert len(fake.jobs) == 2


def test_empty_packets_are_ignored():
    printer, fake = make()
    with printer:
        fake.queue_raw(b"")
        assert printer.media() is not None


def test_latched_communication_error_is_read_and_cleared():
    printer, fake = make()
    with printer:
        fake.latched_error2 = 0x04
        printer.print([ink()])
    assert len(fake.jobs) == 1


def test_printer_error_before_a_job_raises_print_error():
    printer, fake = make()
    with printer:
        fake.error2 = 0x10  # cover open
        with pytest.raises(PrintError, match="cover open") as raised:
            printer.print([ink()])
    assert raised.value.printed == 0
    assert fake.jobs == []


def test_error_partway_reports_what_printed():
    printer, fake = make()
    fake.fail_after_pages = 1
    with printer, pytest.raises(PrintError, match="cutter jam") as raised:
        printer.print([ink(), ink(), ink()], cut=CutMode.END)
    assert raised.value.printed == 1


def test_error_in_a_later_job_counts_earlier_jobs():
    printer, fake = make()
    with printer:
        printer.print([ink()])
        original = fake._print
        calls = []

        def fail_second(job):
            calls.append(job)
            if len(calls) == 2:
                fake.fail_after_pages = 0
            original(job)

        fake._print = fail_second
        with pytest.raises(PrintError) as raised:
            printer.print([ink(), ink(), ink()], cut=CutMode.EACH)
    assert raised.value.printed == 1


def test_error_found_before_a_later_job_counts_earlier_jobs():
    printer, fake = make()
    with printer:
        original = fake._print

        def open_cover_after(job):
            original(job)
            fake.error2 = 0x10

        fake._print = open_cover_after
        with pytest.raises(PrintError, match="cover open") as raised:
            printer.print([ink(), ink()], cut=CutMode.EACH)
    assert raised.value.printed == 1
    assert len(fake.jobs) == 1


def test_status_recovers_from_a_half_received_job(monkeypatch):
    monkeypatch.setattr(ptouch, "STATUS_TIMEOUT", 0.2)
    printer, fake = make()
    with printer:
        fake.write(0x02, b"\x1biM\x02M\x02G\x50\x00\x00")  # cut off mid-line
        assert printer.media() is not None


def test_tape_swapped_before_a_job_raises():
    printer, fake = make()
    with printer:
        media = printer.media()
        fake.tape_mm = 18
        with pytest.raises(PrintError, match="18 mm"):
            printer._print((ink(),), ImageKind.BILEVEL, CutMode.EACH, media)


def test_no_completion_raises_device_timeout(monkeypatch):
    printer, fake = make()
    monkeypatch.setattr("educelab.devices.printers.ptouch.JOB_TIMEOUT", 0.1)
    monkeypatch.setattr("educelab.devices.printers.ptouch.PRINT_SPEED", 1e9)
    with printer:
        fake._print = lambda job: None  # the printer goes quiet
        with pytest.raises(DeviceTimeout):
            printer.print([ink()])


def test_status_reader_thread_stops_after_each_job():
    printer, _ = make()
    with printer:
        printer.print([ink()])
        printer.print([ink()], cut=CutMode.END)
    names = [thread.name for thread in threading.enumerate()]
    assert not any(name.startswith("ptouch") for name in names)


def test_print_across_head_puts_row_0_on_head_dot_0():
    printer, fake = make()
    image = ink(rows=ptouch.HEAD_DOTS, columns=30)
    with printer:
        printer.print_across_head(image)
    [job] = fake.jobs
    assert np.array_equal(job.pages[0].dots(), image)


@pytest.mark.parametrize(
    ("image", "error"),
    [
        (np.ones((80, 10), dtype=bool), ValueError),  # not the head's height
        (np.ones((ptouch.HEAD_DOTS, 0), dtype=bool), ValueError),
        (np.ones((ptouch.HEAD_DOTS, 10), dtype=np.uint8), TypeError),
    ],
)
def test_print_across_head_refuses_other_images(image, error):
    printer, fake = make()
    with printer, pytest.raises(error):
        printer.print_across_head(image)
    assert fake.jobs == []


def test_print_across_head_needs_tape():
    printer, fake = make(FakePTouch(tape_mm=None))
    with printer, pytest.raises(PrintError):
        printer.print_across_head(np.ones((ptouch.HEAD_DOTS, 10), dtype=bool))
    assert fake.jobs == []
