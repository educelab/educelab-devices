# Stages

A stage is a device that moves something along one or more axes. Linear axes are measured in millimetres and rotary axes in degrees. A turntable is a stage with one rotary axis; a gantry has linear ones.

This example uses `SimulatedStage`, which behaves like a real stage without hardware. A [real stage](#supported-stages) opens the same way.

```python
from educelab.devices.stages import SimulatedStage

with SimulatedStage() as stage:
    print([axis.name for axis in stage.axes])  # ['x', 'y', 'theta']
    stage.move_to({"x": 100.0, "y": 50.0})  # returns once the stage arrives
    stage.move_by({"theta": 90.0})
    print(stage.position())  # {'x': 100.0, 'y': 50.0, 'theta': 90.0}
```

The calls in the example:

- `move_to({axis: position})` moves to absolute positions, and `move_by({axis: offset})` moves relative to where the stage is. Both return once the stage has arrived.
- `jog(axis, +1)` or `jog(axis, -1)` starts one axis moving and returns at once; `stop()` ends it.
- `stop()` also interrupts a move running in another thread. That move raises `PositionError` ([Threading](basics.md#threading)).
- `position()` reports where the stage is, in machine coordinates: what the hardware counts, not an origin you set ([ADR 0003](adr/0003-stages-report-machine-coordinates.md)).

## Speed

`speed()` is a `Setting` named `"speed"`, in mm/s if the stage has any linear axis and deg/s
if it is rotary only. Stages with fixed speeds (the Foldio360) list them as `choices`;
others (GRBL feed rates) give a range. `set_speed()` applies to later moves and jogs.

## Precision

Positions are only as fine as the hardware counts them. A stage that counts whole degrees
(the Foldio360) rounds targets to the nearest degree and accepts a move that lands within
±1° of it, so compare its positions with that tolerance, not exactly. Each stage's hardware
doc gives its resolution.

## Homing

Homing means finding the stage's reference position from the hardware. `can_home` says the stage has a reference, such as limit switches, that `home()`
can find. `home()` raises `NotImplementedError` on stages without one. `requires_homing`
(which implies `can_home`) means the stage refuses to move until you have homed it on the
current connection.

## Rotary axes

`move_to()` is absolute. On a wrapping axis, 720° is the same position as 0°, so
`move_to({"theta": 720})` from 0 doesn't move, and repeating any `move_to()` does nothing.
Whole turns are relative moves: `move_by({"theta": 720})` turns twice. To count turns
instead, declare the axis without wrapping, for example
`SimulatedStage(axes=(Axis("theta", AxisKind.ROTARY),))`. Its position then keeps
counting past 360.

## Supported stages

| Stage | Class | Hardware notes |
|---|---|---|
| Foldio360 turntable (Bluetooth) | [`Foldio360`](reference/stages.md#educelab.devices.stages.Foldio360) | [Foldio360](hardware/foldio360/index.md) |
| X-Carve gantry (GRBL) | [`XCarve`](reference/stages.md#educelab.devices.stages.XCarve) | [X-Carve](hardware/xcarve-grbl.md) |

To learn how devices open, close and share threads, read [Basics](basics.md). The [API reference](reference/stages.md) has every method.
