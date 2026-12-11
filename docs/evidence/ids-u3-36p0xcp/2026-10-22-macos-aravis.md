# 2026-10-22: first runs on macOS, through Aravis

The camera's first hardware tests and `el-devices genicam` runs, after the fixes they led to.

## Setup

- Camera: IDS U3-36P0XCP-M-GL, serial `4110091493`, firmware `3.90.27889`.
- Host: the lab Mac, macOS 27 (arm64), Python 3.12, Aravis 0.8.36, sync USB mode.

## Results

- `tests/test_aravis_hardware.py`: 20 passed, 1 skipped, 2 deselected (multi-camera), with all 20 triggered captures needing no second trigger.
- `el-devices genicam`: free-running Mono10g40IDS 10/10 at 6.7 frames/s; software trigger 20/20, median 132 ms, one trigger fired again, two `size-mismatch` frames dropped.
- History: the first session passed 8 of 23 hardware tests. The fixes that followed (stream only while acquiring, `TLParamsLocked` left alone, sync USB mode (async since 2026-10-29), arrival timing, Mono10g40IDS, dating triggered frames by their trigger, the trigger settle time) are recorded on this page and in [usb3-vision.md](../../hardware/usb3-vision.md#hardware-runs).
