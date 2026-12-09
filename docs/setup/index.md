# Setting up a machine

Most backends need more than `pip install`: vendor SDKs, system libraries, udev rules or OS permissions. When one of those is missing, there's often no error. The camera, hub or turntable doesn't appear in the list.

1. **Follow your platform's page** from the top. It installs the package with the [extras](#extras) for your devices.

    - [macOS (Apple Silicon)](macos.md)
    - [Fedora (x86_64 and Asahi arm64)](fedora.md)
    - [Ubuntu LTS](ubuntu.md)
    - [Windows 10/11](windows.md)
2. **Run `el-devices setup check`.** It lists each backend's state, then what each one that needs attention is missing, with a link to the steps that fix it. It never opens a device. Output is colored on a terminal; set `NO_COLOR` or pass `--color never` to turn that off.

On another Linux distribution, follow the Fedora or Ubuntu page, whichever is closer. Arch uses the `uucp` group for serial ports where these pages say `dialout`. `el-devices setup check` works anywhere.

## What every machine needs

Before step 1, make sure of these.

- **Python 3.11 or newer** in a virtual environment: `python3 -m venv .venv`.
- **USB 3 ports and cables for cameras.** A camera on a USB 2 link logs a warning when it opens. The IDS camera gets no frames at all over USB 2 ([details](../hardware/ids-u3-36p0xcp.md#transport)).
- **One program per device.** Close SpinView, IDS peak Cockpit, Image Capture, pgs-scan or another `el-devices` before running.

## Extras

| Extra | Backend | Devices |
|---|---|---|
| `serial` | serial | MISHA LED panels, XLC2 lights, X-Carve gantry |
| `foldio360` | Bluetooth | Foldio360 turntable |
| `gphoto2` | gphoto2 | DSLRs and mirrorless cameras (Nikon Z7 II) |
| `acroname` | BrainStem | Acroname USBHub3p |
| `gentl` | GenTL | USB3 Vision cameras, through a vendor's GenTL producer |
| `usb` | pyusb | Brother PT-1950/1960 label printer |
| `viewer` | OpenCV | `el-devices preview`, a development viewer |
| `all` | all of the above except `viewer` | |

```bash
pip install "educelab-devices[all]"
```

Spinnaker (PySpin) and Aravis (PyGObject) have no extra: you install them by hand, as each platform page describes.

## Backends by platform

Each cell gives the Python versions the backend supports there, then the date it last worked on a lab machine. *Unchecked* means it should work but no lab machine has run it yet. A cell links to the install steps on that platform's page.

| Backend | macOS arm64 | Fedora | Ubuntu LTS | Windows 10/11 |
|---|---|---|---|---|
| Spinnaker | [Python 3.12. 2026-11-19](macos.md#spinnaker) | [Unchecked: Teledyne packages it for Ubuntu only. Use Aravis.](fedora.md#spinnaker) | [Python 3.12. Unchecked](ubuntu.md#spinnaker) | [Python 3.12, Windows 11. 2026-11-09](windows.md#spinnaker) |
| Aravis | [3.11+. 2026-12-08](macos.md#aravis) | [3.11+. 2026-12-04 (Asahi)](fedora.md#aravis) | [3.11+. Unchecked](ubuntu.md#aravis) | Not supported: MSYS2 only |
| GenTL | [3.11–3.14, FLIR cameras only. 2026-11-09](macos.md#gentl) | [3.11–3.14. 2026-10-22 (Asahi, IDS)](fedora.md#gentl) | [3.11–3.14. Unchecked](ubuntu.md#gentl) | [3.11–3.14. 2026-11-11](windows.md#gentl) |
| gphoto2 | [3.11+. 2026-11-10](macos.md#gphoto2) | [3.11+. 2026-10-20 (Linux arm64; distribution not recorded)](fedora.md#gphoto2) | [3.11+. Unchecked](ubuntu.md#gphoto2) | Not supported: no libgphoto2 |
| Acroname | [3.11+. 2026-10-16](macos.md#acroname) | [3.11+. 2026-10-23 (listing only)](fedora.md#acroname) | [3.11+. Unchecked](ubuntu.md#acroname) | [3.11+. Unchecked](windows.md#acroname) |
| Serial | [3.11+. 2026-11-19](macos.md#serial) | [3.11+. 2026-11-23 (MISHA; distribution not recorded)](fedora.md#serial) | [3.11+. Unchecked](ubuntu.md#serial) | [3.11+. 2026-11-23 (MISHA, XLC2)](windows.md#serial) |
| Foldio360 | [3.11+. 2026-10-16](macos.md#foldio360) | [3.11+. Unchecked](fedora.md#foldio360) | [3.11+. Unchecked](ubuntu.md#foldio360) | [3.11+. Unchecked](windows.md#foldio360) |
| PT-1950/1960 | [3.11+. 2026-12-07](macos.md#ptouch) | [3.11+. 2026-12-07](fedora.md#ptouch) | [3.11+. Unchecked](ubuntu.md#ptouch) | Not supported yet ([#60](https://github.com/educelab/educelab-devices/issues/60)) |
| Viewer | [3.11+](macos.md#viewer) | [3.11+](fedora.md#viewer) | [3.11+](ubuntu.md#viewer) | [3.11+](windows.md#viewer) |

- **Spinnaker:** Python 3.12 only, because PySpin ships wheels for 3.10 and 3.12 and the package needs 3.11 or newer. A machine that runs Spinnaker with another backend uses 3.12 for both.
- **GenTL:** Python 3.11–3.14, because genicam has no wheels beyond 3.14.
- **Dates:** each date is the last time the backend worked on a lab machine of that platform, from the [hardware docs](../hardware/README.md). No page has been followed end to end on a new machine yet. Each page's banner links the issue that tracks its first full run.

To check an install without hardware, run `el-devices simulate`. To list what the installed backends can find, run `el-devices discover`.

Once a backend passes the check, see the [hardware docs](../hardware/README.md) for notes on each device.
