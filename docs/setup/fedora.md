# Fedora (x86_64 and Asahi arm64)

!!! warning "Not yet verified"
    Nobody has followed this page end to end on a new machine yet, so a step may be missing or wrong. If a step fails for you, report it on [issue #72](https://github.com/educelab/educelab-devices/issues/72). The steps come from the lab's runs on this platform and vendor documentation.

This page covers Fedora Workstation on x86_64, and Fedora Asahi Remix on Apple Silicon (arm64). The steps are the same on both unless a step says otherwise. Most of the lab's Linux runs were on Asahi.

## Before you start {#before-you-start}

1. Choose a Python version: **3.12** to match the lab's Spinnaker machines, or Fedora's default `python3` (3.11–3.14).

    ```bash
    sudo dnf install python3.12 python3.12-devel
    ```

    Fedora 45's default is Python 3.15. The `gentl` extra (and so `[all]`) can't install there, because genicam has no wheels beyond 3.14. The `gphoto2` extra has none either, so pip builds it from source, which needs [system packages](#gphoto2). Use Python 3.14 or older for any venv that needs these. The other backends haven't been tried on 3.15.

2. Make a virtual environment and install the package with the extras you need ([extras](index.md#extras)):

    ```bash
    python3.12 -m venv .venv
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

4. Replug any device that was attached before step 1.

## Spinnaker {#spinnaker}

Teledyne packages the Spinnaker SDK for Ubuntu only: its installer, `install_spinnaker.sh`, installs Debian packages. Spinnaker hasn't been tried on Fedora.

On Fedora, use [Aravis](#aravis) for FLIR cameras. pgs-scan, the lab's scanning application, runs five CM3-U3-50S5Ms through Aravis on Fedora Asahi.

## Aravis {#aravis}

Devices: any USB3 Vision camera: FLIR, IDS and others. Hardware notes: [USB3 Vision](../hardware/usb3-vision.md).

### Install

Fedora's repositories don't carry Aravis, so build it from source. The `emmanuelp/Aravis` COPR repository may also work (untried).

1. Install the build dependencies:

    ```bash
    sudo dnf install git gcc meson ninja-build pkgconf-pkg-config glib2-devel libxml2-devel zlib-devel \
        libusb1-devel gobject-introspection-devel
    ```

2. Build the latest 0.8.x release (0.9 and 0.10 are development series with a different API) into `/usr`:

    ```bash
    git clone https://github.com/AravisProject/aravis.git
    cd aravis
    git checkout 0.8.37        # or the newest tag that `git tag -l '0.8.*'` lists
    meson setup build --prefix=/usr -Dviewer=disabled -Dgst-plugin=disabled
    ninja -C build
    sudo ninja -C build install
    cd ..
    ```

    - Installing into `/usr` (as on the lab's Asahi machine) needs nothing else.
    - With the default `/usr/local`, the library and typelib land in `/usr/local/lib64`, which Fedora doesn't search. Fix that with:

      ```bash
      echo /usr/local/lib64 | sudo tee /etc/ld.so.conf.d/usr-local.conf && sudo ldconfig
      echo 'export GI_TYPELIB_PATH=/usr/local/lib64/girepository-1.0' >> "$VIRTUAL_ENV/bin/activate"
      ```

3. Install what PyGObject builds against. Use the `-devel` package for your Python, e.g. `python3.12-devel`:

    ```bash
    sudo dnf install gcc pkgconf-pkg-config python3-devel cairo-devel cairo-gobject-devel \
        gobject-introspection-devel
    ```

4. Install pycairo first, **in its own pip command**, then PyGObject:

    ```bash
    pip install pycairo
    pip install PyGObject
    ```

5. Do the [machine prep](#machine-prep). Aravis's own rules file isn't installed by its build. The package's rules cover the lab's camera vendors.

The packages in step 3 were enough on a new Fedora machine with Python 3.14 (2026-10-23); another lab machine needed fewer. The packages in step 1 haven't been checked on a new machine.

### Check

```bash
el-devices setup check --backend aravis
el-devices genicam --backend aravis --frames 0
```

### If it doesn't work {#aravis-problems}

| What you see | Cause | Fix |
|---|---|---|
| `Namespace Aravis not available` | Aravis was installed into `/usr/local` | The `ldconfig` and `GI_TYPELIB_PATH` lines in Install, step 2 |
| pycairo's build fails saying it can't find Python | No Python headers | `sudo dnf install python3.12-devel` (your Python's) |
| `'py3cairo.h' file not found` | pycairo wasn't installed first | Install, step 4 |
| A camera isn't listed, with no error | This user can't open it | [Machine prep](#machine-prep) |
| Only incomplete frames | usbfs memory is still 16 MB | [Machine prep](#machine-prep) |
| `USB 2.10 (Low bandwidth)` at open, then no frames | USB 2 link (`lsusb -t` shows 480M) | Use a USB 3 port and cable |

## GenTL {#gentl}

Devices: IDS cameras, through IDS peak's producer. FLIR's Linux producer comes with Spinnaker, which isn't packaged for Fedora; use [Aravis](#aravis) for FLIR cameras. Hardware notes: [USB3 Vision](../hardware/usb3-vision.md).

### Install

1. Install the `gentl` extra: `pip install "educelab-devices[gentl]"`. genicam has wheels for Python 3.11–3.14, on x86_64 and arm64, so make the venv with one of those (see [Before you start](#before-you-start)).
2. Download the IDS peak archive (`ids-peak_<version>_<arch>.tgz`) from IDS's site and extract it under `/opt`. IDS doesn't package for Fedora, but the archive ran on Fedora Asahi.
3. Point `GENICAM_GENTL64_PATH` at **`ids_u3vgentl.cti` itself**, not its folder:

    ```bash
    echo 'export GENICAM_GENTL64_PATH=/opt/ids-peak_<version>_<arch>/lib/<arch>/ids-peak/cti/ids_u3vgentl.cti' >> "$VIRTUAL_ENV/bin/activate"
    ```

    The folder also holds `ids_proxygentl.cti`, which wraps the other producers. With the whole folder on the path, the camera loads twice and fails to close.

4. If the producer can't find IDS's libraries, add the archive's `lib/<arch>` folder to `LD_LIBRARY_PATH` the same way (untried).
5. Do the [machine prep](#machine-prep).

### Check

```bash
el-devices setup check --backend gentl
el-devices genicam --backend gentl --frames 0
```

### If it doesn't work {#gentl-problems}

| What you see | Cause | Fix |
|---|---|---|
| pip can't find a version of `genicam>=1.6` to install | The venv uses Python 3.15 or newer, which genicam has no wheels for | Make the venv with Python 3.11–3.14 |
| `opening failed with an exception on close` | IDS's proxy producer is on the path too | Install, step 3 |
| `ListenFailed with 'Input/Output Error'`, then timeouts | USB 2 link: IDS's uEye XCP cameras need USB 3 | Use a USB 3 port and cable |

## gphoto2 {#gphoto2}

Devices: cameras libgphoto2 supports, such as the Nikon Z7 II. Hardware notes: [gphoto2 cameras](../hardware/gphoto2-cameras.md).

### Install

1. Install the `gphoto2` extra: `pip install "educelab-devices[gphoto2]"`. On Python 3.11–3.14 the wheel includes libgphoto2, so you need nothing else. On 3.15 there is no wheel, so pip builds from source and needs libgphoto2's headers first:

    ```bash
    sudo dnf install gcc pkgconf-pkg-config python3-devel libgphoto2-devel libexif-devel
    ```

2. Do the [machine prep](#machine-prep). The rules cover Nikon cameras (`04b0`).
3. On GNOME and other desktops that use GVFS, the desktop mounts a camera when it's plugged in and holds it. Unmount it in the file manager. To stop it for good, run `systemctl --user mask --now gvfs-gphoto2-volume-monitor.service` (untried).

### Check

```bash
el-devices setup check --backend gphoto2
el-devices dslr
```

### If it doesn't work {#gphoto2-problems}

| What you see | Cause | Fix |
|---|---|---|
| pip fails with `pkg-config --modversion libgphoto2` failed | The venv uses Python 3.15 or newer, so pip is building gphoto2 from source | Make the venv with Python 3.11–3.14, or install the packages in Install, step 1 |
| `-53` (`DeviceBusy`) on every open | GVFS holds the camera | Install, step 3 |
| The camera isn't found | This user can't open it | [Machine prep](#machine-prep) |

## Acroname {#acroname}

Devices: the Acroname USBHub3p. Hardware notes: [Acroname USBHub3p](../hardware/acroname-usbhub3p.md).

### Install

1. Install the `acroname` extra: `pip install "educelab-devices[acroname]"`. The SDK bundles native libraries built for Ubuntu and Debian. One of them loaded on Fedora.
2. Do the [machine prep](#machine-prep). The rules cover Acroname (`24ff`).

### Check

```bash
el-devices setup check --backend acroname
el-devices hub list
```

### If it doesn't work {#acroname-problems}

| What you see | Cause | Fix |
|---|---|---|
| `No USBHub3p hubs found.` with a hub attached | This user can't open it | [Machine prep](#machine-prep) |
| `ImportError: This Linux platform/architecture is not supported` | None of the SDK's bundled builds loads here | No fix yet. Add your distribution and architecture to the [Acroname USBHub3p](../hardware/acroname-usbhub3p.md) notes |

## Serial devices {#serial}

Devices: MISHA LED panels, XLC2 lights and the X-Carve's X-Controller. Hardware notes: [MISHA](../hardware/misha.md), [XLC2](../hardware/xlc2.md) and [X-Carve](../hardware/xcarve-grbl.md).

### Install

1. Install the `serial` extra: `pip install "educelab-devices[serial]"`. The kernel has drivers for all three bridges, and the ports appear as `/dev/ttyUSB<n>` or `/dev/ttyACM<n>`.
2. Join the `dialout` group and reboot ([machine prep](#machine-prep), step 3).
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
| The port disappears right after it appears | `brltty` claimed the bridge as a braille display | `sudo dnf remove brltty` (untried on Fedora) |
| `no MISHA panel answered` | Unknown. Once, it went with the panel's 9 V supply being off | Switch on the supply and push its plug fully in, then try another USB port |
| A MISHA panel answers but nothing lights | Its 9 V supply is off, or the plug isn't fully in | Switch it on and push the plug fully in |

## Foldio360 {#foldio360}

Devices: the Foldio360 turntable, over Bluetooth LE. Hardware notes: [Foldio360](../hardware/foldio360/index.md).

This hasn't been tried on Linux.

### Install

1. Install the `foldio360` extra: `pip install "educelab-devices[foldio360]"`.
2. Make sure BlueZ is running: `sudo systemctl enable --now bluetooth`.
3. Close the Foldio phone app, or turn off the phone's Bluetooth.

On Linux, the turntable's address should be its MAC address.

### Check

```bash
el-devices setup check --backend foldio360
el-devices foldio scan
```

### If it doesn't work {#foldio360-problems}

| What you see | Cause | Fix |
|---|---|---|
| `BLE scan failed: [org.bluez.Error.InProgress] Operation already in progress` | Bluetooth still has a scan open, from another program such as the desktop's Bluetooth settings window, or left over from an earlier run | Close other Bluetooth programs and run the command again. If it keeps failing, restart Bluetooth (`sudo systemctl restart bluetooth`) or reboot |

## Brother PT-1950/1960 {#ptouch}

Devices: the Brother PT-1950/1960 label printer. Hardware notes: [Brother PT-1950/1960](../hardware/pt-1950/index.md).

### Install

1. Install pyusb and libusb:

    ```bash
    pip install "educelab-devices[usb]"
    sudo dnf install libusb1
    ```

2. Do the [machine prep](#machine-prep). The rules cover the PT-1950/1960 (`04f9:2019`) only, not Brother's other devices.

Linux's printer driver, `usblp`, takes the printer when it's plugged in. educelab-devices detaches `usblp` when it opens the printer; replug the printer to give it back. To keep `usblp` off for good, put `blacklist usblp` in a file in `/etc/modprobe.d/` (untried). That stops every USB printer from using `usblp`. Fedora adds no CUPS queue for the printer.

### Check

```bash
el-devices setup check --backend ptouch
el-devices ptouch list
```

### If it doesn't work {#ptouch-problems}

| What you see | Cause | Fix |
|---|---|---|
| `no permission to open` the printer, or its serial shows as unreadable | This user can't open it | [Machine prep](#machine-prep) |
| `another process holds` the printer | A CUPS queue | `lpstat -v` to list queues, `sudo lpadmin -x QUEUE` to remove one |

## Preview viewer {#viewer}

`el-devices preview` is a development viewer. It needs OpenCV, which isn't part of `[all]`:

```bash
pip install "educelab-devices[viewer]"
```

The `preview` command appears once OpenCV is installed.

## Next steps {#next-steps}

Run `el-devices setup check`. It lists what each backend still needs on this machine, with a link to the steps that fix it. It never opens a device.

To try the install without hardware, run `el-devices simulate`. To list what the installed backends can find, run `el-devices discover`. Notes on each device are in the [hardware docs](../hardware/README.md).
