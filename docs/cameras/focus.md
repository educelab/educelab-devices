# Focus

Where the library can drive a lens's focus, the camera hands out a `FocusDrive` for it. A gphoto2 camera's is `camera.focus`. It's a role of its own, sharing the camera's connection: opening it opens the camera if needed ([Basics](../basics.md#facts-that-shape-every-call)).

```python
from educelab.devices.cameras import SimulatedFocusDrive

with SimulatedFocusDrive() as focus:
    focus.drive_to_limit("near")  # a known starting point
    focus.step(100)  # positive steps move toward far
    print(focus.focus_steps, focus.last_limit)  # 100 near
```

- `step(n)` moves the focus `n` steps; positive is toward far.
- `drive_to_limit("near")` or `drive_to_limit("far")` moves until the lens stops.
- `focus_steps` counts steps from `last_limit`, the limit last reached.
- A move that reaches a limit raises `FocusLimitReached`; its `.limit` says which.

`focus_steps` counts steps from `last_limit`. A move that fails partway for any reason
other than reaching a limit (a timeout, a lost connection) leaves the lens somewhere
unknown, so both become `None` until the next `drive_to_limit()`.

To focus while watching a preview, see [Focusing](preview.md#7-focusing). What the Nikon Z7 II needs for focus moves (AF-S, and a lens with a focus motor) is in its [hardware notes](../hardware/gphoto2-cameras.md).
