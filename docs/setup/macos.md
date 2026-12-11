# macOS (Apple Silicon)

!!! warning "Not yet verified"
    Nobody has followed this page end to end on a new machine yet, so a step may be missing or wrong. If a step fails for you, report it on [issue #71](https://github.com/educelab/educelab-devices/issues/71). The steps come from the lab's runs on this platform and vendor documentation.

This page is for Apple Silicon Macs. Intel Macs aren't supported: Spinnaker 4 and genicam have no Intel builds.

## Before you start {#before-you-start}

1. Install [Homebrew](https://brew.sh) in its default location, `/opt/homebrew`. The Spinnaker SDK looks for its libraries there and nowhere else.
2. Choose a Python version:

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

4. Follow the sections below for the devices you use.

## Machine prep {#machine-prep}

None. macOS needs no udev rules and no USB permission step: every backend opens its devices as an ordinary user.

## Spinnaker {#spinnaker}

Devices: FLIR (Teledyne) cameras, such as the CM3-U3-50S5M and CM3-U3-31S4C. Hardware notes: [Spinnaker cameras](../hardware/spinnaker.md).

### Install

1. Install the libraries the SDK links to:

    ```bash
    brew install ffmpeg@6 libomp libusb pkgconf
    ```

    - ffmpeg must be 6.x. `ffmpeg@6` needs no `brew link` and can sit beside a newer `ffmpeg`.
    - pkgconf may be needed only by the SDK installer (not yet confirmed).
2. Download the **Spinnaker SDK 4.4.0 or newer** for macOS (arm64) from Teledyne's site and install it.

    - 4.4.0 deprecates macOS 13.2 and older.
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

### If it doesn't work {#spinnaker-problems}

| What you see | Cause | Fix |
|---|---|---|
| `ImportError` naming the installed and required SDK versions | SDK older than 4.4.0 | Install a newer SDK and its matching wheel |
| The first capture times out: `Failed waiting for EventData on NEW_BUFFER_DATA event ... [-1011]` | SpinView or pgs-scan (the lab's scanning application) holds the camera | Close it |
| A warning at open about the USB link, or `throughput_limit=80.0 is above 50.24` | The camera is on a USB 2 link | Use a USB 3 port and cable |

## Aravis {#aravis}

Devices: any USB3 Vision camera, including the IDS U3-36P0XCP, which has no other backend on macOS. Hardware notes: [USB3 Vision](../hardware/usb3-vision.md).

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

You don't need to set `GI_TYPELIB_PATH`: PyGObject already finds Homebrew's Aravis.

Two other ways also work, though the lab doesn't usually use them:

- With Homebrew's own Python (`python@3.14`), `brew install pygobject3` and make the venv with `--system-site-packages`. Nothing builds.
- Instead of `brew install pkgconf`, `pip install pkgconf` and set `PKG_CONFIG_PATH` to Homebrew's `lib/pkgconfig` folders.

### Check

```bash
el-devices setup check --backend aravis
el-devices genicam --backend aravis --frames 0
```

### If it doesn't work {#aravis-problems}

| What you see | Cause | Fix |
|---|---|---|
| `'py3cairo.h' file not found` while building PyGObject | pycairo wasn't installed first | `pip install pycairo`, then `pip install PyGObject` |
| `Did not find pkg-config` | No `pkg-config` | `brew install pkgconf` |
| `Namespace Aravis not available` | Aravis isn't installed, or lives outside Homebrew | `brew install aravis`; for a source build, set `GI_TYPELIB_PATH` to its `girepository-1.0` folder |

## GenTL {#gentl}

Devices: FLIR cameras, through the GenTL producer that comes with Spinnaker. IDS has no macOS producer, so use [Aravis](#aravis) for the IDS camera. Hardware notes: [USB3 Vision](../hardware/usb3-vision.md).

### Install

1. Install the `gentl` extra: `pip install "educelab-devices[gentl]"`. genicam has wheels for Python 3.11–3.14.
2. Install the Spinnaker SDK ([Spinnaker](#spinnaker), steps 1 and 2).

    - It puts its producer in `/usr/local/lib/spinnaker-gentl`.
    - It sets `GENICAM_GENTL64_PATH` to that folder.
    - Open a new terminal afterwards.

### Check

```bash
el-devices setup check --backend gentl
el-devices genicam --backend gentl --frames 0
```

### If it doesn't work {#gentl-problems}

| What you see | Cause | Fix |
|---|---|---|
| `no GenTL producer in GENICAM_GENTL64_PATH (not set)` | The terminal predates the SDK install, or the SDK isn't installed | Open a new terminal; or `export GENICAM_GENTL64_PATH=/usr/local/lib/spinnaker-gentl` |
| The IDS camera isn't listed | A vendor's producer opens only that vendor's cameras | Use Aravis for the IDS |

## gphoto2 {#gphoto2}

Devices: cameras libgphoto2 supports, such as the Nikon Z7 II. Hardware notes: [gphoto2 cameras](../hardware/gphoto2-cameras.md).

### Install

1. Install the `gphoto2` extra: `pip install "educelab-devices[gphoto2]"`. The wheel includes libgphoto2.
2. **Every session**, before opening a camera:

    1. Quit Image Capture and Photos.
    2. Run `killall -9 ptpcamerad` **once**.
    3. Open the camera straight away.

    macOS's `ptpcamerad` takes every camera that's plugged in. Killing it more than once can leave the camera's USB port stuck until you replug the camera.

### Check

```bash
el-devices setup check --backend gphoto2
el-devices dslr
```

### If it doesn't work {#gphoto2-problems}

| What you see | Cause | Fix |
|---|---|---|
| `-53` (`DeviceBusy`) on every open | `ptpcamerad` holds the camera | Install, step 2 |
| Every open hangs for about 25 s, then fails with `-10` | `ptpcamerad` was killed more than once, and the port is stuck | Replug the camera |
| Focus moves fail with `-1` after about 3.7 s | Not in AF-S, or the lens has no focus motor | Set AF-S, and use a lens with a focus motor |

## Acroname {#acroname}

Devices: the Acroname USBHub3p. Hardware notes: [Acroname USBHub3p](../hardware/acroname-usbhub3p.md).

### Install

Install the `acroname` extra: `pip install "educelab-devices[acroname]"`. Nothing else is needed: the wheel includes the hub's native library, and the hub's upstream USB cable is enough, without its separate control port.

### Check

```bash
el-devices setup check --backend acroname
el-devices hub list
```

## Serial devices {#serial}

Devices: MISHA LED panels, XLC2 lights and the X-Carve's X-Controller. Hardware notes: [MISHA](../hardware/misha.md), [XLC2](../hardware/xlc2.md) and [X-Carve](../hardware/xcarve-grbl.md).

### Install

1. Install the `serial` extra: `pip install "educelab-devices[serial]"`. macOS has drivers for all three USB-serial bridges, so nothing else is needed.
2. **MISHA:** a panel is found only once its bridge's USB serial number is set to a MISHA name. Name each new panel once, on any machine: see [Naming a panel](../hardware/misha.md#naming-a-panel).
3. **MISHA:** plug each panel into USB and switch on its 9 V supply. The board runs on USB power, and the supply only lights the LEDs.
4. **XLC2:** give each board a unit ID once: `el-devices xlc --port <port> --set-id XLC2-01`.

Opening a serial port resets the board behind it, and a reset X-Carve loses its homing. While a rig is in use, don't run `el-devices discover` or other tools that open serial ports.

### Check

```bash
el-devices setup check --backend misha --backend misha-visnir --backend xlc --backend xcarve
el-devices discover
el-devices xcarve status    # no motion, but resets the controller
```

### If it doesn't work {#serial-problems}

| What you see | Cause | Fix |
|---|---|---|
| A MISHA panel isn't listed | Its bridge isn't named | [Name the panel](../hardware/misha.md#naming-a-panel) |
| `no MISHA panel answered` | Unknown. Once, it went with the panel's 9 V supply being off | Switch on the supply and push its plug fully in, then try another USB port |
| A MISHA panel answers but nothing lights | Its 9 V supply is off, or the plug isn't fully in | Switch it on and push the plug fully in |
| `Could not exclusively lock port ... [Errno 35]` | Another program has the port open | Close `screen`, `minicom` or the other program |

## Foldio360 {#foldio360}

Devices: the Foldio360 turntable, over Bluetooth LE. Hardware notes: [Foldio360](../hardware/foldio360/index.md).

### Install

1. Install the `foldio360` extra: `pip install "educelab-devices[foldio360]"`.
2. Allow Bluetooth in System Settings > Privacy & Security > Bluetooth, for the app you run `el-devices` from (Terminal, or your IDE).
3. Close the Foldio phone app, or turn off the phone's Bluetooth. Only one host can hold the turntable.

macOS gives the turntable a different address on each Mac: a UUID, not its MAC address. Run `el-devices foldio scan` once on each Mac to find it.

### Check

```bash
el-devices setup check --backend foldio360
el-devices foldio scan
```

### If it doesn't work {#foldio360-problems}

| What you see | Cause | Fix |
|---|---|---|
| `No BLE devices at all` | Bluetooth permission missing | Install, step 2 |
| Other devices are listed but no turntable | Another host or app holds it | Install, step 3 |

## Brother PT-1950/1960 {#ptouch}

Devices: the Brother PT-1950/1960 label printer. Hardware notes: [Brother PT-1950/1960](../hardware/pt-1950/index.md).

### Install

```bash
pip install "educelab-devices[usb]"
brew install libusb
```

You don't need to set a library path: educelab-devices finds Homebrew's libusb.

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

## Next steps {#next-steps}

Run `el-devices setup check`. It lists what each backend still needs on this machine, with a link to the steps that fix it. It never opens a device.

To try the install without hardware, run `el-devices simulate`. To list what the installed backends can find, run `el-devices discover`. Notes on each device are in the [hardware docs](../hardware/README.md).
