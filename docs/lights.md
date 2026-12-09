# Lights

A light has one or more channels, such as white, UV or an RGB group. Each channel is set to a level from 0.0 (off) to 1.0 (full), and an RGB channel also takes a color.

```python
from educelab.devices.lights import SimulatedLight

with SimulatedLight() as light:
    print([channel.id for channel in light.channels])  # ['white', 'uv', 'rgb']
    light.set_level("uv", 0.5)
    light.set_color("rgb", (1.0, 0.5, 0.0))
    print(light.level("uv"))  # 0.5
    light.all_off()
```

- `channels` lists the channels, each with an `id` and a `kind` (`MONO` or `RGB`).
- `set_level(id, level)` sets a channel's level, and `level(id)` reads it.
- `set_color(id, (r, g, b))` sets an RGB channel's red, green and blue levels, and `color(id)` reads them.
- `all_off()` turns every channel off.

## Levels

`level(id)` and `color(id)` report the hardware's levels when the driver can read them.
Otherwise they report the last value set since `open()`, or `None` if nothing has been set.
`open()` doesn't change the lights, so reconnecting mid-session leaves them as they were.

## Lighting channels together

`concurrency` says whether the channels can be lit together. On an `INDEPENDENT` light
each channel keeps its level. On an `EXCLUSIVE` light (MISHA) only one channel is lit at a
time: setting a channel above 0 turns the others off, and the getters report them as 0.
Setting an unlit channel to 0 changes nothing. Nothing raises either way, so check
`concurrency` before planning a capture that lights two channels at once.

## The lab's lights

| Light | Class | Hardware notes |
|---|---|---|
| MISHA LED panels | [`MishaLight`](reference/lights.md#educelab.devices.lights.misha.MishaLight), from `educelab.devices.lights.misha` | [MISHA](hardware/misha.md) |
| XLC2 light controller | [`XLC2`](reference/lights.md#educelab.devices.lights.xlc.XLC2), from `educelab.devices.lights.xlc` | [XLC2](hardware/xlc2.md) |
| Foldio360's halo | [`Foldio360.halo`](reference/stages.md#educelab.devices.stages.Foldio360.halo), the turntable's light | [Foldio360](hardware/foldio360.md) |

Both serial lights open by port or by `serial_number=`, and `el-devices discover` lists them. The [API reference](reference/lights.md) has every method.
