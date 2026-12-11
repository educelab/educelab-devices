# Lights

A light is a device that shines illumination on what you're imaging. It has one or more channels, such as white, UV or an RGB group. You set each channel to a level from 0.0 (off) to 1.0 (full), and an RGB channel also takes a color.

This example uses `SimulatedLight`, which behaves like a real light without hardware. A [real light](#supported-lights) opens the same way.

```python
from educelab.devices.lights import SimulatedLight

with SimulatedLight() as light:
    print([channel.id for channel in light.channels])  # ['white', 'uv', 'rgb']
    light.set_level("uv", 0.5)
    light.set_color("rgb", (1.0, 0.5, 0.0))
    print(light.level("uv"))  # 0.5
    light.all_off()
```

The calls in the example:

- `channels` lists the channels, each with an `id` and a `kind` (`MONO` or `RGB`).
- `set_level(id, level)` sets a channel's level, and `level(id)` reads it.
- `set_color(id, (r, g, b))` sets an RGB channel's red, green and blue levels, and `color(id)` reads them.
- `all_off()` turns every channel off.

## Levels

`level(id)` and `color(id)` return `None` until you set the channel. After that they report the last value you set since `open()`, or the hardware's own reading if the driver can read it.
Opening a light may switch its channels off: the MISHA and XLC2 both do, and the simulated light starts with everything off. Reconnecting mid-session can therefore darken the lights, so set your levels again after `open()`. The hardware doc for each light says what its driver does.

## Lighting channels together

`concurrency` says whether the channels can be lit together. On an `INDEPENDENT` light,
each channel keeps its level. On an `EXCLUSIVE` light (MISHA), only one channel is lit at a
time: setting a channel above 0 turns the others off, and the getters report them as 0.
Setting an unlit channel to 0 changes nothing. Neither case raises an error, so check
`concurrency` before you plan a capture that lights two channels at once.

## Supported lights

| Light | Class | Hardware notes |
|---|---|---|
| MISHA LED panels, original set | [`MishaLight`](reference/lights.md#educelab.devices.lights.misha.MishaLight) | [MISHA](hardware/misha.md) |
| MISHA LED panels, VIS-NIR set | [`MishaVisNirLight`](reference/lights.md#educelab.devices.lights.misha.MishaVisNirLight) | [MISHA](hardware/misha.md#led-sets) |
| XLC2 light controller | [`XLC2`](reference/lights.md#educelab.devices.lights.xlc.XLC2) | [XLC2](hardware/xlc2.md) |
| Foldio360's halo | [`Foldio360.halo`](reference/stages.md#educelab.devices.stages.Foldio360.halo) | [Foldio360](hardware/foldio360/index.md) |

`MishaLight`, `MishaVisNirLight` and `XLC2` open by port or by `serial_number=`, and `el-devices discover` lists them.

To learn how devices open, close and share threads, read [Basics](basics.md). The [API reference](reference/lights.md) has every method.
