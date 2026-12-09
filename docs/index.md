# EduceLab Devices

`educelab-devices` is the Python API for EduceLab's imaging hardware: cameras, lights, turntables, gantries, USB hubs and label printers. Every hardware-interfacing project in the lab builds on it. It installs as `educelab.devices`.

Devices are organized by what they do (`educelab.devices.cameras`, `educelab.devices.lights`, ...), not by vendor. Every method blocks until it finishes, and there is no framework underneath. Any application can use the devices: a script, a CLI, or a Qt app that calls them from worker threads.

On a machine with hardware, follow [Setup](setup/index.md) first: most backends need system libraries or permissions as well as the package. Then install the backends you need and check what the machine still lacks:

```bash
pip install "educelab-devices[all]"
el-devices setup check
```

No hardware yet? [Get started](get-started/index.md) runs the same code against simulated devices.

## Where to go

- **Setting up a rig:** start with [Setup](setup/index.md), which gets a machine ready for each backend on macOS, Fedora, Ubuntu or Windows.
- **New to the library:** start with [Get started](get-started/index.md), a tutorial with simulated devices, then read [Basics](basics.md) for what every device shares.
- **[Cameras](cameras/index.md), [Lights](lights.md), [Stages](stages.md), [Hubs](hubs.md), [Printers](printers.md):** using each kind of device, from a first example to the details.
- **[Hardware](hardware/README.md):** what the lab knows about each model, by category: protocols, timings, quirks and what went wrong.
- **[Developers](developers/index.md):** simulated devices, writing a driver, and the ADRs behind the design.
- **[API reference](reference/index.md):** every public class and function, from the docstrings.

The source is on [GitHub](https://github.com/educelab/educelab-devices) under AGPL-3.0-or-later.
