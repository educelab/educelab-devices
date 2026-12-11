# 2026-10-29: macOS, Aravis sync and then async USB mode

The driver's first macOS run in async USB mode, and a sync-mode check of the frame sizes before the switch.

## Setup

- Camera: IDS U3-36P0XCP-M-GL, serial `4110091493`, firmware `3.90.27889`.
- Host: macOS 27 (arm64), Aravis 0.8.36 (Homebrew). Python 3.12.15 for the sync-mode check, 3.14.8 for the async run.
- The five CM3-U3-50S5M on the same hub were idle.

## Results

- **Async USB mode** (the driver's first macOS run in it): `tests/test_aravis_hardware.py` 23 passed, 2 skipped. Ten open/capture/close cycles, alternating Mono10g40IDS and Mono8, each closed in 0.22–0.28 s, with no hang and no incomplete frame in the next session.
- **Sync USB mode** (before the switch to async): `test_settings_the_camera_offers` and `test_frame_size_matches_a_frame` passed, with the sizes in [Nodes](../../hardware/ids-u3-36p0xcp.md#nodes). The rest of the suite wasn't rerun.
