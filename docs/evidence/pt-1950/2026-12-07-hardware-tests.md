# 2026-12-07: hardware tests

`pytest -m hardware tests/test_ptouch_hardware.py`: the `Printer` contract and a 6.4 KB two-label batch.

## Setup

- Printer: Brother PT-1950, unit `A6G180619`, 12 mm white laminated tape.
- Host: macOS, Python 3.15. Tape set at 84 dots.

## Results

26 passed and 2 were skipped:

- No-media, which needs the cassette out.
- Mixed kinds, since only bilevel is listed.

The print tests ran a second time by mistake and passed again. pyusb's `libusb0` module
raises three `ctypes` deprecation warnings on Python 3.15. They come from pyusb and are
harmless.
