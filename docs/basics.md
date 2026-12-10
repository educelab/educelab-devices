# Basics

This page covers what every device has in common, whatever its hardware:

- how to open and close one
- how calls block and share threads
- what errors and events mean
- what the library leaves to you

Read it once after [Get started](get-started/index.md), then come back as a reference. The pages for each kind of device ([cameras](cameras/index.md), [lights](lights.md), [stages](stages.md), [hubs](hubs.md) and [printers](printers.md)) build on it. The [hardware notes](hardware/README.md) cover each model. The [ADRs](adr/README.md) (architecture decision records) give the reasons behind the design, and this page cites them by number.

The short version: a device is a blocking, thread-safe handle on a piece of hardware. It remembers only what it learned since `open()`. Most of what follows comes from that.

## Facts that shape every call

1. **Every method blocks until the hardware is done.** For a stage move, "done" means
   the stage has arrived. There are no futures, coroutines, or Qt signals ([ADR 0001](adr/0001-framework-free-blocking-device-apis.md)). An application that needs a responsive UI calls devices from a worker thread.
2. **One call at a time per device.** Each device has a lock, and public methods take it,
   so calls from different threads run one after another instead of interleaving. The
   exceptions are `Stage.stop()` and `Stage.position()` ([Threading](#threading)).
3. **Devices persist nothing.** No cached addresses, origins, or settings files. A device
   forgets everything it learned (homing, focus position) when it closes. If you want
   something remembered, your application owns that, along with the risk of it going
   stale.
4. **Roles, not vendors.** Code against `Camera`, `Light`, `Stage`, `Hub`, `FocusDrive`, or `Printer`.
   One device can offer several roles. A driver either implements them in one class or
   hands out a second object for a role that shares the device's connection and lock.
   For example, the Foldio360 is a `Stage`, and its built-in light is the `Light` at
   `Foldio360.halo`. A gphoto2 camera's lens focus is the `FocusDrive` at `camera.focus`.

    Such a role is opened and closed on its own:

    - Opening it opens the device if needed.
    - Closing it closes the device only if the role was the one that opened it.
    - Closing the device closes the role too.
5. **Positions are machine coordinates.** A stage reports what the hardware counts, not
   an origin you pinned ([ADR 0003](adr/0003-stages-report-machine-coordinates.md)).

## Lifecycle

```python
from educelab.devices.lights import SimulatedLight

light = SimulatedLight()  # stores configuration; no I/O
light.open()  # connects
try:
    light.set_level("uv", 0.5)
finally:
    light.close()
```

The context manager does exactly this:

```python
with SimulatedLight() as light:
    light.set_level("uv", 0.5)
```

Both forms are supported on purpose. A long-lived worker that connects on one event and
disconnects on another can't use a `with` block, so `open()` and `close()` are public and
**idempotent**: calling `open()` on an open device does nothing, and neither does `close()` on a
closed one. A closed device can be opened again.

- **Constructors never touch hardware.** You can build devices from a config file, pass
  them around, and open them later.
- **`close()` always leaves the device closed.** If disconnecting fails, the error is
  raised, but `is_open` is already `False`, so a retry of `open()` starts clean.
- **Calling a role method on a closed device raises `NotConnected`.**
- **`discover()` is a classmethod** that lists devices of that type attached to the host,
  as `DeviceInfo`s, without opening them. Drivers that can't enumerate return `[]`.
  `el-devices discover` runs every installed backend's `discover()`. A device that can
  only be identified by talking to it (the XLC2) also has `probe()`, which opens
  candidate ports and so resets the boards behind them. `discover()` never calls it, but
  opening an XLC2 by `serial_number=` does.
- **`info` identifies a device**: `backend`, `model`, and, where known, `address`,
  `serial_number`, `firmware_version` and `vendor`. A camera reports `vendor` once
  open when the hardware provides it, and most drivers fill in more once open. A camera's hardware
  doc says where its strings come from.

## Blocking and timeouts

Long operations take a `timeout` in seconds:

- `None` means the device's default: `Stage.move_timeout` for stages, `FrameCamera.capture_timeout` for frame cameras.
- The Foldio360 and the X-Carve can predict a move's duration. They leave `move_timeout` at `None` and derive each limit from the prediction. Set `move_timeout` to use a fixed limit instead.
- `math.inf` waits indefinitely.

A device that doesn't finish in time raises `DeviceTimeout`, which is also a `TimeoutError`.

Pass your own timeout when you know something the default doesn't, e.g. a heavy load
that accelerates slowly, or a test where you'd rather fail fast. Defaults are deliberately
loose: a false timeout on a healthy move is worse than a late one on a wedged move.

After a timeout, the hardware's state is suspect. A move that timed out may have stopped
partway, so read `position()` before assuming where the stage is.

## Threading

Public methods are thread-safe and serialized by a per-device reentrant lock. Two threads
can share a device safely. They take turns.

Two `Stage` methods don't take the lock, because they have to work *during* a move:

- **`stop()`** can be called from any thread while another thread is blocked in
  `move_to()`. The interrupted move raises `PositionError`.
- **`position()`** returns the last known position without waiting for a move to finish,
  so while the stage is moving the value may be slightly stale.

A driver may run its own threads or a private asyncio loop (e.g. for BLE). They never
appear in the public API.

## Settings

Camera settings and a stage's `speed()` are `Setting`s. A `Setting` says what it accepts:

- `choices`: only these values (e.g. a DSLR's shutter speeds, as seconds).
- `minimum` and `maximum`: any value in range, when there are no choices.
- `step`: the hardware takes only `minimum + k * step` and rounds anything else itself.

A value is stored as the setting's own type, so an int written to a float setting such as
`exposure_time` reads back as a float.

A setting's `value` is `None` while the device is in a state the setting can't express as a
value, such as a DSLR at Bulb (`exposure_time`) or Auto ISO (`iso`). The setting is still
listed with what it accepts, and writing one of those values leaves that state. Code that
reads `.value` must handle `None`.

A setting with `accepts_auto` also takes `AUTO` (`educelab.devices.settings`, exported by
`educelab.devices.cameras`): the library chooses the value, as that setting documents,
and the setting reads `AUTO` while it does. It isn't an alias for a camera's own auto
mode. Currently only GenICam cameras' `frame_rate` does.

Code that searches for a value, like automatic exposure calibration, should use
`setting.nearest(value)` to get one the camera will keep exactly:

- It picks the closest allowed value, breaking ties toward the lower one.
- `direction="down"` picks the largest allowed value not above `value`, and `direction="up"` the smallest not below it.
- A value outside the allowed range gives the closest allowed value at that end.
- With `strict=True`, a value more than half a step past either end raises `ValueError` instead. Use it to round a value someone typed without quietly replacing one far off.

A `Setting` is a snapshot. What one setting accepts can depend on others (maximum exposure
on frame rate, shutter speeds on the exposure mode), so read it again after changing
anything else.

## Units and numbers

Every device uses the same units: seconds for time, millimetres for linear axes, degrees for rotary axes, and fractions from 0.0 to 1.0 for light levels. Cameras have canonical settings with their own units ([Cameras](cameras/index.md#settings)).

Numeric arguments can be Python numbers or numpy scalars (e.g. values from `np.linspace`).

## Errors

There are two families, and they mean opposite things about who made the mistake.

**Your arguments**, checked before anything reaches the hardware, raise built-in
exceptions. These are bugs in the calling code, so don't catch them to paper over a
problem.

| Exception | Raised for |
|---|---|
| `KeyError` | An unknown channel ID, axis name, port, or setting name |
| `ValueError` | A value out of range: a light level outside 0.0–1.0, a setting outside its limits, a `set_color()` on a mono channel |
| `TypeError` | A value of the wrong type: a string level, a float step count, an image of a kind the printer doesn't take |

**The device or its connection** raises a `DeviceError` (in `educelab.devices.errors`):

| Exception | Means |
|---|---|
| `DeviceNotFound` | Nothing answered at the configured address |
| `NotConnected` | The device isn't open, or its connection was lost |
| `DeviceTimeout` | The device didn't respond or finish in time (also a `TimeoutError`) |
| `StreamStalled` | A free-running camera stopped sending frames (also a `DeviceTimeout`); `.counters` holds what it counted. See [A stalled stream](cameras/genicam.md#a-stalled-stream) |
| `CommandRejected` | The device received a command and refused it |
| `DeviceBusy` | Another process holds the device, or it's busy with another operation |
| `PositionError` | A stage target is outside its axis's limits, the stage needs homing, or `stop()` interrupted a move |
| `FocusLimitReached` | A focus drive hit its near or far limit; `.limit` says which |
| `PrintError` | A printer had no media, or reported an error; `.printed` counts the images it confirmed first |

Catch `DeviceError` for "the hardware didn't cooperate". Error messages name the device
and, when there's a known remedy, say what to try.

**Missing SDKs** raise `ImportError` when you first use the backend, not when you import
the package. The message names the extra to install, e.g.
`pip install 'educelab-devices[serial]'`. Many backends need more than their extra
(vendor SDKs, udev rules, OS permissions), and a missing step often hides a device
without an error: the [setup guides](setup/index.md) cover each platform, and
`el-devices setup check` reports what a machine lacks.

## Events

A few things happen without a method call, such as a connection dropping. Devices report
these to listeners:

```python
from educelab.devices import Disconnected
from educelab.devices.lights import SimulatedLight

device = SimulatedLight()  # any device


def on_event(event):
    if isinstance(event, Disconnected):
        print(f"{event.device!r} lost its connection: {event.reason}")


device.add_listener(on_event)
```

- Listeners receive a `DeviceEvent` subclass and can dispatch on its type.
- They may be called from a driver's internal thread, so return quickly. A Qt consumer
  re-emits the event as a signal.
- An exception in a listener is logged, not raised into the device.
- Adding a listener twice has no effect; removing one that was never added is harmless.

## Logging

Every driver logs through `logging.getLogger(__name__)` under `educelab.devices`. Raw
protocol traffic is at `DEBUG`. Devices never `print`. To see traffic:

```python
import logging

logging.getLogger("educelab.devices").setLevel(logging.DEBUG)
```

or run `el-devices -v <command>`.

## What the library deliberately doesn't do

Each of these is a decision, not an omission. If you need the behavior, put it in your
code. The docs call code that uses the library a *consumer*: your script, your
application, or a framework wrapper around the devices.

| Not done | Why, and where it goes instead |
|---|---|
| Persist anything | A stored origin or address can go stale without anyone noticing. The code that persists it owns the warning. `CameraFile.save()` is the only file the library writes |
| Pin origins on stages | Stages use machine coordinates ([ADR 0003](adr/0003-stages-report-machine-coordinates.md)). Offsets belong to the consumer |
| Home on connect | Homing moves hardware and is always an explicit `home()` |
| Decode raw camera files | Cameras return files exactly as produced ([ADR 0002](adr/0002-cameras-do-not-decode-raw-files.md)). Decode the bytes in memory if you need pixels |
| Guess at state the hardware can't report | A wrong guess (e.g. that a turntable was power-cycled because it reads 0) is worse than a documented habit. The hardware doc says what can't be detected |
| Retry commands | Whether a retry is safe depends on the device and on what the consumer is doing |
| Sequence a capture or manage a rig | Rigs and workflows belong to consumers |
| Offer framework wrappers | Qt or asyncio wrappers live in consumers until two of them need the same one ([ADR 0001](adr/0001-framework-free-blocking-device-apis.md)) |
| Lay out or convert images for printing | Printers take finished images of the kinds they list ([ADR 0010](adr/0010-printers-print-images-layout-belongs-to-consumers.md)). Draw text and QR codes, and threshold or dither, in your code, where you can see the result |

## Without hardware

Every kind of device has a simulated one that behaves like the real thing, so you can write and test code away from a rig: see [Simulated devices](developers/simulated.md). `el-devices simulate` runs each through a few operations, which is a quick way to check an install.

## Next steps

Pick the page for your device: [Cameras](cameras/index.md), [Lights](lights.md), [Stages](stages.md), [Hubs](hubs.md) or [Printers](printers.md). To get a machine ready first, see [Setup](setup/index.md).
