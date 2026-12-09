# API reference

Every public class and function, generated from the docstrings. Each page covers one kind of device: its role (the abstract class every driver of that kind implements), its simulated device, and its drivers.

New to the library? Start with [Basics](../basics.md); this section is for looking things up.

- [Devices and errors](devices.md): the `Device` base, `DeviceInfo`, events, and the error classes every driver raises.
- [Cameras](cameras.md): frame cameras, file cameras, focus drives, settings and preview.
- [Lights](lights.md): channels, levels, and the MISHA and XLC2 drivers.
- [Stages](stages.md): axes and motion, and the Foldio360 and X-Carve drivers.
- [Hubs](hubs.md): USB hub port power, and the Acroname driver.
- [Printers](printers.md): label printing, and the Brother PT-1950/1960 driver.

## Roles at a glance

The methods each role adds. A role includes the methods of the roles it extends, and every device also has the `Device` methods (see [Devices and errors](devices.md)).

| Role | Methods |
|---|---|
| `Camera` | `settings()`, `setting(name)`, `set_setting(name, value)`, `start_preview(region=None, max_size=None, *, min_size=None)`, `stop_preview()`, `preview_frame(*, not_before=None) -> PreviewFrame` |
| `FrameCamera` | adds `capture_frame(*, not_before=None, timeout=None) -> Frame`; `not_before` (an aware `datetime`) rejects frames with an earlier `timestamp`, for free-running cameras. Which moment a camera timestamps varies; its hardware doc says |
| `FileCamera` | adds `capture_files() -> list[CameraFile]`; save with `CameraFile.save(dir, stem)`, which refuses to overwrite unless asked |
| `FocusDrive` | `step(n)` (positive = toward far), `drive_to_limit("near" \| "far")`, `focus_steps`, `last_limit` |
| `Light` | `channels`, `concurrency`, `set_level(id, 0.0–1.0)`, `set_color(id, (r, g, b))`, `level(id)`, `color(id)`, `all_off()` |
| `Stage` | `axes`, `move_timeout`, `move_to({axis: pos}, timeout=None)`, `move_by({axis: offset}, timeout=None)`, `jog(axis, ±1)`, `stop()`, `position()`, `speed()`, `set_speed(value)`, `home(timeout=None)`, `is_homed`, `can_home`, `requires_homing` |
| `Hub` | `ports`, `power_on(port)`, `power_off(port)`, `is_powered(port)`, `power_cycle(port, off_time=None)` |
| `Printer` | `capabilities`, `media() -> Media \| None`, `print(images, cut=CutMode.EACH)`; see [Printers](../printers.md) |
