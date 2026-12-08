# EduceLab Devices

`educelab-devices` is the Python API for EduceLab's imaging hardware: cameras, lights, turntables, gantries, USB hubs and label printers. Every hardware-interfacing project in the lab builds on it. It installs as `educelab.devices`.

Devices are organized by what they do (`educelab.devices.cameras`, `educelab.devices.lights`, ...), not by vendor. Their methods are plain and blocking, so any application can wrap them: a script, a CLI, or a Qt app on worker threads.

```bash
pip install "educelab-devices[all]"
el-devices setup check
```

```python
from educelab.devices.stages import SimulatedStage

with SimulatedStage() as stage:
    stage.move_to({"x": 100.0, "y": 50.0})
    print(stage.position())
```

## Where to go

- **[Setup](setup/index.md):** getting a machine ready for each backend, per platform. Start here on a new rig.
- **[Guide](guide.md):** how every device behaves: lifecycle, threading, errors, events, cameras, preview.
- **[Hardware](hardware/README.md):** everything the lab knows about each model: protocols, timings, quirks and what went wrong.
- **[Decisions](adr/0001-framework-free-blocking-device-apis.md):** the design decisions behind the API, as ADRs.
- **[API reference](reference/index.md):** every public class and function, from the docstrings.

The source is on [GitHub](https://github.com/educelab/educelab-devices) under AGPL-3.0-or-later.
