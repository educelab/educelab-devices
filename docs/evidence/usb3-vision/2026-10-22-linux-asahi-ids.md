# 2026-10-22: the IDS camera on Fedora Asahi (arm64), GenTL and Aravis

GenTL and Aravis on Linux with the IDS camera: the proxy producer and a USB 2 adapter.

## Setup

- Host: Fedora on Asahi Linux, arm64.
- Camera: the IDS U3-36P0XCP, through IDS peak's producer and through Aravis.

## What was done

The IDS camera: see [ids-u3-36p0xcp.md](../ids-u3-36p0xcp/2026-10-22-linux-asahi.md#gentl-on-linux). In short, over USB 3 GenTL works but can't time the camera's frames. Aravis in sync USB mode got only incomplete frames. Rerun in async mode, it passed 22 tests with 2 skipped.

## Results

- **IDS's proxy producer.** IDS peak installs `ids_proxygentl.cti` beside `ids_u3vgentl.cti` and `ids_gevgentl.cti`. The proxy wraps IDS's other producers.

    - With the folder in `GENICAM_GENTL64_PATH`, the driver loaded the camera's producer twice, and opening failed with an exception on close.
    - Moving the proxy out of the folder fixed it. So did naming `ids_u3vgentl.cti` itself in `GENICAM_GENTL64_PATH` (or `--producer` / `producer=`). [V by the maintainer]
    - The driver now skips a producer that fails, with a warning. Naming the one producer you want is still the reliable setup ([Fedora](../../setup/fedora.md#gentl), [Ubuntu](../../setup/ubuntu.md#gentl)).
- **Check the link is USB 3.** The first runs went through a USB 2 A-to-C adapter. Aravis then reported `USB 2.10 (Low bandwidth)`, its stream completed no frames, and GenTL's control channel fell apart.

    - With a direct USB 3 connection (5000M in `lsusb -t`), GenTL passed every test that doesn't need timing.
    - Aravis logs the link speed when it opens a camera (with `Aravis.debug_enable("device:1")`). [V]
