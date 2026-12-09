# Get started

This tutorial needs no hardware and takes about ten minutes. You'll install the package, then use simulated devices the way you would use real ones on a rig: take a picture, turn on a light, and turn a stage.

You need Python 3.11 or newer.

## 1. Install the package

Make a virtual environment and install `educelab-devices`. Simulated devices need no extras:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install educelab-devices
```

Check the install:

```bash
el-devices simulate
```

Each simulated device reports what it did. The last line is the printer's `printed 2 images`.

## 2. Take a picture

```python
from educelab.devices.cameras import SimulatedCamera

with SimulatedCamera() as camera:
    camera.set_setting("exposure_time", 0.01)  # seconds
    frame = camera.capture_frame()

print(frame.pixels.shape, frame.pixel_format)  # (480, 640) Mono8
```

The `with` block opens the camera and closes it at the end, even if something fails. `capture_frame()` waits for the picture and returns a frame. The image is a numpy array in `frame.pixels`.

## 3. Light it and turn it

A small scan: light the scene, turn the stage a quarter turn at a time, and take a picture at each stop.

```python
from educelab.devices.cameras import SimulatedCamera
from educelab.devices.lights import SimulatedLight
from educelab.devices.stages import SimulatedStage

with SimulatedCamera() as camera, SimulatedLight() as light, SimulatedStage() as stage:
    camera.set_setting("exposure_time", 0.05)
    light.set_level("white", 1.0)  # full brightness
    frames = []
    for angle in (0, 90, 180, 270):
        stage.move_to({"theta": angle})  # returns once the stage arrives
        frames.append(camera.capture_frame())
    light.all_off()

print(len(frames))  # 4
```

Every call waits until the device has finished, so the code reads in the order things happen. Simulated devices take real time, like the hardware: a move lasts as long as the stage needs, and a capture as long as its exposure.

## 4. Use your own hardware

To run the same code on a rig, replace each simulated device with its driver, such as `AravisCamera("<serial number>")` for the camera:

1. Set up the machine for your devices: [Setup](../setup/index.md).
2. Find the driver for each device on its page: [Cameras](../cameras/index.md), [Lights](../lights.md), [Stages](../stages.md), [Hubs](../hubs.md), [Printers](../printers.md).

## Next steps

Read [Basics](../basics.md). It covers what every device does when it opens and closes, how calls block and share threads, and what each error means.
