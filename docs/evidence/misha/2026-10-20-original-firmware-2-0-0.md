# 2026-10-20: original panels on firmware 2.0.0

The first hardware runs of `MishaLight` against firmware 2.0.0.

## Setup

- Panels: `MISHA_2108d7a8` and `MISHA_e6a00ad8`, both firmware 2.0.0, hardware 1.1.
- Host: macOS (Apple Silicon), Python 3.14. `MISHA_2108d7a8` was at
  `/dev/cu.usbserial-MISHA_2108d7a8`.
- Raw logs: `misha-1-check.log`, `misha-2-tests*.log`.

## Results

- `el-devices misha` on `MISHA_2108d7a8`: nothing lit when opened, every band from 365
  to 940 nm acknowledged at 25%, nothing lit after all off.
- Hardware tests: 25 of 25 passed on each panel, about 23 s per run. They cover:

    - identification on current firmware
    - every band lit alone and turned off
    - lighting a band turning off the lit one
    - changing the lit band's level
    - zeroing an unlit band
    - all off
    - `ERR` for an unknown wavelength, an intensity over 100 and a malformed command,
      each changing nothing
    - a reopened panel resetting dark

Moved here from the hardware page's "Hardware runs" section on 2026-12-10, when run
logs moved to evidence files.
