# Writing a driver

Subclass the role ABCs your hardware offers. The public methods are already written: they
take the lock, check the device is open, and validate arguments against what you declare
(`channels`, `axes`, `ports`, `Setting` ranges). They then call protected hooks that you
implement (`_open`, `_close`, `_set_level`, `_move_to`, and so on). Device-specific rules
(a wavelength table, an alarm state) go in your hooks.

A light's `concurrency` describes what the hardware does; the base class never turns other
channels off for you. Declare `EXCLUSIVE` only when lighting one channel already turns the
others off, and the base then records them as 0.

- If your driver records `stop()` requests (as a flag or event), clear them in
  `_motion_starting()`, which every move, homing, and jog calls first under the lock.
  Clearing them anywhere later can lose a stop that arrived while the move was starting.
- Import the vendor SDK lazily with `educelab.devices.errors.import_optional()`.
- Test protocol logic against a fake transport, and subclass the role's contract class
  from `tests/contracts/` with a `make_device` fixture.
- Record what you learn about the hardware in `docs/hardware/<model>.md` ([Writing hardware notes](hardware-notes.md)).

---
