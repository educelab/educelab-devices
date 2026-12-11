# 2026-10-23: GenTL on Windows

The GenTL hardware tests on Windows, through IDS peak's kernel-driver producer.

## Setup

- Camera: IDS U3-36P0XCP-M-GL, serial `4110091493`, firmware `3.90.27889`.
- Host: Windows, Python 3.12.10, IDS peak's `ids_u3vgentlk.cti`.

## Results

`tests/test_gentl_hardware.py` 17 passed, 7 skipped, the same as on Linux. Mono10g40IDS decoded to 10 bits. The IDS GigE Vision producer and Spinnaker's producer loaded beside it without trouble.
