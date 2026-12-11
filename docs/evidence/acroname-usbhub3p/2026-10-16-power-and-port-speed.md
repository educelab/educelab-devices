# 2026-10-16: power, enumeration delay and port speed

The hub's hardware tests and read-only checks: power switching, the enumeration delay, and port speed limits with and without a USB 3 device.

## Setup

The maintainer made all runs on macOS with Python 3.13.15, pytest 9.1.1, and
brainstem 2.12.5. The logs from the speed runs name the hub as `0x1A43352C`. The first
log doesn't name the hub, firmware, or test port. The hub was the only one attached
when checked later that day.

## Results

- **Power and enumeration delay**: 7 passed in 7.79 s.

    - The hub identifies as a USBHub3p with a serial number and firmware version in the
        expected formats, and `discover()` lists it.
    - Every port reports its power.
    - `power_off()`, `power_on()`, and `power_cycle()` switch the test port.
    - A port switched off stays off across a reconnect.
    - The enumeration delay reads back and is restored.
- **Read-only checks** (`el-devices hub list`, `status`, `speed 7`, a script calling
    only SDK getters, and `system_profiler SPUSBHostDataType`): one hub, serial
    `0x1A43352C`, firmware 2.9.20, enumeration delay 1 s.

    - All 8 ports were powered at `USB3`.
    - Ports 1–5 were connected at USB 3, port 0 at USB 2, and ports 6 and 7 were empty.
    - The results are in [Identity](../../hardware/acroname-usbhub3p.md#identity) and [Ports](../../hardware/acroname-usbhub3p.md#ports).
- **Port speed, port 7 empty**: 12 passed and 3 skipped (the device tests) in
    40.35 s.

    - Each limit reads back on a fresh connection.
    - `USB2` and `DATA_OFF` survive `power_off()`/`power_on()` and `power_cycle()`.
    - Read-only checks afterwards found port 7 powered with both data lines enabled,
        nothing attached, drawing 0 µA. Every other port was as before.
- **Port speed, USB 3 device on port 7** (`ACRONAME_USB3_DEVICE=1`, `-s`), 89.57 s:

    - `USB2` applied in 0.5 s.
    - `DATA_OFF` disconnected the device in 0.3 s.
    - Raising to `USB3` without a power cycle left the device at USB 2 for 15.1 s.
    - The two reconnect cases couldn't start, because the device was still at USB 2.
- **Reconnect and raise-to-USB 3 tests**, same device and port: 3 passed in 31.46 s.

    - The device, still at USB 2 from the previous run, reached USB 3 3.6 s after a
        power cycle.
    - Raising from `USB2` to `USB3` without a cycle again left it at USB 2, for the
        5.1 s watched.
    - After `power_cycle()` it reconnected at USB 3 in 3.4–3.6 s, and at USB 2 in
        3.8 s with a `USB2` limit.
