# 2026-10-13: naming two panels, and their macOS ports

Writing a name into two original panels' USB-serial bridges, and how macOS named their
ports before and after.

## Setup

- Panels: `MISHA_e6a00ad8` and `MISHA_2108d7a8` (original set), plugged straight into
    the Mac.
- Host: macOS, Silicon Labs Simplicity Studio 5 and its Xpress Configurator.

## Results

- Both names were written with Xpress Configurator, following the steps on the page
    ([Naming a panel](../../hardware/misha.md#naming-a-panel)). `MISHA_2108d7a8`'s
    product string was rewritten after it was first programmed, so an unlocked bridge
    can be renamed.
- Before naming, a port was named by its USB location (e.g. `/dev/cu.usbserial-110`).
    After naming, by the serial number (`/dev/cu.usbserial-MISHA_2108d7a8`).
- After naming, the port's USB description was the product string
    (`MISHA LED Panels`).
- Simplicity Studio 6 doesn't support CP210x devices or Xpress Configurator, per a
    Silicon Labs community answer read the same day.
