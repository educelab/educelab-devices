# Hubs

A hub switches power to its USB ports, so a device plugged into one can be turned off and on from code, for example to recover a camera whose stream has stalled ([A stalled stream](cameras/genicam.md#a-stalled-stream)).

```python
from educelab.devices.hubs import SimulatedHub

with SimulatedHub() as hub:
    print(hub.ports)  # (0, 1, 2, 3)
    hub.power_cycle(0)  # off, wait, then on again
    print(hub.is_powered(0))  # True
```

- `ports` lists the ports.
- `power_on(port)` and `power_off(port)` switch one, and `is_powered(port)` reads it.
- `power_cycle(port, off_time=None)` turns a port off, waits, and turns it back on.

`power_cycle()` turns the port back on even if the wait is interrupted (e.g. by Ctrl-C).

## The lab's hubs

| Hub | Class | Hardware notes |
|---|---|---|
| Acroname USBHub3p | [`AcronameHub`](reference/hubs.md#educelab.devices.hubs.AcronameHub), from `educelab.devices.hubs` | [Acroname USBHub3p](hardware/acroname-usbhub3p.md) |

The [API reference](reference/hubs.md) has every method.
