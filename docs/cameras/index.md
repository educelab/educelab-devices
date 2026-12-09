# Cameras

A camera takes pictures, in one of two ways:

- A **frame camera** (`FrameCamera`) returns each picture as a numpy array. The machine-vision cameras work this way, through Spinnaker, Aravis or a vendor's GenTL producer.
- A **file camera** (`FileCamera`) returns the files the camera wrote, exactly as it wrote them. DSLRs and mirrorless cameras work this way, through gphoto2.

Both are `Camera`s, with the same settings and the same [live preview](preview.md). Where the library can drive a lens's focus, that's a separate [focus drive](focus.md).

## Take a picture

```python
from educelab.devices.cameras import SimulatedCamera

with SimulatedCamera() as camera:
    camera.set_setting("exposure_time", 0.01)  # seconds
    frame = camera.capture_frame()

print(frame.pixels.shape, frame.pixel_format)  # (480, 640) Mono8
```

`frame.pixels` is the image, `frame.timestamp` when it was exposed, and `frame.metadata` what it was taken with. [Frames](frames.md) says how to read them.

A file camera returns files instead. `save()` writes one into a folder that already exists, keeping the camera's file extension, and refuses to overwrite a file unless you pass `overwrite=True`:

```python
from educelab.devices.cameras import SimulatedFileCamera

with SimulatedFileCamera() as camera:
    for file in camera.capture_files():
        print(file.save("captures", "shot-001"))  # captures/shot-001.pgm
```

## Open a real camera

Each backend has its own class ([Supported cameras](#supported-cameras)). Install its SDK first ([Setup](../setup/index.md)), then find the camera and open it by serial number:

```python
from educelab.devices.cameras import AravisCamera

for info in AravisCamera.discover():
    print(info.serial_number, info.model)

with AravisCamera("<serial number>") as camera:
    frame = camera.capture_frame()
```

`el-devices discover` lists the cameras every installed backend can see.

## Settings

`camera.settings()` lists a camera's settings, `camera.setting(name)` reads one, and `camera.set_setting(name, value)` writes one. Each is a `Setting` that says what it accepts ([Settings](../basics.md#settings)).

Canonical camera settings (`exposure_time` in
seconds, `gain` in dB, `iso`, `aperture` as an f-number, `pixel_format`) mean the same thing
on every camera. Frame cameras also report their size in pixels through read-only canonical
settings: `width` and `height` for the frames a capture will return, so they're known before
the first capture, and `sensor_width` and `sensor_height` for the whole sensor, which can be
larger. Other settings use the camera's own names. Gain and ISO are both canonical but are
not interchangeable: converting between them needs a camera's base ISO, so each camera
exposes whichever it has natively. Features only one camera has so far, such as binning or
a DSLR's image size, also use native names.
A driver may instead give a device-specific feature a descriptive name and unit, if its
hardware doc maps the name to the native node and gives the conversion.

## Supported cameras

| Camera | Class | Hardware notes |
|---|---|---|
| FLIR (Teledyne) cameras, through the Spinnaker SDK | [`SpinnakerCamera`](../reference/cameras.md#educelab.devices.cameras.spinnaker.SpinnakerCamera) | [Spinnaker cameras](../hardware/spinnaker.md) |
| Any USB3 Vision camera, through Aravis | [`AravisCamera`](../reference/cameras.md#educelab.devices.cameras.AravisCamera) | [USB3 Vision](../hardware/usb3-vision.md) |
| GenICam cameras, through a vendor's GenTL producer | [`GenTLCamera`](../reference/cameras.md#educelab.devices.cameras.GenTLCamera) | [USB3 Vision](../hardware/usb3-vision.md) |
| DSLRs and mirrorless cameras, through gphoto2 | [`GPhoto2Camera`](../reference/cameras.md#educelab.devices.cameras.gphoto2.GPhoto2Camera) | [gphoto2 cameras](../hardware/gphoto2-cameras.md) |

The first three are [GenICam cameras](genicam.md), which share most of their behavior. Each model the lab has is in the [hardware notes](../hardware/cameras/index.md), and the [API reference](../reference/cameras.md) has every method.

## More about cameras

- [Frames](frames.md): pixel values, black level, color layouts and timestamps.
- [Exposure](exposure.md): what a GenICam camera promises about its exposure.
- [Live preview](preview.md): framing and focusing, and building a preview into an application.
- [Focus](focus.md): driving a lens's focus.
- [Several cameras](multi-camera.md): sharing a USB link and shooting together.
- [GenICam cameras](genicam.md): what the Spinnaker, Aravis and GenTL drivers have in common, and what to do when a stream stalls.
