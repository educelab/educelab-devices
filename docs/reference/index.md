# API reference

Every public class and function, generated from the docstrings. Each page covers one kind of device: its role (the abstract class every driver of that kind implements), its simulated device, and its drivers.

- [Devices and errors](devices.md): the `Device` base, `DeviceInfo`, events, and the error classes every driver raises.
- [Cameras](cameras.md): frame cameras, file cameras, focus drives, settings and preview.
- [Lights](lights.md): channels, levels, and the MISHA and XLC2 drivers.
- [Stages](stages.md): axes and motion, and the Foldio360 and X-Carve drivers.
- [Hubs](hubs.md): USB hub port power, and the Acroname driver.
- [Printers](printers.md): label printing, and the Brother PT-1950/1960 driver.

How devices behave across all of these (opening, threading, events, errors) is in the [guide](../guide.md).
