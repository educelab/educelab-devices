# 2026-10-29: five cameras through Aravis on macOS, Mono16

Five CM3-U3-50S5Ms on one link through Aravis, sync against async mode, uncapped and capped.

## Setup

This run was reported from pgs-scan's 1.3.0 rig check: five CM3-U3-50S5M on the Acroname hub, all at USB 3, Mono16, uncapped (`throughput_limit` 190.9 MB/s), 20 ms exposure, gain 0, auto exposure and gain off. A round takes `not_before = now` and captures from all five in parallel threads, 4 s timeout; 30 rounds. The runs used Aravis 0.8.36 (Homebrew) and Python 3.14.8. Spinnaker figures are from PySpin 4.4.0.246 on Python 3.12. [V for each row]

## Results

| Backend, USB mode | Format | Cap | Round median / max | Frames |
|---|---|---|---|---|
| Aravis, sync (the driver then) | Mono16 | none | 4005 / 4005 ms | 1 or 2 cameras 0/30, the rest 30/30 |
| Aravis, async | Mono16 | none | 419–435 / 540–616 ms | 150/150, both open orders |
| Aravis, async | Mono16 | 80.384 MB/s | 249–251 / 374–440 ms | 150/150, no incomplete frames |
| Aravis, async | Mono16 | 90.432 MB/s | 359 / 745 ms | 150/150, 17 incomplete |
| Aravis, async | Mono16 | 70.336 MB/s | 428 / 429 ms | 150/150 |
| Aravis, async | Mono8 | 80.384 MB/s | 124 / 139 ms | 150/150, no incomplete frames |
| Aravis, async | Mono8 | none | 139 / 168 ms | 150/150 |
| Spinnaker | Mono16 | none | 286 / 373 ms | 150/150 |
| Spinnaker | Mono8 | none | 140 / 170 ms | 150/150 |

- **Which camera starved** in sync mode depended on open order, not on the camera or its cable. Every camera captured cleanly alone, and four together were fine.
- **What happened to it.** Aravis's stream statistics showed one leader and one full payload (10,027,060 bytes), 32 ignored bytes, and nothing after.

    - Its debug log (`ARV_DEBUG=sp:3`, one `arv-camera-test-0.8 -s sync` process per camera) showed the mechanism in [Hazards](../../hardware/usb3-vision.md#hazards): a 32-byte non-trailer packet after the payload, `LIBUSB_ERROR_OVERFLOW` on the 48-byte trailer read, then `LIBUSB_ERROR_PIPE` in a tight loop (about 450,000 in 5 s).
    - A good camera's trailer is also 32 bytes.
- **Async mode, same load.** Each camera dropped 6–26 frames in 8 s as "Unexpected packet type (was expecting trailer packet)", and every camera kept delivering. All five closed cleanly.
- **The cap was lost at first.** The handoff's script set `throughput_limit` before `pixel_format`, and a format change resets the limit (see [Sharing a USB link](../../hardware/usb3-vision.md#sharing-a-usb-link)). The capped rows above set it after and read it back.
- **Close hang check.** In async mode, 10 open/capture/close cycles each on the IDS camera (Mono10g40IDS and Mono8) and on `0135BAD4` (Mono16 and Mono8) showed no hang, closes in 0.08–0.28 s, and no incomplete frames in the next session. `tests/test_aravis_hardware.py`: IDS camera 23 passed, 2 skipped; `0135BAD4` 24 passed, 1 skipped.
- **Why the trailer is malformed** is **unknown**. It happens in both modes and only with the link oversubscribed. Aravis can't print a packet's bytes, so what the camera sent in place of its trailer wasn't seen.
