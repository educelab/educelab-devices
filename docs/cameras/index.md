# Cameras

The camera API takes a picture and hands it back, whatever the hardware. A camera does this in one of two ways:

- A **frame camera** (`FrameCamera`) returns each picture as a numpy array. The machine-vision cameras work this way, through Spinnaker, Aravis or a vendor's GenTL producer.
- A **file camera** (`FileCamera`) returns the files the camera wrote, exactly as it wrote them. DSLRs and mirrorless cameras work this way, through gphoto2.

Both are `Camera`s. They share one set of settings and one [live preview](preview.md). Where the library can drive a lens's focus, that's a separate [focus drive](focus.md).

## Take a picture

```python
from educelab.devices.cameras import SimulatedCamera

with SimulatedCamera() as camera:
    camera.set_setting("exposure_time", 0.01)  # seconds
    frame = camera.capture_frame()

print(frame.pixels.shape, frame.pixel_format)  # (480, 640) Mono8
```

`frame.pixels` is the image, `frame.timestamp` is when it was exposed, and `frame.metadata` is what it was taken with. [Frames](frames.md) explains how to read them.

A file camera returns files instead. `save()` writes one into a folder that already exists and keeps the camera's file extension. It refuses to overwrite a file unless you pass `overwrite=True`:

```python
from educelab.devices.cameras import SimulatedFileCamera

with SimulatedFileCamera() as camera:
    for file in camera.capture_files():
        print(file.save("captures", "shot-001"))  # captures/shot-001.pgm
```

## Open a real camera

Each backend has its own class ([Supported cameras](#supported-cameras)). Install its SDK first ([Setup](../setup/index.md)). Then find the camera and open it by serial number:

```python
from educelab.devices.cameras import AravisCamera

for info in AravisCamera.discover():
    print(info.serial_number, info.model)

with AravisCamera("<serial number>") as camera:
    frame = camera.capture_frame()
```

`el-devices discover` lists the cameras that every installed backend can see.

## Settings

`camera.settings()` lists a camera's settings, `camera.setting(name)` reads one, and `camera.set_setting(name, value)` writes one. Each is a `Setting` that says what it accepts ([Settings](../basics.md#settings)).

Canonical settings mean the same thing on every camera:

- `exposure_time` in seconds
- `gain` in dB
- `iso`
- `aperture` as an f-number
- `pixel_format`

Gain and ISO are both canonical but not interchangeable: converting between them needs a camera's base ISO, so each camera offers whichever it has natively.

Frame cameras also report their size in pixels through read-only canonical settings. `width` and `height` give the size of the frames a capture will return, known before the first capture. `sensor_width` and `sensor_height` give the whole sensor, which can be larger.

Other settings use the camera's own names. This covers features that only one camera has so far, such as binning or a DSLR's image size. A driver may instead give a device-specific feature a descriptive name and unit, if its hardware doc maps the name to the native node and gives the conversion.

## Next steps

- [Frames](frames.md): pixel values, black level, color layouts and timestamps.
- [Live preview](preview.md): framing and focusing, and building a preview into an application.
- [Focus](focus.md): driving a lens's focus.
- [GenICam cameras](genicam.md): what the Spinnaker, Aravis and GenTL drivers have in common, and what to do when a stream stalls.
- [Exposure](exposure.md): what a GenICam camera promises about its exposure.
- [Several cameras](multi-camera.md): sharing a USB link and shooting together.

## Supported cameras

| Camera | Class | Hardware notes |
|---|---|---|
| FLIR (Teledyne) cameras, through the Spinnaker SDK | [`SpinnakerCamera`](../reference/cameras.md#educelab.devices.cameras.spinnaker.SpinnakerCamera) | [Spinnaker cameras](../hardware/spinnaker.md) |
| Any USB3 Vision camera, through Aravis | [`AravisCamera`](../reference/cameras.md#educelab.devices.cameras.AravisCamera) | [USB3 Vision](../hardware/usb3-vision.md) |
| GenICam cameras, through a vendor's GenTL producer | [`GenTLCamera`](../reference/cameras.md#educelab.devices.cameras.GenTLCamera) | [USB3 Vision](../hardware/usb3-vision.md) |
| DSLRs and mirrorless cameras, through gphoto2 | [`GPhoto2Camera`](../reference/cameras.md#educelab.devices.cameras.gphoto2.GPhoto2Camera) | [gphoto2 cameras](../hardware/gphoto2-cameras.md) |

The first three are [GenICam cameras](genicam.md), which share most of their behavior. The [hardware notes](../hardware/cameras/index.md) cover each model the lab has, and the [API reference](../reference/cameras.md) lists every method.
