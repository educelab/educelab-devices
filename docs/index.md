# EduceLab Devices

`educelab-devices` is the Python API for EduceLab's imaging hardware: cameras, lights, turntables, gantries, USB hubs and label printers. Every hardware-interfacing project in the lab builds on it. It installs as `educelab.devices`.

Devices are organized by what they do (`educelab.devices.cameras`, `educelab.devices.lights`, ...), not by vendor. Every method blocks until it's done, with no framework underneath, so any application can use them: a script, a CLI, or a Qt app on worker threads.

Install it with every backend, then check what this machine still needs:

```bash
pip install "educelab-devices[all]"
el-devices setup check
```

To try the API without hardware, move a simulated stage:

```python
from educelab.devices.stages import SimulatedStage

with SimulatedStage() as stage:
    stage.move_to({"x": 100.0, "y": 50.0})
    print(stage.position())  # {'x': 100.0, 'y': 50.0, 'theta': 0.0}
```

## Where to go

- **[Get started](get-started/index.md):** a ten-minute tutorial with simulated devices, then the basics every device shares.
- **[Setup](setup/index.md):** get a machine ready for each backend, on macOS, Fedora, Ubuntu or Windows. Start here on a new rig.
- **[Cameras](cameras/index.md), [Lights](lights.md), [Stages](stages.md), [Hubs](hubs.md), [Printers](printers.md):** using each kind of device, from a first example to the details.
- **[Hardware](hardware/README.md):** everything the lab knows about each model, by category: protocols, timings, quirks and what went wrong.
- **[Developers](developers/index.md):** simulated devices, writing a driver, and the ADRs behind the design.
- **[API reference](reference/index.md):** every public class and function, from the docstrings.

The source is on [GitHub](https://github.com/educelab/educelab-devices) under AGPL-3.0-or-later.
