# 2026-10-16: hardware tests on macOS

The Foldio360 hardware tests on the lab's unit.

## Setup

- Turntable: the lab's unit, firmware `V1.0.2_1712M02669`, macOS address
    `E8A05472-C1C6-BF86-D37F-32C827F0F04A`.
- Host: macOS, Python 3.13.15.

## Results

- `pytest -m hardware tests/test_foldio360_hardware.py -s`: all 18 tests passed in
    101.7 s. Measurements are under [Timing](../../hardware/foldio360/index.md#timing),
    [cancel](../../hardware/foldio360/protocol.md#cancel), and
    [run / continue / ir_shutter](../../hardware/foldio360/protocol.md#run--continue--ir_shutter).
- The halo read back 1.0, 0.5, 0.25, and 0.0 exactly, and a 21-step ramp paced at 50 ms
    landed its last level.
- `CW` turned the platter clockwise.
- Nothing surprising beyond the ~0.27 s per-move overhead under
    [Timing](../../hardware/foldio360/index.md#timing).
