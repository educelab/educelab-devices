# 2026-11-04: frame-rate raise and gain steps

A script through `AravisCamera` checking the `AUTO` frame-rate raise and `gain` as 49 dB choices, then the hardware tests.

## Setup

- Camera: IDS U3-36P0XCP-M-GL, serial `4110091493`, firmware `3.90.27889`.
- Host: macOS 27 (arm64), Python 3.12.15, Aravis 0.8.36.
- Mono8 at 162 MB/s.

## Results

the frame-rate raise, as in [Frame rate](../../hardware/ids-u3-36p0xcp.md#frame-rate), and `gain` as 49 dB choices, each of which read back exactly; 6.0 dB was refused, and `el-devices genicam --gain 6` set 6.02 dB. `tests/test_aravis_hardware.py`: 24 passed, 2 skipped. The camera was left at 15 ms, 4.99971 Hz, factor 1, as found.
