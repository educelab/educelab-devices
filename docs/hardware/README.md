# Hardware

This section holds everything the lab knows about each piece of hardware: protocols, timings, quirks, firmware versions, and what went wrong. Read it when a device misbehaves, or before changing its driver. Each model's page lists the dated runs behind it under Hardware runs.

To use a device, start with its page instead: [Cameras](../cameras/index.md), [Lights](../lights.md), [Stages](../stages.md), [Hubs](../hubs.md) or [Printers](../printers.md).

## Find your device

Pick the category by what the device does. Each category page lists its models.

- [Cameras](cameras/index.md): take images. Spinnaker cameras, USB3 Vision cameras, the IDS U3-36P0XCP and gphoto2 cameras.
- [Lights](lights/index.md): light the object. MISHA LED panels, the XLC2 and the Foldio360's halo.
- [Stages](stages/index.md): move the object or camera. The Foldio360 turntable and the X-Carve gantry.
- [Hubs](hubs/index.md): switch power to USB ports. The Acroname USBHub3p.
- [Printers](printers/index.md): print labels. The Brother PT-1950/1960.

Adding a new model? See [Writing hardware notes](../developers/hardware-notes.md).

## How sure we are

The notes mark every fact that isn't obvious with how the lab knows it:

- **verified**: seen on real hardware. The note says when, and on which firmware where it matters, and links to the evidence file that records the unit and setup.
- **assumed**: believed but not tested: from vendor docs, another project's code, or a related measurement. The note says where it came from.
- **unknown**: an open question that matters to a driver.

Treat **assumed** and **unknown** behavior as hazards: it may be wrong. [Writing hardware notes](../developers/hardware-notes.md) has the rules for adding to the notes.
