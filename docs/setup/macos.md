# macOS (Apple Silicon)

!!! warning "Not yet verified"
    Nobody has followed this page end to end on a fresh machine yet. It's written from the lab's runs on this platform and vendor documentation, so a step may be missing or wrong. If one fails, say so on [#71](https://github.com/educelab/educelab-devices/issues/71).

This page is for Apple Silicon Macs. Intel Macs aren't supported: Spinnaker 4 and genicam have no Intel builds.

## Before you start {#before-you-start}

1. Install [Homebrew](https://brew.sh) at its default prefix, `/opt/homebrew`. The Spinnaker SDK finds its libraries there by absolute path.
2. Choose a Python:
    - **3.12** if the machine will use Spinnaker, since PySpin has wheels for 3.12 only;
    - otherwise **3.11–3.14**.

    ```bash
    brew install python@3.12
    ```
3. Make a virtual environment and install the package with the extras you need ([extras](index.md#extras)):
    ```bash
    python3.12 -m venv .venv
    source .venv/bin/activate
    pip install "educelab-devices[all]"
    ```
4. Follow the sections below for your devices, then run:
    ```bash
    el-devices setup check
    ```

macOS needs no udev rules and no USB permission step: every backend opens its devices as an ordinary user.

## Spinnaker {#spinnaker}

Devices: FLIR (Teledyne) cameras, such as the CM3-U3-50S5M and CM3-U3-31S4C. See [spinnaker.md](../hardware/spinnaker.md).

### Install

1. Install the libraries the SDK links to:
    ```bash
    brew install ffmpeg@6 libomp libusb pkgconf
    ```
    - ffmpeg must be 6.x. `ffmpeg@6` needs no `brew link` and can sit beside a newer `ffmpeg`.
    - pkgconf may only be needed by the SDK installer (not yet confirmed).
2. Download the **Spinnaker SDK 4.4.0 or newer** for macOS (arm64) from Teledyne's site and install it.
    - macOS 13.2 and older are deprecated as of 4.4.0.
    - The download comes with the PySpin wheel for the same release.
3. Install the PySpin wheel from **the same SDK release** into the Python 3.12 environment:
    ```bash
    pip install ./spinnaker_python-4.4.0.*-cp312-cp312-macosx_*_arm64.whl
    ```

### Check

```bash
el-devices setup check --backend spinnaker
el-devices spinnaker --frames 0      # lists the cameras
el-devices spinnaker                 # 20 captures from each
```

Run `el-devices spinnaker --frames 0` twice in a row. If the second run says a camera is busy, the first didn't release the SDK.

### If something's missing {#spinnaker-problems}

| What you see | Cause | Fix |
|---|---|---|
| `ImportError` naming the installed and required SDK versions | SDK older than 4.4.0 | Install a newer SDK and its matching wheel |
| The first capture times out: `Failed waiting for EventData on NEW_BUFFER_DATA event ... [-1011]` | SpinView or pgs-scan holds the camera | Close it |
| A warning at open about the USB link, or `throughput_limit=80.0 is above 50.24` | The camera is on a USB 2 link | Use a USB 3 port and cable |

## Aravis {#aravis}

Devices: any USB3 Vision camera, including the IDS U3-36P0XCP, which has no other backend on macOS. See [usb3-vision.md](../hardware/usb3-vision.md).

### Install

1. Install Aravis 0.8 and the libraries PyGObject builds against:
    ```bash
    brew install aravis pkgconf cairo
    ```
    Homebrew's glib comes with it.
2. If `cc` isn't found, install the Xcode Command Line Tools: `xcode-select --install`.
3. Install pycairo first, **in its own pip command**, then PyGObject:
    ```bash
    pip install pycairo
    pip install PyGObject
    ```

No `GI_TYPELIB_PATH` is needed: Homebrew's GObject introspection already searches Homebrew's typelibs.

Two alternatives, neither the lab's usual route:

- With Homebrew's own Python (`python@3.14`), `brew install pygobject3` and make the venv with `--system-site-packages`. Nothing builds.
- Instead of `brew install pkgconf`, `pip install pkgconf` and set `PKG_CONFIG_PATH` to Homebrew's `lib/pkgconfig` folders.

### Check

```bash
el-devices setup check --backend aravis
el-devices genicam --backend aravis --frames 0
```

### If something's missing {#aravis-problems}

| What you see | Cause | Fix |
|---|---|---|
| `'py3cairo.h' file not found` while building PyGObject | pycairo wasn't installed first | `pip install pycairo`, then `pip install PyGObject` |
| `Did not find pkg-config` | No `pkg-config` | `brew install pkgconf` |
| `Namespace Aravis not available` | Aravis isn't installed, or lives outside Homebrew | `brew install aravis`; for a source build, set `GI_TYPELIB_PATH` to its `girepository-1.0` folder |

## GenTL {#gentl}

Devices: FLIR cameras, through the GenTL producer that comes with Spinnaker. IDS has no macOS producer, so use [Aravis](#aravis) for the IDS camera. See [usb3-vision.md](../hardware/usb3-vision.md).

### Install

1. `pip install "educelab-devices[gentl]"`. genicam has wheels for Python 3.11–3.14.
2. Install the Spinnaker SDK ([Spinnaker](#spinnaker), steps 1 and 2).
    - It puts its producer in `/usr/local/lib/spinnaker-gentl`.
    - It sets `GENICAM_GENTL64_PATH` to that folder.
    - Open a new terminal afterwards.

### Check

```bash
el-devices setup check --backend gentl
el-devices genicam --backend gentl --frames 0
```

### If something's missing {#gentl-problems}

| What you see | Cause | Fix |
|---|---|---|
| `no GenTL producer in GENICAM_GENTL64_PATH (not set)` | The terminal predates the SDK install, or the SDK isn't installed | Open a new terminal; or `export GENICAM_GENTL64_PATH=/usr/local/lib/spinnaker-gentl` |
| The IDS camera isn't listed | A vendor's producer opens only that vendor's cameras | Use Aravis for the IDS |

## gphoto2 {#gphoto2}

Devices: cameras libgphoto2 supports, such as the Nikon Z7 II. See [gphoto2-cameras.md](../hardware/gphoto2-cameras.md).

### Install

1. `pip install "educelab-devices[gphoto2]"`. The wheel includes libgphoto2.
2. **Every session**, before opening a camera:
    1. quit Image Capture and Photos;
    2. run `killall -9 ptpcamerad` **once**;
    3. open the camera straight away.

    macOS's `ptpcamerad` claims every camera that's plugged in. Killing it repeatedly can wedge the port.

### Check

```bash
el-devices setup check --backend gphoto2
el-devices dslr
```

### If something's missing {#gphoto2-problems}

| What you see | Cause | Fix |
|---|---|---|
| `-53` (`DeviceBusy`) on every open | `ptpcamerad` holds the camera | Step 2 above |
| Every claim blocks for about 25 s, then `-10` | Repeated kills wedged the port | Replug the camera |
| Focus moves fail with `-1` after about 3.7 s | Not in AF-S, or the lens has no focus motor | Set AF-S, with a motorised lens |

## Acroname {#acroname}

Devices: the Acroname USBHub3p. See [acroname-usbhub3p.md](../hardware/acroname-usbhub3p.md).

### Install

`pip install "educelab-devices[acroname]"`. Nothing else: the wheel includes the native library. The hub's upstream USB cable is enough; the separate control port isn't needed.

### Check

```bash
el-devices setup check --backend acroname
el-devices hub list
```

## Serial devices {#serial}

Devices: MISHA LED panels, XLC2 lights and the X-Carve's X-Controller. See [misha.md](../hardware/misha.md), [xlc2.md](../hardware/xlc2.md) and [xcarve-grbl.md](../hardware/xcarve-grbl.md).

### Install

1. `pip install "educelab-devices[serial]"`. macOS has drivers for all three USB-serial bridges, so nothing else is needed.
2. **MISHA:** a panel is found only once its bridge's USB serial number is set to a MISHA name. Name each new panel once, on any machine, as [misha.md](../hardware/misha.md) describes.
3. **XLC2:** give each board a unit ID once: `el-devices xlc --port <port> --set-id XLC2-01`.
4. The MISHA panel's 9 V supply must be on. The USB port appears without it, but nothing answers.

Opening a serial port resets the board behind it. Don't run tools that probe serial ports while a rig is homed.

### Check

```bash
el-devices setup check --backend misha --backend xlc --backend xcarve
el-devices discover
el-devices xcarve status    # no motion, but resets the controller
```

### If something's missing {#serial-problems}

| What you see | Cause | Fix |
|---|---|---|
| A MISHA panel isn't listed | Its bridge isn't named | Name it ([misha.md](../hardware/misha.md)) |
| `no MISHA answered` | The panel's 9 V supply is off | Turn it on |
| `Could not exclusively lock port ... [Errno 35]` | Another program has the port open | Close `screen`, `minicom` or the other program |

## Foldio360 {#foldio360}

Devices: the Foldio360 turntable, over Bluetooth LE. See [foldio360.md](../hardware/foldio360.md).

### Install

1. `pip install "educelab-devices[foldio360]"`.
2. Allow Bluetooth in System Settings > Privacy & Security > Bluetooth, for the app you run `el-devices` from (Terminal, or your IDE).
3. Close the Foldio phone app, or turn off the phone's Bluetooth. Only one host can hold the turntable.

Addresses on macOS are per-host UUIDs, not MAC addresses. Run `el-devices foldio scan` once on each Mac to learn the turntable's address there.

### Check

```bash
el-devices setup check --backend foldio360
el-devices foldio scan
```

### If something's missing {#foldio360-problems}

| What you see | Cause | Fix |
|---|---|---|
| `No BLE devices at all` | Bluetooth permission missing | Step 2 |
| Other devices are listed but no turntable | Another host or app holds it | Step 3 |

## Brother PT-1950/1960 {#ptouch}

Devices: the Brother PT-1950/1960 label printer. See [pt-1950.md](../hardware/pt-1950.md).

### Install

```bash
pip install "educelab-devices[usb]"
brew install libusb
```

The driver finds Homebrew's libusb itself.

### Check

```bash
el-devices setup check --backend ptouch
el-devices ptouch list
```

## Preview viewer {#viewer}

`el-devices preview` is a development viewer. It needs OpenCV, which isn't part of `[all]`:

```bash
pip install "educelab-devices[viewer]"
```

The `preview` command appears once OpenCV is installed.
