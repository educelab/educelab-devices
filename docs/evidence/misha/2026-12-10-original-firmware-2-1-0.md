# 2026-12-10: original set on firmware 2.1.0

Checks that 2.1.0, built for the original LED set, behaves as 2.0.0 on an original
panel.

## Setup

- Panel: `MISHA_5d5bbef1`, flashed with firmware 2.1.0 built for the original set,
  hardware 1.1.
- Host: MacBook Pro, macOS, Python 3.12, at `/dev/cu.usbserial-MISHA_5d5bbef1`. No
  VIS-NIR panel attached.

## Results

- `el-devices discover` listed it under `misha`, model `MISHA`.
- `el-devices misha`: firmware 2.1.0, hardware 1.1. Nothing lit when opened, every band
  from 365 to 940 nm acknowledged at 25%, nothing lit after all off.
- `el-devices misha --visnir --port /dev/cu.usbserial-MISHA_5d5bbef1` refused the panel:
  "the panel at /dev/cu.usbserial-MISHA_5d5bbef1 is a MISHA panel; leave out --visnir".
- `pytest -m hardware tests/test_misha_hardware.py`: 27 passed, 31 skipped, in 29 s. The
  skips were the VIS-NIR set's tests (no VIS-NIR panel attached), and `1040nm` and
  `white`, which aren't bands of the original set.
