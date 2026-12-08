# Product Definition

## educelab-devices

Python APIs for EduceLab's imaging hardware (cameras, lights, stages, USB hubs, label printers), installed as `educelab.devices`. This package is the basis for every hardware-interfacing project in the lab.

## Problem

Device code has been written separately in each project, coupled to that project's framework: Qt signals and `QThread`s in `pgs-scan` (`dev`), tkinter and daemon threads in the spectral prototype (`pgs-scan` `spectral-processing-module`). The copies drift, each carries its own bugs (`pgs-scan` #71, #83, #84, #90), and what the lab has learned about the hardware is scattered across docstrings, chat history, and side repositories.

## Users

- **Primary:** lab developers building acquisition applications. `pgs-scan` is the first consumer; future rigs follow.
- **Secondary:** operators at a rig who need to check that a device is alive, using the `el-devices` CLI.

## Key goals

1. One blocking, framework-free API per hardware type that any consumer can wrap (ADR 0001).
2. Port the spectral devices first (MISHA lights, Foldio360 turntable and halo, gphoto2 DSLR with focus drive), then the `pgs-scan` `dev` devices (XLC lights, X-Carve, Spinnaker), then the Acroname USB hub.
3. Simulated devices and a shared contract test suite, so consumers develop without hardware and simulations can't drift from real drivers.
4. Hardware reference docs that record everything known about each device, published with the API docs on GitHub Pages.
5. `pgs-scan` migrated onto the package as its first full consumer.

## Roadmap

Planned tracks, in order. All are registered in [tracks.md](./tracks.md).

| # | Track | Notes |
|---|-------|-------|
| 1 | Foundation | `Device` base, role ABCs (Camera, Light, Stage, Hub, Focus drive), errors, discovery types, contract suite, simulated devices, `el-devices` skeleton, mypy/coverage wiring |
| 2 | MISHA lights | Serial driver; firmware moved in from `usb-dslr-capture-demo/misha/MISHA` |
| 3 | Foldio360 | Stage + halo light; client, protocol docs, and tests moved in from `~/source/foldio360`, which is then archived |
| 4 | gphoto2 camera | Camera files, settings, live view, keep-alive, recovery, focus drive (Nikon Z7 II first; Canon later) |
| 5 | XLC lights and X-Carve | Serial drivers from `pgs-scan` `dev`; XLC2 firmware moved in and updated to 2.0.0; fixes #67, #71 and #84. XLC1 dropped, as its units are retired |
| 6 | Spinnaker camera | `SpinnakerSystem` + per-camera driver; fixes #83 and #90 |
| 7 | Acroname hub | `brainstem`-based Hub |
| 8 | USB3 Vision camera | Shared GenICam core from the Spinnaker driver; Aravis (Linux/macOS) and GenTL (Windows) backends; IDS U3-36P0XCP-M-GL first |
| 9 | Docs site and machine setup | Setup guides per OS, shipped udev/usbfs files, `el-devices setup check`; MkDocs Material + mkdocstrings on GitHub Pages. After USB3 Vision |
| 10 | gphoto2 single-setting reads | `setting()`/`set_setting()` read one widget instead of the whole config tree (2.6–2.8 s on the Z7 II); reported from pgs-scan |
| 11 | Camera preview mode | Explicit preview state with region and size (ADR 0007); hardware ROI/binning on GenICam, live-view zoom on gphoto2; hardware discovery first |
| 12 | GenICam deepening | Spinnaker fake onto the shared GenICam fake; per-setting read/write descriptors; public `GenICamCamera`. From the 2026-11-04 architecture review. Before preview mode's Phase 2 |
| 13 | CLI errors and missing SDKs | `MissingDependency`/`DependencyFailed` as `DeviceError`s; one-line messages; `cli.main` owns exit codes; terse `discover` |
| 14 | Lab board connection and GRBL link | Shared ADR 0004 open sequence for MISHA and XLC2; GRBL protocol out of the X-Carve stage; Stage base can lose homing |
| 15 | Second roles and stage helpers | One open rule for the halo and the focus drive; typed Foldio transport; Axis offset and clamp helpers |
| 16 | XLC2 unit ID and probing | EEPROM unit ID in the 2.1.0 handshake; `discover()` by bridge VID:PID; `XLC2.probe()`; exclusive serial open. From issue #37, for `pgs-scan` per-rig device lists. Before track 14 |
| 17 | Camera lens information | Focal length and lens info on the `Camera` base, `None` when the camera can't report it. Stub from issue #40; design questions settled at start |
| 18 | Color GenICam cameras | Every format a color camera offers (Bayer, RGB8, 12-bit packed, YCbCr 4:4:4 and 4:2:2), `color_filter` in frame metadata, white balance settings; CM3-U3-31S4C first |
| 19 | Printers and the Brother PT-1950/1960 | A `Printer` role that prints images (layout stays in consumers) and reports the loaded media; PT-1950/1960 driver over pyusb (`[usb]`), macOS and Linux; batches; printer onboarding checklist |
| 20 | On-camera processing, black level and chunk data | `black_level` in frame metadata, read from the camera or frame where possible (per-model handling decided at onboarding); a color camera's processing as settings; per-frame exposure from chunk data. Issues #42, #56, #53; probe first |
| 21 | MISHA VIS-NIR panels | Second LED set on the MISHA board (1040 nm pair, 5000 K white working light); one firmware with LED sets chosen at build time, `MishaVisNirLight`, `MISHA_VISNIR_` USB names; ADR 0011 |

## Out of scope

- Qt (or any framework) wrappers; these stay in consumers until two consumers need the same one.
- Rigs, capture sequencing, and workflow-level recovery; these belong to consumers.
- Persisting anything (addresses, origins, settings).
- Decoding raw camera files.
