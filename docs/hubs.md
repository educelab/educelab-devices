# Hubs

A hub is a device that switches power to its USB ports. A device plugged into one can be turned off and on from code, for example to recover a camera whose stream has stalled ([A stalled stream](cameras/genicam.md#a-stalled-stream)).

This example uses `SimulatedHub`, which behaves like a real hub without hardware. A [real hub](#supported-hubs) opens the same way.

```python
from educelab.devices.hubs import SimulatedHub

with SimulatedHub() as hub:
    print(hub.ports)  # (0, 1, 2, 3)
    hub.power_cycle(0)  # off, wait, then on again
    print(hub.is_powered(0))  # True
```

The calls in the example:

- `ports` lists the ports.
- `power_on(port)` and `power_off(port)` switch one, and `is_powered(port)` reads it.
- `power_cycle(port, off_time=None)` turns a port off, waits, and turns it back on.

## Power-cycling

A power cycle resets whatever is plugged into the port, the same as unplugging it and plugging it back in.
`off_time` is how many seconds the port stays off. Without it, the hub uses `power_cycle_off_time`, 1 second by default.
That default is a convention, not a measured hardware requirement. Raise it for a device that drains slowly.

`power_cycle()` turns the port back on even if the wait is interrupted (for example by Ctrl-C).

## Ports

A port is a number from `ports`. The Acroname hub's [hardware doc](hardware/acroname-usbhub3p.md) says what is known about how port numbers map to the physical ports.

A number the hub doesn't have raises `KeyError`, and so does a float or a `bool` that equals a port number.
A negative or non-finite `off_time` raises `ValueError`.

## Supported hubs

| Hub | Class | Hardware notes |
|---|---|---|
| Acroname USBHub3p | [`AcronameHub`](reference/hubs.md#educelab.devices.hubs.AcronameHub) | [Acroname USBHub3p](hardware/acroname-usbhub3p.md) |

To learn how devices open, close and share threads, read [Basics](basics.md). The [API reference](reference/hubs.md) has every method.
