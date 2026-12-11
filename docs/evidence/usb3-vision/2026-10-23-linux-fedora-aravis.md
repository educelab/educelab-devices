# 2026-10-23: Aravis on Fedora

A CM3-U3-50S5M through Aravis on Linux: usbfs memory, and stream restarts that broke the camera's endpoint.

## Setup

- Host: Fedora, Python 3.14.8, Aravis built from source, async USB mode.
- Camera: CM3-U3-50S5M `0135BAD4`, firmware `1.12.3.00`.

## Results

- **usbfs memory.** On a machine still at the kernel's 16 MB default, the three-camera test got only incomplete frames. Raising `usbfs_memory_mb` to 1000 fixed it.
- **Restarting the stream.** With the memory raised, every test passed until the first stream restart, in the pixel-format test (even setting the format the camera already had). From that restart on, every frame was `missing-packets`, through reopening. Aravis logged `Leader/Payload/Trailer transfer failed (LIBUSB_TRANSFER_ERROR)` for every transfer.
- **A probe** (Aravis alone, no driver; three restarts each, power-cycled between runs) showed what matters:

    | How the stream was restarted | Result |
    |---|---|
    | Stop, drop the stream, new stream (the driver then) | broke on restart 2 and stayed broken |
    | Stop, drop, wait 0.5 s, new stream | broke on restart 2, recovered on 3 |
    | Stop, wait 0.3 s, drop, new stream | 3 of 3 clean |
    | Stop and start on the same stream | 3 of 3 clean |
    | The first way, in sync mode | 3 of 3 clean |

    The camera has no `AcquisitionAbort`. The driver now waits before dropping an async stream (see [Hazards](../../hardware/usb3-vision.md#hazards)).

- **Rerun with the fix:** 23 passed, 1 skipped (the check for cameras that can't be timed), the three-camera test among the passes.

    - Mono8 and Mono16 both captured, there were no incomplete frames, and the offset spread over 5 measurements was 10 µs.
    - 300 `not_before` captures met 600 stale frames, at 11.9 captures per second.
    - Switching to software trigger took 1.25 s, with a 57 ms turnaround. The 20 triggered exposures began 9–133 ms after the request, none needing a second trigger.
    - The IDS camera, rerun on the same machine with the fix, passed too (see [ids-u3-36p0xcp.md](../../hardware/ids-u3-36p0xcp.md#hardware-runs)).
