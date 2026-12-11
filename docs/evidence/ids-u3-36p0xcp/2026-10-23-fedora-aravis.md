# 2026-10-23: Aravis on Fedora

The hardware tests through Aravis on the second lab machine, with the wait before a stream is dropped.

## Setup

- Camera: IDS U3-36P0XCP-M-GL, serial `4110091493`, firmware `3.90.27889`.
- Host: Fedora (the second lab machine), Python 3.14.8, Aravis from source, async USB mode.

## Results

`tests/test_aravis_hardware.py` 22 passed, 2 skipped. The arrival-timed offset spread was 0.92 ms. 300 `not_before` captures met 300 stale frames, at 2.5 captures per second. Switching to software trigger took 0.30 s, with a 139 ms turnaround, and the 20 triggered exposures began 2–10 ms after the request, none needing a second trigger.
