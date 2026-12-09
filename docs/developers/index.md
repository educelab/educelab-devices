# Developers

This section is for people changing educelab-devices, or building on it without hardware. Read the pages in this order:

1. [Simulated devices](simulated.md): stand-ins for every kind of device, for writing and testing code away from a rig.
2. [Writing a driver](drivers.md): adding support for new hardware.
3. [Writing hardware notes](hardware-notes.md): recording what's known about a model. A driver isn't finished until its notes are.

The design decisions behind the API, and why each was made, are in the [ADRs](../adr/README.md). The source, issues and contribution history are on [GitHub](https://github.com/educelab/educelab-devices).

## The docs are part of the contract

Consumers depend on the behavior that [Basics](../basics.md) and the device pages ([Cameras](../cameras/index.md), [Lights](../lights.md), [Stages](../stages.md), [Hubs](../hubs.md), [Printers](../printers.md)) describe, so those pages are part of the package's contract. If you change a role or the `Device` base in a way a caller could notice (a new method, a changed default, a different exception), update them in the same change.
