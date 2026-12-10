# Cameras

This section holds what the lab knows about each camera model it owns. To use cameras through the API, see [Cameras](../../cameras/index.md).

Find your camera in the table, then read its page before you rely on it. Each page says what is **verified**, **assumed** or **unknown** about the model ([what those mean](../README.md#how-sure-we-are)), and what to check first.

| Model | Class | Notes |
|---|---|---|
| FLIR (Teledyne) cameras: CM3-U3-50S5M, CM3-U3-31S4C | [`SpinnakerCamera`](../../reference/cameras.md#educelab.devices.cameras.spinnaker.SpinnakerCamera); also [`AravisCamera`](../../reference/cameras.md#educelab.devices.cameras.AravisCamera) and [`GenTLCamera`](../../reference/cameras.md#educelab.devices.cameras.GenTLCamera) | [Spinnaker cameras](../spinnaker.md) |
| USB3 Vision cameras, through Aravis or a GenTL producer | [`AravisCamera`](../../reference/cameras.md#educelab.devices.cameras.AravisCamera), [`GenTLCamera`](../../reference/cameras.md#educelab.devices.cameras.GenTLCamera) | [USB3 Vision](../usb3-vision.md) |
| IDS U3-36P0XCP-M-GL | [`AravisCamera`](../../reference/cameras.md#educelab.devices.cameras.AravisCamera), [`GenTLCamera`](../../reference/cameras.md#educelab.devices.cameras.GenTLCamera) | [IDS U3-36P0XCP](../ids-u3-36p0xcp.md) |
| Nikon Z7 II, and other cameras libgphoto2 supports | [`GPhoto2Camera`](../../reference/cameras.md#educelab.devices.cameras.gphoto2.GPhoto2Camera) | [gphoto2 cameras](../gphoto2-cameras.md) |

## Adding a new model

Before a rig relies on a new GenICam model, work through [Onboarding a GenICam camera](../onboarding/genicam-cameras.md). It lists what to measure and record for the model.
