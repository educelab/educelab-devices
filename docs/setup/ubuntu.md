# Ubuntu LTS

!!! warning "Not yet verified"
    Nobody has followed this page end to end on a new machine yet, so a step may be missing or wrong. If a step fails for you, report it on [issue #73](https://github.com/educelab/educelab-devices/issues/73). The steps come from vendor documentation and the lab's Fedora runs; none of them has been run on Ubuntu.

This page is for Ubuntu 24.04 LTS, on x86_64 or arm64. Ubuntu 22.04 is unchecked, and package names below may differ there.

## Before you start {#before-you-start}

1. Choose a Python version. Ubuntu 24.04's `python3` is 3.12, which works with every backend, including Spinnaker.

    ```bash
    sudo apt install python3-venv python3-dev
    ```

    On 22.04, `python3` is 3.10, which is too old: install 3.12 from the deadsnakes PPA.

2. Make a virtual environment and install the package with the extras you need ([extras](index.md#extras)):

    ```bash
    python3 -m venv .venv
    source .venv/bin/activate
    pip install "educelab-devices[all]"
    ```

## Machine prep {#machine-prep}

Do this once per machine, before using any USB device. Without it, only root can open the cameras, the Acroname hub and the label printer, and a camera or hub you can't open is left out of the lists with no error.

1. **Install the udev rules and raise usbfs memory:**

    ```bash
    sudo "$VIRTUAL_ENV/bin/python" -m educelab.devices setup install-rules
    ```

    Plain `sudo el-devices …` doesn't work, because `sudo` doesn't see the virtual environment. Running `el-devices setup install-rules` without root prints the command above, with your environment's Python filled in.

    The command does three things:

    - writes `/etc/udev/rules.d/70-educelab-devices.rules`, which lets every user open the lab's USB devices;
    - writes `/etc/tmpfiles.d/educelab-devices-usbfs.conf`, which raises `usbfs_memory_mb` to 1000 at every boot;
    - reloads udev and raises usbfs memory now.
2. **Check the usbfs memory,** the buffer Linux gives programs for USB transfers. The default, 16 MB, is less than one 20-megapixel frame, so cameras send only incomplete frames until step 1 raises it:

    ```bash
    cat /sys/module/usbcore/parameters/usbfs_memory_mb
    ```

    You should see 1000, or 0, which means no limit.

3. **Join the `dialout` group** for the serial ports, then **reboot**:

    ```bash
    sudo usermod -aG dialout $USER
    ```

    Logging out may not be enough, because a systemd user session or a tmux server keeps the old groups. To check, run `id`: `dialout` should be in its list. `getent group dialout` shows the group file, not your login's groups.

4. **Remove brltty.** It takes the MISHA's and X-Controller's USB-serial bridges for braille displays, so their ports vanish right after they appear:

    ```bash
    sudo apt remove brltty
    ```

5. Replug any device that was attached before step 1.

## Spinnaker {#spinnaker}

Devices: FLIR (Teledyne) cameras. Hardware notes: [Spinnaker cameras](../hardware/spinnaker.md).

### Install

1. Download the **Spinnaker SDK 4.4.0 or newer** for your Ubuntu release and architecture from Teledyne's site, and extract it. 4.4.0 deprecates Ubuntu 18.04 and older.
2. Install the dependencies its README lists for your release. For 22.04 they're:

    ```bash
    sudo apt-get install libavcodec58 libavformat58 libswscale5 libswresample3 libavutil56 \
        libusb-1.0-0 libpcre2-16-0 libdouble-conversion3 libxcb-xinput0 libxcb-xinerama0 \
        qtbase5-dev qtchooser qt5-qmake qtbase5-dev-tools
    ```

    These are the 22.04 names; the ffmpeg library numbers differ on 24.04, so use the names your release's README lists.

3. Run the installer from the extracted folder:

    ```bash
    sudo sh install_spinnaker.sh
    ```

    - Accept its udev rule (`40-flir-spinnaker.rules`, which adds a `flirimaging` group) and its usbfs setting.
    - Both overlap the [machine prep](#machine-prep), and they don't conflict with it.
    - The installer adds you to `flirimaging`. Log out and back in (or reboot) before opening a camera.
4. Install the PySpin wheel from **the same SDK release** (cp312, your architecture):

    ```bash
    pip install ./spinnaker_python-4.4.0.*-cp312-cp312-linux_*.whl
    ```

Kernels from 6.8.0-40 broke large USB3 Vision transfers until SDK 4.2.0.21. SDK 4.4.0 or newer avoids the problem.

### Check

```bash
el-devices setup check --backend spinnaker
el-devices spinnaker --frames 0      # lists the cameras
el-devices spinnaker                 # 20 captures from each
```

### If it doesn't work {#spinnaker-problems}

| What you see | Cause | Fix |
|---|---|---|
| `ImportError` naming the installed and required SDK versions | SDK older than 4.4.0 | Install a newer SDK and its matching wheel |
| Cameras open only as root | No udev rule | [Machine prep](#machine-prep) |
| The first capture times out with `-1011` | SpinView or pgs-scan (the lab's scanning application) holds the camera | Close it |

## Aravis {#aravis}

Devices: any USB3 Vision camera. Hardware notes: [USB3 Vision](../hardware/usb3-vision.md).

### Install

1. Install Aravis 0.8 from Ubuntu's packages, with what PyGObject builds against:

    ```bash
    sudo apt install gir1.2-aravis-0.8 libaravis-0.8-0 aravis-tools-cli \
        libgirepository-2.0-dev libcairo2-dev pkg-config python3-dev gcc
    ```

2. Install pycairo first, **in its own pip command**, then PyGObject:

    ```bash
    pip install pycairo
    pip install PyGObject
    ```

    - Or use Ubuntu's `python3-gi` package, with a venv made using `--system-site-packages`. That works only with the system Python.
3. Do the [machine prep](#machine-prep). Ubuntu's Aravis packages don't install a udev rule.

The package names in step 1 are for 24.04. On 22.04 they are unchecked: glib there is too old for current PyGObject, so PyGObject will not build.

### Check

```bash
el-devices setup check --backend aravis
el-devices genicam --backend aravis --frames 0
```

### If it doesn't work {#aravis-problems}

| What you see | Cause | Fix |
|---|---|---|
| `'py3cairo.h' file not found` | pycairo wasn't installed first | Install, step 2 |
| A camera isn't listed, with no error | This user can't open it | [Machine prep](#machine-prep) |
| Only incomplete frames | usbfs memory is still 16 MB | [Machine prep](#machine-prep) |

## GenTL {#gentl}

Devices: IDS cameras through IDS peak's producer, or FLIR cameras through Spinnaker's. Hardware notes: [USB3 Vision](../hardware/usb3-vision.md).

### Install

1. Install the `gentl` extra: `pip install "educelab-devices[gentl]"`. genicam has wheels for Python 3.11–3.14, on x86_64 and arm64.
2. Install a vendor's producer.

    - **IDS cameras:** install IDS peak, from IDS's apt repository or its archive.

        - To use the apt repository, put IDS's signing key in `/etc/apt/keyrings/ids-archive-keyring.gpg`, your IDS webstore login in `/etc/apt/auth.conf.d/`, and this line in a file in `/etc/apt/sources.list.d/`:

          ```
          deb [signed-by=/etc/apt/keyrings/ids-archive-keyring.gpg] https://repo.ids-imaging.com/ubuntu noble main
          ```

          Then `sudo apt install ids-peak`.

        - Find the producer with `dpkg -L ids-peak-u3v-gentl | grep cti`, or `find / -name ids_u3vgentl.cti 2>/dev/null` for the archive.
        - IDS's `ids_install_udev_rule.sh` and `ids_set_usb_mem_size.sh` do what the machine prep does; you need one or the other.
    - **FLIR cameras:** not documented on Linux, because nobody has recorded where Spinnaker installs its producer. Use [Aravis](#aravis) or [Spinnaker](#spinnaker) instead.
3. **IDS only:** point `GENICAM_GENTL64_PATH` at the producer. Name **`ids_u3vgentl.cti` itself**, not its folder, which also holds a proxy producer that loads the camera twice:

    ```bash
    echo 'export GENICAM_GENTL64_PATH=/path/to/ids_u3vgentl.cti' >> "$VIRTUAL_ENV/bin/activate"
    ```

4. Do the [machine prep](#machine-prep).

### Check

```bash
el-devices setup check --backend gentl
el-devices genicam --backend gentl --frames 0
```

### If it doesn't work {#gentl-problems}

| What you see | Cause | Fix |
|---|---|---|
| `opening failed with an exception on close` | IDS's proxy producer is on the path too | Install, step 3 |
| `ListenFailed with 'Input/Output Error'`, then timeouts | USB 2 link: IDS's uEye XCP cameras need USB 3 | Use a USB 3 port and cable |

## gphoto2 {#gphoto2}

Devices: cameras libgphoto2 supports, such as the Nikon Z7 II. Hardware notes: [gphoto2 cameras](../hardware/gphoto2-cameras.md).

### Install

1. Install the `gphoto2` extra: `pip install "educelab-devices[gphoto2]"`. The wheel includes libgphoto2.
2. Do the [machine prep](#machine-prep). The rules cover Nikon cameras (`04b0`).
3. GNOME mounts a camera when it's plugged in, and holds it. Unmount it in the file manager. To stop it for good, run `systemctl --user mask --now gvfs-gphoto2-volume-monitor.service`.

### Check

```bash
el-devices setup check --backend gphoto2
el-devices dslr
```

### If it doesn't work {#gphoto2-problems}

| What you see | Cause | Fix |
|---|---|---|
| `-53` (`DeviceBusy`) on every open | GNOME holds the camera | Install, step 3 |
| The camera isn't found | This user can't open it | [Machine prep](#machine-prep) |

## Acroname {#acroname}

Devices: the Acroname USBHub3p. Hardware notes: [Acroname USBHub3p](../hardware/acroname-usbhub3p.md).

### Install

1. Install the `acroname` extra: `pip install "educelab-devices[acroname]"`. The SDK bundles native libraries for Ubuntu 18.04–24.04.
2. Do the [machine prep](#machine-prep). Without it, `el-devices hub list` prints `No USBHub3p hubs found.`

### Check

```bash
el-devices setup check --backend acroname
el-devices hub list
```

### If it doesn't work {#acroname-problems}

| What you see | Cause | Fix |
|---|---|---|
| `No USBHub3p hubs found.` with a hub attached | This user can't open it | [Machine prep](#machine-prep) |

Other failures, such as an `ImportError` about the platform, are not yet recorded for Ubuntu.

## Serial devices {#serial}

Devices: MISHA LED panels, XLC2 lights and the X-Carve's X-Controller. Hardware notes: [MISHA](../hardware/misha.md), [XLC2](../hardware/xlc2.md) and [X-Carve](../hardware/xcarve-grbl.md).

### Install

1. Install the `serial` extra: `pip install "educelab-devices[serial]"`. The kernel has drivers for all three bridges.
2. Join `dialout`, remove `brltty` and reboot ([machine prep](#machine-prep), steps 3 and 4).
3. **MISHA:** a panel is found only once its bridge's USB serial number is set to a MISHA name. Name each new panel once: see [Naming a panel](../hardware/misha.md#naming-a-panel).
4. **MISHA:** plug each panel into USB and switch on its 9 V supply. The board runs on USB power, and the supply only lights the LEDs.
5. **XLC2:** give each board a unit ID once: `el-devices xlc --port /dev/ttyACM0 --set-id XLC2-01`.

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
| Permission denied opening the port | Not in `dialout` in this login | Install, step 2; check with `id` |
| The port disappears right after it appears | `brltty` claimed the bridge | Install, step 2 |
| `no MISHA panel answered` | Unknown. Once, it went with the panel's 9 V supply being off | Switch on the supply and push its plug fully in, then try another USB port |
| A MISHA panel answers but nothing lights | Its 9 V supply is off, or the plug isn't fully in | Switch it on and push the plug fully in |

## Foldio360 {#foldio360}

Devices: the Foldio360 turntable, over Bluetooth LE. Hardware notes: [Foldio360](../hardware/foldio360/index.md).

### Install

1. Install the `foldio360` extra: `pip install "educelab-devices[foldio360]"`.
2. Make sure BlueZ is running: `sudo systemctl enable --now bluetooth`.
3. Close the Foldio phone app, or turn off the phone's Bluetooth.

### Check

```bash
el-devices setup check --backend foldio360
el-devices foldio scan
```

### If it doesn't work {#foldio360-problems}

| What you see | Cause | Fix |
|---|---|---|
| `BLE scan failed: [org.bluez.Error.InProgress] Operation already in progress` | Bluetooth still has a scan open, from another program such as the desktop's Bluetooth settings window, or left over from an earlier run | Close other Bluetooth programs and run the command again. If it keeps failing, restart Bluetooth (`sudo systemctl restart bluetooth`) or reboot |

Problems with this device are not yet recorded for Ubuntu.

## Brother PT-1950/1960 {#ptouch}

Devices: the Brother PT-1950/1960 label printer. Hardware notes: [Brother PT-1950/1960](../hardware/pt-1950/index.md).

### Install

1. Install pyusb and libusb:

    ```bash
    pip install "educelab-devices[usb]"
    sudo apt install libusb-1.0-0
    ```

2. Do the [machine prep](#machine-prep). The rules cover the PT-1950/1960 (`04f9:2019`) only.
3. If CUPS added a queue for the printer, it can hold the printer. List queues with `lpstat -v`, and remove one with `sudo lpadmin -x QUEUE`.

Linux's printer driver, `usblp`, takes the printer when it's plugged in. educelab-devices detaches `usblp` when it opens the printer; replug the printer to give it back. To keep `usblp` off for good, put `blacklist usblp` in a file in `/etc/modprobe.d/` (untried). That stops every USB printer from using `usblp`.

### Check

```bash
el-devices setup check --backend ptouch
el-devices ptouch list
```

### If it doesn't work {#ptouch-problems}

| What you see | Cause | Fix |
|---|---|---|
| `no permission to open` the printer, or its serial shows as unreadable | This user can't open it | [Machine prep](#machine-prep) |
| `another process holds` the printer | A CUPS queue | Install, step 3 |

## Preview viewer {#viewer}

`el-devices preview` is a development viewer. It needs OpenCV, which isn't part of `[all]`:

```bash
pip install "educelab-devices[viewer]"
```

The `preview` command appears once OpenCV is installed.

## Next steps {#next-steps}

Run `el-devices setup check`. It lists what each backend still needs on this machine, with a link to the steps that fix it. It never opens a device.

To try the install without hardware, run `el-devices simulate`. To list what the installed backends can find, run `el-devices discover`. Notes on each device are in the [hardware docs](../hardware/README.md).
