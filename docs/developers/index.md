# Developers

For people changing educelab-devices, or building on it without hardware.

- [Simulated devices](simulated.md): stand-ins for every kind of device, for writing and testing code away from a rig.
- [Writing a driver](drivers.md): adding support for new hardware.
- [Writing hardware notes](hardware-notes.md): recording what's known about a model.
- [ADRs](../adr/README.md): the design decisions behind the API, and why each was made.

The source, issues and contribution history are on [GitHub](https://github.com/educelab/educelab-devices).

## The docs are part of the contract

Consumers depend on the behavior that [Basics](../basics.md) and the device pages ([Cameras](../cameras/index.md), [Lights](../lights.md), [Stages](../stages.md), [Hubs](../hubs.md), [Printers](../printers.md)) describe, so those pages are part of the package's contract. Change a role or the `Device` base in a way a caller could notice (a new method, a changed default, a different exception) and update them in the same change.
