# Windows 10/11

!!! warning "Not yet verified"
    Nobody has followed this page end to end on a fresh machine yet. It's written from the lab's runs on this platform and vendor documentation, so a step may be missing or wrong. If one fails, say so on [#74](https://github.com/educelab/educelab-devices/issues/74).

This page is for 64-bit Windows 10 and 11. The lab's Windows rig runs Windows 11.

Three backends don't work on Windows:
- **Aravis** runs only through MSYS2, and it conflicts with IDS's driver. Use GenTL.
- **gphoto2:** libgphoto2 has no Windows build.
- **The PT-1950/1960:** Brother's Windows driver holds the printer ([#60](https://github.com/educelab/educelab-devices/issues/60)).

## Before you start {#before-you-start}

1. Install Python from [python.org](https://www.python.org/downloads/windows/):
    - **3.12** if the machine will use Spinnaker, since PySpin has wheels for 3.12 only;
    - otherwise **3.13 or newer**. Before 3.13, Windows' clock ticks every 15.6 ms, so a `not_before` time taken from `time.time()` can be up to 15.6 ms early. A Spinnaker machine lives with this.
2. Make a virtual environment and install the package with the extras you need ([extras](index.md#extras)):
    ```powershell
    py -3.12 -m venv .venv
    .venv\Scripts\activate
    pip install "educelab-devices[all]"
    ```

Windows needs no udev rules or usbfs setting. `el-devices setup install-rules` is for Linux only.

A USB device's driver binding is exclusive on Windows, so use one backend per camera.

## Spinnaker {#spinnaker}

Devices: FLIR (Teledyne) cameras. See [spinnaker.md](../hardware/spinnaker.md).

### Install

1. Download the **Spinnaker SDK 4.4.0 or newer** for 64-bit Windows from Teledyne's site.
    - 4.4.0 deprecates Windows 10 and 32-bit Windows, so prefer 64-bit Windows 11.
2. Run the installer **as administrator**, and choose the USB3 camera drivers.
3. Install the PySpin wheel from **the same SDK release** into the Python 3.12 environment:
    ```powershell
    pip install .\spinnaker_python-4.4.0.<build>-cp312-cp312-win_amd64.whl
    ```

The lab's Windows rig runs Spinnaker, but the steps used to install it there weren't recorded. Follow these and note anything that differs.

### Check

```powershell
el-devices setup check --backend spinnaker
el-devices spinnaker --frames 0
el-devices spinnaker
```

### If something's missing {#spinnaker-problems}

| What you see | Cause | Fix |
|---|---|---|
| `ImportError` naming the installed and required SDK versions | SDK older than 4.4.0 | Install a newer SDK and its matching wheel |
| The first capture times out with `-1011` | SpinView or pgs-scan holds the camera | Close it |
| Cameras stop streaming after a while | USB selective suspend (other vendors' advice; untried) | Turn off USB selective suspend in Power Options |

## Aravis {#aravis}

Not supported on Windows. Aravis builds only under MSYS2, which pip can't install into. IDS's kernel driver also claims IDS cameras, so a libusb-based backend can't open them. Use [GenTL](#gentl).

## GenTL {#gentl}

Devices: IDS cameras through IDS peak's producer, and FLIR cameras through Spinnaker's. See [usb3-vision.md](../hardware/usb3-vision.md).

### Install

1. `pip install "educelab-devices[gentl]"`. genicam has wheels for Python 3.11–3.14.
2. Install the vendor's software.
    - **IDS cameras:** IDS peak, from IDS's site. Any of its setups (runtime, standard, extended) includes the USB3 Vision camera driver and the producer `C:\Program Files\IDS\ids_peak\ids_u3vgentl\64\ids_u3vgentlk.cti`.
    - **FLIR cameras:** the Spinnaker SDK ([Spinnaker](#spinnaker)), which installs `C:\Program Files\FLIR Systems\Spinnaker\cti64\vs2015\FLIR_GenTL_v140.cti`.

    The two producers work side by side.
3. Check that `GENICAM_GENTL64_PATH` lists the producers' folders. The installers may set it; how the rig's was set wasn't recorded.
    ```powershell
    echo $env:GENICAM_GENTL64_PATH
    ```
    If it doesn't, add the folders, separated by `;`, in System Properties > Environment Variables. Then open a new terminal.

### Check

```powershell
el-devices setup check --backend gentl
el-devices genicam --backend gentl --frames 0
```

## gphoto2 {#gphoto2}

Not supported on Windows: libgphoto2 has no Windows build. The `[gphoto2]` extra installs only Pillow here. Use a Mac or Linux machine for gphoto2 cameras.

## Acroname {#acroname}

Devices: the Acroname USBHub3p. See [acroname-usbhub3p.md](../hardware/acroname-usbhub3p.md).

This hasn't been tried on Windows.

1. Install the Microsoft Visual C++ 2015-or-later redistributable (x64) from [Microsoft](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist), then restart.
2. `pip install "educelab-devices[acroname]"`.

### Check

```powershell
el-devices setup check --backend acroname
el-devices hub list
```

If brainstem `could not load its native library`, the redistributable is missing.

## Serial devices {#serial}

Devices: MISHA LED panels, XLC2 lights and the X-Carve's X-Controller. See [misha.md](../hardware/misha.md), [xlc2.md](../hardware/xlc2.md) and [xcarve-grbl.md](../hardware/xcarve-grbl.md).

### Install

1. `pip install "educelab-devices[serial]"`.
2. Install the drivers each device needs:
    - **MISHA:** install the CP210x Universal Windows Driver from [Silicon Labs](https://www.silabs.com/developer-tools/usb-to-uart-bridge-vcp-drivers), then replug. Simplicity Studio 5 also installs it. Without it, the panel sits under Device Manager's "Other devices" with no COM port.
    - **XLC2:** none. Windows' own USB serial driver binds the board as `USB Serial Device (COMn)`.
    - **X-Carve:** its FTDI bridge needs FTDI's VCP driver. Windows Update usually installs it (untried).
3. **MISHA names must use only letters, digits and underscores** (`MISHA_2108d7a8`). On Windows, pyserial drops a serial number with any other character, and discovery can't see the panel.
4. **XLC2:** give each board a unit ID once: `el-devices xlc --port COM4 --set-id XLC2-01`.

Opening a serial port resets the board behind it.

### Check

```powershell
el-devices setup check --backend misha --backend xlc --backend xcarve
el-devices discover
```

## Foldio360 {#foldio360}

Devices: the Foldio360 turntable, over Bluetooth LE. See [foldio360.md](../hardware/foldio360.md).

This hasn't been tried on Windows.

1. `pip install "educelab-devices[foldio360]"`. bleak uses Windows' built-in Bluetooth stack.
2. Close the Foldio phone app, or turn off the phone's Bluetooth.

### Check

```powershell
el-devices setup check --backend foldio360
el-devices foldio scan
```

## Brother PT-1950/1960 {#ptouch}

Not supported on Windows yet. Brother's Windows driver holds the printer, so libusb can't open it ([#60](https://github.com/educelab/educelab-devices/issues/60)).

## Preview viewer {#viewer}

`el-devices preview` is a development viewer. It needs OpenCV, which isn't part of `[all]`:

```powershell
pip install "educelab-devices[viewer]"
```
