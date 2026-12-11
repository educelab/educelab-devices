# 2026-10-22: hardware tests after the move to the GenICam core

The hardware tests, rerun after the driver moved onto the shared GenICam core (ADR 0006), to check that callers see no change.

## Setup

- Host: macOS (Apple Silicon), Spinnaker SDK 4.4.0.246, PySpin 4.4.0.246 on Python 3.12.
- Cameras: five Chameleon3 CM3-U3-50S5M, firmware 1.12.3.00 (20305113, 20298452,
    20305122, 20305114, 20298479).
- USB: all on one Acroname USBHub3p (serial 0x1A43352C), one upstream USB 3 link.
- Python 3.12.15. Tests run on 20298452. Log: `spinnaker-tests-refactor-1.log`.

## Results

All 16 hardware tests passed.

- Timestamp node `Timestamp`, offset spread 35 µs over 5 measurements.
- 300 captures with 600 stale, 0 incomplete, 0 re-measured, and dtype reference drift 0.
- Throughput limit 180.864 MB/s (range 5.024-180.864, step 5.024).
- Switching to software trigger took 0.193 s, with a 58 ms turnaround. All 20 triggered
    captures began 1.8-3.3 ms after the request with no re-fires.

These match the runs before the move, so the move changed nothing callers can see.
