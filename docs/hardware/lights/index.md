# Lights

Notes on the lab's lights: what each model does, what we've measured, and what to check first. To use a light from Python, see [Lights](../../lights.md).

Start with the page for your model. [MISHA](../misha.md) panels need a 9 V supply and, on Linux and Windows, some machine setup. The [XLC2](../xlc2.md) needs a unit ID before you can tell two boards apart.

| Model | Class | Notes |
|---|---|---|
| MISHA LED panels, original set | [`MishaLight`](../../reference/lights.md#educelab.devices.lights.misha.MishaLight) | [MISHA](../misha.md) |
| MISHA LED panels, VIS-NIR set | [`MishaVisNirLight`](../../reference/lights.md#educelab.devices.lights.misha.MishaVisNirLight) | [MISHA](../misha.md#led-sets) |
| XLC2 light controller | [`XLC2`](../../reference/lights.md#educelab.devices.lights.xlc.XLC2) | [XLC2](../xlc2.md) |
| Foldio360's halo | [`Foldio360.halo`](../../reference/stages.md#educelab.devices.stages.Foldio360.halo) | [Foldio360](../foldio360/index.md), with the turntable |
