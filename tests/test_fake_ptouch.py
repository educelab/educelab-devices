"""The fake PT-1950/1960 behaves as the lab's unit did.

See docs/hardware/pt-1950/index.md.
"""

import pytest

from fakes.ptouch import (
    COMPLETED,
    ERROR,
    PHASE_CHANGE,
    REPLY,
    FakePTouch,
    FakeUsb,
    FakeUSBTimeoutError,
)

STATUS_REQUEST = b"\x1b@\x1biS"
INK = bytes([0xFF] * 14)


def label(lines: int, end: bytes = b"\x1a", advanced: int = 0x08) -> bytes:
    """A label of solid lines, each sent as an uncompressible literal run."""
    head = b"\x1biM\x02\x1biK" + bytes([advanced]) + b"M\x02"
    line = b"G" + (15).to_bytes(2, "little") + bytes([13]) + INK
    return head + line * lines + end


def read_all(printer: FakePTouch) -> list[bytes]:
    """Every queued message, skipping the empty packets an idle printer sends."""
    messages = []
    empty = 0
    while empty < 10:
        packet = bytes(printer.read(0x81, 32, timeout=10))
        if packet:
            messages.append(packet)
            empty = 0
        else:
            empty += 1
    return messages


def test_an_idle_printer_answers_reads_with_empty_packets():
    printer = FakePTouch()
    assert [bytes(printer.read(0x81, 32, timeout=1000)) for _ in range(3)] == [b""] * 3


def test_the_status_reply_follows_empty_packets():
    printer = FakePTouch()
    printer.write(0x02, STATUS_REQUEST)
    packets = [bytes(printer.read(0x81, 32, timeout=10)) for _ in range(5)]
    assert packets[:4] == [b""] * 4
    assert packets[4][:2] == b"\x80\x20"


def test_a_printer_that_times_out_idle_reads():
    printer = FakePTouch()
    printer.empty_when_idle = False
    with pytest.raises(FakeUSBTimeoutError):
        printer.read(0x81, 32, timeout=10)


def kinds(messages: list[bytes]) -> list[tuple[int, int]]:
    return [(m[18], m[19]) for m in messages]


def test_status_reply_reports_the_tape():
    printer = FakePTouch(tape_mm=12)
    printer.write(0x02, STATUS_REQUEST)
    [reply] = read_all(printer)
    assert len(reply) == 32
    assert reply[:6] == b"\x80\x20B050"
    assert (reply[10], reply[11], reply[18]) == (12, 0x01, REPLY)


def test_no_cassette_replies_with_an_error():
    printer = FakePTouch(tape_mm=None)
    printer.write(0x02, STATUS_REQUEST)
    [reply] = read_all(printer)
    assert (reply[8], reply[10], reply[11], reply[18]) == (0x01, 0, 0, ERROR)


def test_each_label_sends_phase_completed_phase():
    printer = FakePTouch()
    printer.write(0x02, label(4, end=b"\x0c") + label(4))
    per_label = [(PHASE_CHANGE, 1), (COMPLETED, 1), (PHASE_CHANGE, 0)]
    assert kinds(read_all(printer)) == per_label * 2
    [job] = printer.jobs
    assert len(job.pages) == 2
    assert job.pages[0].lines == [INK] * 4


def test_status_request_after_a_job_reads_its_last_message_first():
    printer = FakePTouch()
    printer.write(0x02, label(4))
    for _ in range(2):
        printer.read(0x81, 32)
    printer.write(0x02, STATUS_REQUEST)
    assert kinds(read_all(printer)) == [(PHASE_CHANGE, 0), (REPLY, 0)]


def test_large_job_prints_only_after_a_status_read():
    printer = FakePTouch()
    job = label(300)
    assert len(job) > 4096
    printer.write(0x02, job)
    assert printer.jobs == []
    read_all(printer)
    assert len(printer.jobs) == 1


def test_large_job_is_refused_by_a_write_before_any_read():
    printer = FakePTouch()
    printer.write(0x02, label(300))
    printer.write(0x02, STATUS_REQUEST)
    assert printer.jobs == []
    assert printer.refused_jobs == 1
    [reply] = read_all(printer)
    assert reply[9] == 0x04
    printer.write(0x02, STATUS_REQUEST)
    [reply] = read_all(printer)
    assert reply[9] == 0x00


def test_small_job_prints_without_a_read():
    printer = FakePTouch()
    printer.write(0x02, label(40))
    assert len(printer.jobs) == 1


def test_cut_every_n_labels_raises_an_interface_error():
    printer = FakePTouch()
    printer.write(0x02, b"\x1biM\x02\x1biA\x01" + label(4))
    [message] = read_all(printer)
    assert (message[18], message[9]) == (ERROR, 0x04)
    assert printer.jobs == []
    printer.write(0x02, STATUS_REQUEST)
    assert kinds(read_all(printer)) == [(REPLY, 0)]


def test_chained_job_is_recorded_as_chained():
    printer = FakePTouch()
    printer.write(0x02, label(4, advanced=0x00))
    assert printer.jobs[0].chained


def test_failure_after_a_page_sends_an_error():
    printer = FakePTouch()
    printer.fail_after_pages = 1
    printer.write(0x02, label(4, end=b"\x0c") + label(4))
    messages = read_all(printer)
    assert kinds(messages)[-1] == (ERROR, 1)
    assert messages[-1][8] == 0x04
    assert len(printer.jobs[0].pages) == 1


def test_find_matches_vendor_and_product():
    first, second = FakePTouch("A"), FakePTouch("B")
    usb = FakeUsb(first, second)
    found = usb.core.find(find_all=True, idVendor=0x04F9, idProduct=0x2019)
    assert [p.serial_number for p in found] == ["A", "B"]
    assert usb.core.find(idVendor=0x04F9, idProduct=0x0001) is None


@pytest.mark.parametrize("endpoint", [0x01, 0x82])
def test_wrong_endpoint_is_a_test_bug(endpoint):
    printer = FakePTouch()
    with pytest.raises(AssertionError):
        if endpoint & 0x80:
            printer.read(endpoint, 32)
        else:
            printer.write(endpoint, b"")
