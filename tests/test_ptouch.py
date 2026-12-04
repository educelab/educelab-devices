import numpy as np
import pytest

from educelab.devices.printers import CutMode
from educelab.devices.printers.ptouch import (
    HEAD_DOTS,
    TAPE_GEOMETRY,
    encode_jobs,
    packbits,
    raster_lines,
)
from fakes.ptouch import FakePTouch, unpackbits

RNG = np.random.default_rng(1950)


@pytest.mark.parametrize(
    "data",
    [
        bytes(14),
        bytes([0xFF] * 14),
        bytes(range(14)),
        bytes([1, 1, 2, 3, 3, 3, 4]),
        bytes([7] * 300),
        bytes(RNG.integers(0, 256, 200, dtype=np.uint8)),
        bytes(RNG.integers(0, 2, 200, dtype=np.uint8)),
    ],
)
def test_packbits_round_trips(data):
    assert unpackbits(packbits(data)) == data


def test_packbits_matches_brothers_example():
    # Brother's raster reference (PT-E550W/P750W/P710BT), "Select compression mode".
    data = bytes(20) + bytes([0x22, 0x22, 0x23, 0xBA, 0xBF, 0xA2, 0x22, 0x2B])
    assert packbits(data) == bytes(
        [0xED, 0x00, 0xFF, 0x22, 0x05, 0x23, 0xBA, 0xBF, 0xA2, 0x22, 0x2B]
    )


def test_raster_line_puts_row_zero_on_the_first_dot():
    image = np.zeros((3, 2), dtype=bool)
    image[0, 0] = True
    image[2, 1] = True
    lines = raster_lines(image, first_dot=13)
    assert lines.shape == (2, HEAD_DOTS // 8)
    bits = np.unpackbits(lines, axis=1)
    assert np.flatnonzero(bits[0]).tolist() == [13]
    assert np.flatnonzero(bits[1]).tolist() == [15]


def test_raster_line_msb_of_byte_zero_is_dot_zero():
    image = np.ones((1, 1), dtype=bool)
    assert raster_lines(image, first_dot=0)[0, 0] == 0x80


def test_raster_lines_refuse_images_off_the_head():
    with pytest.raises(ValueError):
        raster_lines(np.ones((10, 1), dtype=bool), first_dot=HEAD_DOTS - 5)


def test_twelve_mm_geometry_stays_inside_the_measured_dots():
    # pt-1950.md, Geometry: dots 13-94 land on 12 mm tape.
    tape = TAPE_GEOMETRY[12]
    assert 13 <= tape.first_dot and tape.first_dot + tape.dots - 1 <= 94
    assert tape.verified


def test_every_tape_fits_the_head():
    for tape in TAPE_GEOMETRY.values():
        assert 0 <= tape.first_dot and tape.first_dot + tape.dots <= HEAD_DOTS


def _image(rows, columns, seed):
    return np.random.default_rng(seed).random((rows, columns)) < 0.3


def _printed(jobs):
    printer = FakePTouch()
    for job, _ in jobs:
        printer.write(0x02, job)
        printer.read(0x81, 32)
    return printer.jobs


def test_each_cut_sends_one_job_per_image():
    images = [_image(80, 30, 1), _image(40, 12, 2)]
    jobs = encode_jobs(images, CutMode.EACH, first_dot=14)
    assert [pages for _, pages in jobs] == [1, 1]
    printed = _printed(jobs)
    assert [len(job.pages) for job in printed] == [1, 1]
    for image, job in zip(images, printed, strict=True):
        dots = job.pages[0].dots()
        rows = image.shape[0]
        assert np.array_equal(dots[14 : 14 + rows], image)
        assert not dots[:14].any() and not dots[14 + rows :].any()


def test_end_cut_sends_one_job_of_pages():
    images = [_image(80, 30, 3), _image(80, 20, 4), _image(10, 5, 5)]
    jobs = encode_jobs(images, CutMode.END, first_dot=14)
    assert [pages for _, pages in jobs] == [3]
    job_bytes = jobs[0][0]
    assert job_bytes.count(b"\x0c") >= 2 and job_bytes.endswith(b"\x1a")
    [printed] = _printed(jobs)
    assert len(printed.pages) == 3
    for image, page in zip(images, printed.pages, strict=True):
        assert np.array_equal(page.dots()[14 : 14 + image.shape[0]], image)


def test_every_label_starts_with_brothers_controls():
    jobs = encode_jobs([_image(8, 4, 6)] * 2, CutMode.END, first_dot=14)
    job = jobs[0][0]
    controls = b"\x1biM\x02\x1biK\x08M\x02"
    assert job.startswith(controls)
    assert job.count(controls) == 2
    [printed] = _printed(jobs)
    assert all(page.mode == 0x02 and page.advanced == 0x08 for page in printed.pages)
    assert not printed.chained


def test_blank_columns_are_zero_lines():
    image = np.zeros((20, 5), dtype=bool)
    image[:, 2] = True
    [(job, _)] = encode_jobs([image], CutMode.EACH, first_dot=14)
    assert job.count(b"Z") >= 4
    assert job.count(b"G") == 1
