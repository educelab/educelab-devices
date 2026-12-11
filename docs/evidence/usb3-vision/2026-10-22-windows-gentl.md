# 2026-10-22: GenTL on Windows

The first GenTL hardware runs on Windows, which found the coarse-clock problem, and the rerun with its fix.

## Setup

- Camera: CM3-U3-50S5M `20305122`, firmware `1.12.3.00`.
- Producer: Spinnaker's (`C:\Program Files\FLIR Systems\Spinnaker\cti64\vs2015\FLIR_GenTL_v140.cti`).
- Host: Windows, Python 3.12.10, genicam 1.6.0.

## Results

**CM3-U3-50S5M** (`20305122`, firmware `1.12.3.00`) through Spinnaker's producer (`C:\Program Files\FLIR Systems\Spinnaker\cti64\vs2015\FLIR_GenTL_v140.cti`), Python 3.12.10, genicam 1.6.0: 22 of 23 hardware tests passed. [V] for each point below, on this unit:

- **Coarse clock.** The timestamp offset spread over 5 measurements was 8.2 ms, against 2–35 µs on the Mac, so `test_timestamp_offset_is_stable` failed. Python 3.12's `time.time()` on Windows ticks every 15.6 ms, and the latch measurement read it either side of each latch.
- **Stale triggered frames, from the same cause.** In `el-devices genicam --trigger software`, every one of 20 captures dropped its first frame as stale and took the next. Exposures began a median 77 ms after the request (61–146 ms in the hardware test), against 2–3 ms on the Mac. An offset several milliseconds off dates a triggered frame more than the 1 ms tolerance before its trigger.
- **Other results, before the fix.** Busy detection, reopening, pixel formats (Mono8 and Mono16), throughput limit and newest-only all passed.

    - 300 `not_before` captures met 563 stale frames, at 13.4 captures per second.
    - Switching to software trigger took 1.23 s, with a "47 ms" turnaround: exactly three ticks of `time.monotonic()`, which the driver then used to time it.
    - genapi refused an out-of-range exposure.
- The driver reads host time from `host_time()`, and times short intervals with `perf_counter()` (see [How the drivers differ](../../hardware/usb3-vision.md#how-the-drivers-differ-from-aravis-and-gentl)). The unit tests pass under a simulated 15.6 ms clock.
- **Rerun with the fix** (same camera, Python 3.12.10): 23 of 23 passed (1 skipped: the multi-camera test). [V]

    - The offset spread over 5 measurements fell from 8.2 ms to 86 µs.
    - Switching to software trigger took 0.11 s, with a 58 ms turnaround, and the 20 triggered captures needed no second trigger.
    - In `el-devices genicam --trigger software`, 1 of 20 captures dropped a stale frame (against 20 of 20). Exposures began a median 9.7 ms after the request, most of it the 10 ms settle wait after the previous frame.
    - 300 `not_before` captures met 480 stale frames, at 13.8 captures per second.
- **Serial and address.** `discover()` lists the FLIR serial (`20305122`) at an address like `USB\VID_1E10&PID_3300&MI_00\7&C357BFF&0&0000_0`.
