# Focus

Where the library can drive a lens's focus, the camera gives you a `FocusDrive` for it. On a gphoto2 camera it's `camera.focus`. A focus drive is a device role of its own that shares the camera's connection, so opening it opens the camera if needed ([Basics](../basics.md#facts-that-shape-every-call)).

```python
from educelab.devices.cameras import SimulatedFocusDrive

with SimulatedFocusDrive() as focus:
    focus.drive_to_limit("near")  # a known starting point
    focus.step(100)  # positive steps move toward far
    print(focus.focus_steps, focus.last_limit)  # 100 near
```

- `step(n)` moves the focus `n` steps. Positive is toward far.
- `drive_to_limit("near")` or `drive_to_limit("far")` moves until the lens stops.
- `focus_steps` counts steps from `last_limit`, the limit last reached.
- A move that reaches a limit raises `FocusLimitReached`. Its `.limit` says which.

A move can fail partway for a reason other than reaching a limit, such as a timeout or a lost connection. The lens is then somewhere unknown, so `focus_steps` and `last_limit` both become `None` until the next `drive_to_limit()`.

## Next steps

- To focus while watching a preview, see [Focusing](preview.md#7-focusing).
- What the Nikon Z7 II needs for focus moves (AF-S, and a lens with a focus motor) is in its [hardware notes](../hardware/gphoto2-cameras.md).
