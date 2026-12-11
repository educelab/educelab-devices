# Writing a driver

A driver is a subclass of the role classes your hardware offers (`Light`, `Stage`,
`FrameCamera` and so on). The public methods are already written: they take the lock,
check the device is open, and validate arguments against what you declare (`channels`,
`axes`, `ports`, `Setting` ranges). They then call protected hooks that you implement
(`_open`, `_close`, `_set_level`, `_move_to`, and so on). Device-specific rules (a
wavelength table, an alarm state) go in your hooks.

Start by reading the role's page in the [API reference](../reference/index.md), and
[Basics](../basics.md) for the behavior every device must have.

## Rules for drivers

- Put the driver in the subpackage for its hardware type (`educelab.devices.lights`, for
  example), never one named for a vendor or a consuming project.
- Import the vendor SDK lazily with `educelab.devices.errors.import_optional()`, so the
  subpackage imports without the SDK. Declare a PyPI-hosted SDK as an optional extra named for
  the backend in `pyproject.toml`, and add it to `[all]`.
- Keep the driver blocking and free of framework dependencies such as Qt
  ([ADR 0001](../adr/0001-framework-free-blocking-device-apis.md)).
- If your driver records `stop()` requests (as a flag or event), clear them in
  `_motion_starting()`, which every move, homing, and jog calls first under the lock.
  Clearing them anywhere later can lose a stop that arrived while the move was starting.
- A light's `concurrency` describes what the hardware does; the base class never turns
  other channels off for you. Declare `EXCLUSIVE` only when lighting one channel already
  turns the others off, and the base then records them as 0.

## Testing

Each role has a contract suite in `tests/contracts/`: the rules every device of that role
follows. Subclass the contract for each role your driver offers, and override the
`make_device` fixture to return a callable that makes a new, unopened device. Test protocol logic against a
fake transport. The fakes the existing drivers use are in `tests/fakes/`.

## Documenting

Record what you learn about the hardware in `docs/hardware/<model>.md`
([Writing hardware notes](hardware-notes.md)). If the model belongs to a category with an
onboarding checklist in `docs/hardware/onboarding/`, run it before a rig relies on the
model. If you add a manual hardware check, add it as an `el-devices` subcommand: the
project has one console script and no others.
