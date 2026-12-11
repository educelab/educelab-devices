# 2026-10-22: Aravis 0.8.36 on macOS, first hardware runs

The first runs of `tests/test_aravis_hardware.py` on real cameras, and the fixes they led to.

## Setup

These runs used the lab Mac with five Chameleon3 CM3-U3-50S5M cameras and one IDS camera, through `tests/test_aravis_hardware.py`.

- Host: the lab Mac (macOS 27, Apple Silicon). Aravis 0.8.36 (Homebrew).

## What was done

The IDS camera's results, from the first session (8 of 23 passed) to all passing, are in [ids-u3-36p0xcp.md](../../hardware/ids-u3-36p0xcp.md). What they taught about Aravis itself is in [How the drivers differ](../../hardware/usb3-vision.md#how-the-drivers-differ-from-aravis-and-gentl) and [Hazards](../../hardware/usb3-vision.md#hazards).

## Results

**CM3-U3-50S5M** (serial `0135BAD4` in Aravis, `20298452` in Spinnaker; firmware `1.12.3.00`), Python 3.12 (`aravis-test-flir-1.log`): 20 of 23 passed. All 23 pass after these fixes, each verified on this unit:

- **Serial numbers differ between libraries.** Aravis lists FLIR cameras by their serial number in hex (`0135BAD4` is 20298452, also the end of the address `1E100135BAD4`), not in FLIR's decimal form. Address a camera by the serial its own backend's `discover()` reports.
- **Locks.** `get_feature_access_mode()` ignores `pIsLocked`. `ExposureTime` read as RW under `ExposureAuto = Continuous`, while `is_locked()` was true. The driver now checks `is_locked()` (Aravis's `arv_gc_feature_node_get_actual_access_mode` never consults the lock).
- **Range check.** With Aravis's range check on, writing Mono16 failed: "Value '17825799' greater than allowed maximum '17301505'". The camera's XML gives the register behind `PixelFormat` a maximum of Mono8's code.

    - With the check off, Mono16 writes and captures.
    - The driver leaves the check off, since the core already checks ranges. The camera then accepts an out-of-range exposure write without error.
- **Changing the payload.** Making a new stream before the old one was finalized sometimes left the new stream with no frames (2 runs in 3). Finalizing a stream disables the camera's stream channel. The driver now drops the old stream first. Mono8 → Mono16 → Mono8 then captured every time.
- **Newest only.**

    - Before the stream callback, a capture after a 1 s pause got a frame exposed 972 ms before the call. The buffers had filled, and Aravis dropped the newer frames.
    - With the callback recycling older frames as new ones land, 300 `not_before` captures met 301 stale frames rather than 599. The capture rate rose from 11.9 to 17.8 per second.
- **Releasing the camera.** A buffer left in a failed test's traceback kept the stream, and with it the USB interface, after close. Reopening then failed with `LIBUSB_ERROR_ACCESS`. Buffers now reach the stream only through their connection.
- **Timestamps.** The offset spread over 5 measurements was 6 µs. The buffer's arrival time minus the device stamp was 0.8 ms on all 10 frames, at 27.9 ms exposure.

    - Aravis takes the arrival time when the frame's leader packet arrives (`arvuvstream.c`), so the camera stamps the frame just before sending it.
    - That fits the stamp marking the end of exposure, as with Spinnaker.
- **Software trigger.** Switching to software trigger took 1.1 s, with a 57 ms turnaround. Triggered exposures began 0.7–1.0 ms after the request (one at 57 ms), against 2–3 ms through Spinnaker.
- **Missing nodes.** There is no `AcquisitionResultingFrameRate` through Aravis (`AcquisitionFrameRate` exists). `PixelFormat` also offers `Mono12Packed` and `Mono12p`, which the driver couldn't shape then (it does now; [spinnaker.md](../../hardware/spinnaker.md#pixel-formats)).
