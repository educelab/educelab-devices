# Hardware

Everything the lab knows about each piece of hardware: protocols, timings, quirks, firmware versions, and what went wrong. Read these when a device misbehaves, or before changing its driver. To use a device, start with its page under [Cameras](../cameras/index.md), [Lights](../lights.md), [Stages](../stages.md), [Hubs](../hubs.md) or [Printers](../printers.md).

- [Cameras](cameras/index.md): Spinnaker cameras, USB3 Vision cameras, the IDS U3-36P0XCP and gphoto2 cameras.
- [Lights](lights/index.md): MISHA LED panels, the XLC2 and the Foldio360's halo.
- [Stages](stages/index.md): the Foldio360 turntable and the X-Carve gantry.
- [Hubs](hubs/index.md): the Acroname USBHub3p.
- [Printers](printers/index.md): the Brother PT-1950/1960.

## How sure we are

The notes mark every fact that isn't obvious:

- **verified**: seen on real hardware. The note says on which unit or firmware, and when.
- **assumed**: believed but not tested: from vendor docs, another project's code, or a related measurement. The note says where it came from.
- **unknown**: an open question that matters to a driver.

Treat **assumed** and **unknown** behavior as hazards. [Writing hardware notes](../developers/hardware-notes.md) has the rules for adding to them.
