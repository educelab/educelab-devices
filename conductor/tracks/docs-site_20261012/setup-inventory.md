# Setup Inventory

Every machine-setup step the repo records as of 2026-12-08, collected for the setup guides (Task 1.1). Sources are `README.md`, `docs/*.md`, every `docs/hardware/*.md`, `conductor/tech-stack.md`, `CLAUDE.md` and `pyproject.toml`. The unmerged VIS-NIR MISHA work on `misha-visnir_20261207` is listed separately.

**Status:** **V** = done on a lab machine (date given). **A** = assumed, or from vendor docs or research. **U** = unknown; the docs say so.

**Paths:** `usb3-vision.md` is shortened to `u3v`, and the other hardware docs to their model names, so `u3v:668` is `docs/hardware/usb3-vision.md` line 668.

## Lab machines the docs mention

| Machine | What's recorded |
|---|---|
| Lab Mac | macOS 27 (27.0.1–27.2.1), arm64, Homebrew at `/opt/homebrew`. Most runs are on this machine. |
| Fedora on Asahi | arm64. Aravis from source, IDS peak archive, gphoto2 ("Linux aarch64"), pgs-scan's five 50S5Ms. |
| "Second lab machine" | Fedora, **architecture never stated**. Aravis from source, CM3 + IDS (2026-10-23). The Acroname and PT-1950 Linux runs say only "Fedora". |
| Windows rig | `DESKTOP-Q940IU7`, Windows 11, Python 3.12.10. Spinnaker, FLIR GenTL and IDS GenTL. |
| Ubuntu | **None.** Nothing has run on Ubuntu. |

No run is recorded as Fedora x86_64, so the guides' Fedora x86_64 vs Asahi split has no Linux result tied to x86_64 yet.

## Every backend

| OS | Step | Why | When it's missing | Status | Source |
|---|---|---|---|---|---|
| all | Python ≥3.11 (CI: 3.11–3.14) | Package floor | pip refuses | CI | pyproject:13 |
| all | `pip install educelab-devices[<extra>]`. Extras: `serial`, `foldio360`, `gphoto2`, `acroname`, `gentl`, `usb`, `viewer`. `[all]` has every one except `viewer`. | SDKs are optional and imported lazily | `ImportError` on first use, naming the extra | V | README:13-30, pyproject:26-38 |
| all | `el-devices simulate`, then `el-devices discover` | Checks the install; lists what each backend finds | — | V | guide:645, guide:69 |
| all | Use USB 3 ports and cables for cameras | Bandwidth | Warning at open. Spinnaker's limit drops to 50.24 MB/s; the IDS on USB 2 gets no frames at all. | V | guide:409, spinnaker:955, ids:19-28 |
| Windows | Prefer Python ≥3.13 for timing | Before 3.13, `time.time()` ticks every 15.6 ms | `not_before` up to 15.6 ms early | V | guide:270 |
| all | Dev install: venv, `pip install -e . --group dev` (pip ≥25.1), or `uv run` | Contributors | — | V | README:78-101 |

**Conflict:** Spinnaker needs Python 3.12, and on Windows 3.12 has the coarse clock. No doc states this. A single venv for Spinnaker, Aravis and GenTL together must be 3.12.

## Spinnaker (PySpin)

| OS | Step | Why | When it's missing | Status | Source |
|---|---|---|---|---|---|
| all | Spinnaker SDK ≥4.4.0, plus the PySpin wheel from the **same** release (not on PyPI) | Driver checked against 4.4.0.246; the wheel must match the SDK | `ImportError` naming the installed and required versions | V (Mac, 2026-10-16) | spinnaker:40-50 |
| all | Python 3.12 exactly; numpy ≥2 | PySpin ships cp310/cp312 only; the cp312 wheel needs numpy 2 | No wheel for the interpreter | V (Mac), A for the Linux and Windows wheels | spinnaker:51-57 |
| all | Close SpinView and pgs-scan first | They hold or stream the cameras | `DeviceTimeout ... (GenTL error code: -1011)` on first capture, not at open | V (Mac, 2026-10-19) | spinnaker:979-984 |
| macOS | Apple Silicon only, macOS >13.2 | 4.x dropped Intel; 4.4.0 deprecates ≤13.2 | — | A | spinnaker:72 |
| macOS | `brew install pkgconf ffmpeg@6 libomp libusb`, at the default `/opt/homebrew` prefix | The SDK links these by absolute path (ffmpeg must be 6.x) | U (library load failure) | V (`otool -L`, 2026-10-16). Whether pkgconf is needed is U. | spinnaker:74-89 |
| macOS | Install the SDK package, then the wheel into a 3.12 venv | — | — | V. The package file name and install steps aren't recorded. | spinnaker:91-98 |
| macOS | No USB permission step | — | — | V (every Mac run) | — |
| Ubuntu | apt deps (22.04 list: `libavcodec58 … qt5-qmake`) | SDK runtime | — | A; **stale for 24.04** (the ffmpeg library numbers differ) | spinnaker:104-111 |
| Ubuntu | `sudo sh install_spinnaker.sh`. Accept `40-flir-spinnaker.rules` (group `flirimaging`), add yourself to the group, accept the usbfs prompt, relog. | Permissions; usbfs | Only root can open cameras | A | spinnaker:112-121 |
| Linux | Kernel ≥6.8.0-40 needs SDK ≥4.2.0.21 | Large transfers broke | — | A | spinnaker:124 |
| Linux | Fedora, Asahi or arm64 | — | — | **No notes at all** | — |
| Windows | Run the installer as admin, choose the USB3 camera drivers; 64-bit Windows 11 (4.4.0 deprecates Windows 10); `cp312-win_amd64` wheel | — | — | A. **But the Windows rig ran Spinnaker** (u3v:447), and its steps weren't recorded. | spinnaker:127-135 |
| Windows | Optionally turn off USB selective suspend | Streams stop after a while | — | A (other vendors' advice) | spinnaker:133 |

## Aravis (PyGObject)

| OS | Step | Why | When it's missing | Status | Source |
|---|---|---|---|---|---|
| all | Aravis 0.8.x (not 0.9/0.10) | The driver uses the 0.8 API | — | V | u3v:555 |
| all | `pip install pycairo` **in a separate, earlier** pip call than `pip install PyGObject` | PyGObject (sdist only) builds against pycairo | `'py3cairo.h' file not found` | V (Mac) | u3v:574 |
| all | A `pkg-config` binary | pycairo build | `Did not find pkg-config` | V (Mac) | u3v:573 |
| all | Only one process per camera | — | `LIBUSB_ERROR_ACCESS` → `DeviceBusy` | V | ids:183 |
| macOS | `brew install aravis pkgconf cairo`; 3.12 venv; pycairo; PyGObject | — | — | V (2026-10-22; PyGObject 3.58.1, pycairo 1.29.2) | u3v:563-571, README:37 |
| macOS | No `GI_TYPELIB_PATH`, `DYLD_*` or USB permissions | Homebrew paths are compiled in; no kernel driver claims class EF/02/01 | — | V (typelib), A (the rest) | u3v:571-584 |
| macOS | Xcode Command Line Tools | C compiler for PyGObject | — | A | u3v:575 |
| macOS | Alternative: Homebrew `pygobject3` with python@3.14/3.15 and `--system-site-packages` | Skips the build | Can't share a venv with PySpin | A | u3v:558 |
| Ubuntu 24.04 | A: `apt install gir1.2-aravis-0.8 libaravis-0.8-0 aravis-tools-cli python3-gi`, then a `--system-site-packages` venv. B: `apt install gir1.2-aravis-0.8 libgirepository-2.0-dev libcairo2-dev pkg-config python3-dev gcc`, then pycairo and PyGObject from pip. | — | — | A (no run) | u3v:602-612 |
| Ubuntu 22.04 | Pin `PyGObject<3.51` (glib 2.72) | — | Build fails | A; the version boundary is ambiguous | u3v:613-614 |
| Fedora | Aravis isn't in Fedora's repos; build from source or use COPR `emmanuelp/Aravis` | — | — | A (packaging), V (source build) | u3v:619 |
| Fedora | After a `/usr/local` build: `/usr/local/lib64` into `ld.so.conf.d` + `ldconfig`, and `GI_TYPELIB_PATH=/usr/local/lib64/girepository-1.0` (or `--prefix=/usr`) | Fedora doesn't search `/usr/local/lib64` | `Namespace Aravis not available` | V (Asahi, 2026-10-22; `--prefix=/usr` 2026-11-04) | u3v:619-640 |
| Fedora | `dnf install gcc pkgconf-pkg-config python3-devel cairo-devel cairo-gobject-devel gobject-introspection-devel` (`python3.12-devel` for 3.12) | PyGObject build | pycairo "can't find Python" | V (2026-10-23, Python 3.14); which packages are strictly needed is U | u3v:642-649 |
| Linux | udev rule: Aravis's `aravis.rules` (per-vendor lines, or the generic USB3 Vision class rule) | Non-root access | **Silent**: Aravis skips the camera and logs only `Failed to open USB device` | V (Fedora, 2026-10-23: FLIR hidden until it was installed) | u3v:654-668 |
| Linux | `usbfs_memory_mb=1000`, persistently (`/etc/modprobe.d` or the kernel command line) | Default 16 MB is less than one frame | Incomplete frames only | V (Fedora, 2026-10-23); marked A in ids:20 and u3v:673 | u3v:477, u3v:670-673 |
| Windows | MSYS2 only; conflicts with IDS's kernel driver | — | — | Never tried | u3v:22, u3v:816 |

## GenTL (`genicam` + vendor producer)

| OS | Step | Why | When it's missing | Status | Source |
|---|---|---|---|---|---|
| all | `[gentl]` → genicam ≥1.6. Wheels only, cp310–cp314: no Intel macOS, no cp315. GenICam licence. | — | No wheel | V (PyPI) | u3v:839 |
| all | Vendor producer on `GENICAM_GENTL64_PATH` (folder or `.cti`), or `--producer` / `producer=` | Discovery | `ImportError` only when no producer works; a broken one is skipped with a warning | V | u3v:13, u3v:62 |
| all | A vendor's producer opens only that vendor's cameras: FLIR's for FLIR, IDS peak's for IDS | — | Camera not listed | V | u3v:25, u3v:810 |
| macOS | Spinnaker installs `/usr/local/lib/spinnaker-gentl` and sets `GENICAM_GENTL64_PATH` | FLIR producer | — | V (2026-10-22). How it sets the variable is U. | u3v:314 |
| macOS | IDS has no macOS producer; use Aravis for the IDS | — | — | V | u3v:20 |
| Linux | IDS peak 26.06: apt (needs **IDS webstore credentials** in `/etc/apt/auth.conf.d/`) or the archive (`LD_LIBRARY_PATH`, `GENICAM_GENTL64_PATH=…/lib/<arch>/ids-peak/cti`) | IDS producer | — | A (apt); archive used on Asahi 2026-10-22, steps not recorded | u3v:794-802 |
| Linux | Name `ids_u3vgentl.cti` itself, not the cti folder | The proxy producer beside it loads the camera twice | "opening failed with an exception on close" | V (Asahi, 2026-10-22) | u3v:470 |
| Linux | IDS's `ids_install_udev_rule.sh` and `ids_set_usb_mem_size.sh`; usbfs 1000 | Permissions, frame size | As for Aravis | V (the IDS rule was in effect on Fedora) | u3v:667-672 |
| Linux | ASMedia controllers: `U3vStreamChannelTransferRequestCount = 1` | Known XCP issue | — | A | u3v:821 |
| Linux | FLIR's producer on Linux | — | — | **Not documented** | — |
| Windows | IDS peak installer (includes the U3V driver and `ids_u3vgentlk.cti` under `C:\Program Files\IDS\ids_peak\…`) | — | — | V (ran 2026-10-23); whether it sets the env var is A | u3v:805-807, ids:231 |
| Windows | FLIR producer: `C:\Program Files\FLIR Systems\Spinnaker\cti64\vs2015\FLIR_GenTL_v140.cti` | — | — | V (2026-10-22 onward); how it was located is U | u3v:457 |
| Windows | IDS's kernel driver claims VID 1409, so libusb tools can't open IDS cameras without a Zadig rebind | — | — | A | u3v:815 |

## gphoto2

| OS | Step | Why | When it's missing | Status | Source |
|---|---|---|---|---|---|
| macOS, Linux | `[gphoto2]` (the wheel bundles libgphoto2) | — | `ImportError` naming the extra | V (Linux aarch64 2026-10-20, Mac 2026-10-29/11-10) | gphoto2:8-39 |
| macOS | Quit Image Capture and Photos, run `killall -9 ptpcamerad` **once**, then open at once | The daemon claims every camera | `-53` → `DeviceBusy` (message names the fix). Repeated kills wedge the port (`-10`, about 25 s). | V (symptom and fix used); the doc still marks the fix A | gphoto2:77-101 |
| Linux | Unmount in the file manager, or stop `gvfs-gphoto2-volume-monitor` | GVFS mounts cameras | `-53` → `DeviceBusy` | A (never seen in the lab) | gphoto2:103-108 |
| Linux | USB permissions or udev for cameras | — | — | **Not documented** (U; whether the bench ran as root isn't stated) | — |
| Windows | Unsupported (the extra skips gphoto2 but still installs Pillow) | — | `ImportError` "isn't available on Windows" | V | gphoto2:38 |
| all | Camera: mode dial on M; AF-S and a motorised lens for focus | Writable exposure; focus drive | `manualfocusdrive` fails with `-1` after about 3.7 s | V / A | gphoto2:473-492 |

## BrainStem (Acroname USBHub3p)

| OS | Step | Why | When it's missing | Status | Source |
|---|---|---|---|---|---|
| all | `[acroname]` → brainstem ≥2.12 (written against 2.12.5) | — | `ImportError` naming the extra | V (Mac 2026-10-16) | acroname:45-79 |
| Linux | The distro must be one the SDK bundles (Ubuntu 18–24.04, Debian 11/12) or happen to load | Native library | `ImportError: This Linux platform/architecture is not supported` | A; loaded on "Fedora" 2026-10-23 | acroname:63-96 |
| Linux | udev rule `SUBSYSTEM=="usb", ATTRS{idVendor}=="24ff", MODE="0666"` as `99-brainstem.rules`, reload, replug | Non-root access | **Silent**: "No USBHub3p hubs found." | V (Fedora, listing only; control on Linux unchecked) | acroname:81-97 |
| Windows | Microsoft VC++ 2015+ redistributable, then restart | Native library | `ImportError` "could not load its native library" | A (Windows untested) | acroname:67-72 |

## BLE (Foldio360, bleak)

| OS | Step | Why | When it's missing | Status | Source |
|---|---|---|---|---|---|
| all | `[foldio360]` → bleak ≥3.0.2 | — | `ImportError` | V (Mac 2026-10-16) | foldio360:714 |
| all | Close the phone app or turn off its Bluetooth | One central at a time | The turntable doesn't advertise, so it isn't listed | V | foldio360:64-66 |
| all | A Bluetooth adapter | — | `DeviceError` from discover | A | foldio360:627 |
| macOS | Bluetooth permission in System Settings > Privacy & Security > Bluetooth (for the terminal or IDE?) | — | **Silent** empty scan; the driver prints a hint | A (no run without it); which app needs it is U | foldio360:78-81 |
| macOS | Addresses are per-host CoreBluetooth UUIDs; run `el-devices foldio scan` on each host | — | — | V | foldio360:41-46 |
| Linux, Windows | Nothing documented (BlueZ, groups, MAC addressing) | — | — | U | foldio360:691 |

## pyusb + libusb (Brother PT-1950/1960)

| OS | Step | Why | When it's missing | Status | Source |
|---|---|---|---|---|---|
| all | `[usb]` → pyusb ≥1.2.1, plus system libusb 1.0: `brew install libusb`, `apt install libusb-1.0-0`, `dnf install libusb1` | pyusb backend | `ImportError` listing the three commands | V (Mac, Fedora 2026-12-07). The package names appear only in the code's error message and README:41. | ptouch.py:310 |
| macOS | Nothing else; the driver also looks in Homebrew's lib folders | ctypes doesn't search Homebrew | — | V (default path); the fallback is U | pt-1950:392 |
| Linux | udev rule `…idVendor=="04f9", ATTRS{idProduct}=="2019", MODE="0666", TAG+="uaccess"` as `70-brother-ptouch.rules`; the doc says this track's shipped rules replace it | Non-root access; reading the serial | "no permission … install the udev rule for 04f9:2019"; serial "unreadable (see the udev rule)" | V (Fedora 2026-12-07) | pt-1950:399-426 |
| Linux | `usblp` is detached automatically (not reattached); optionally `blacklist usblp` | Printer-class binding | — | V (detach), A (blacklist) | pt-1950:428 |
| Linux | Remove any CUPS queue (`lpstat -v`, `lpadmin -x`) | CUPS can hold the interface | `DeviceBusy` "usually CUPS" | V (Fedora adds no queue); A (otherwise) | pt-1950:434 |
| Windows | Unsupported: Brother's driver holds the printer (issue #60) | — | "Windows isn't supported yet" | A | pt-1950:396 |

## Serial (MISHA, XLC2, X-Carve via pyserial)

| OS | Step | Why | When it's missing | Status | Source |
|---|---|---|---|---|---|
| all | `[serial]` → pyserial ≥3.5 | — | `ImportError` | V | pyproject:33 |
| all | Don't run port-probing tools; close `screen`/`minicom` | Opening resets Arduino boards and GRBL (loses homing); the advisory lock isn't honoured | `Could not exclusively lock port … [Errno 35]` | V (Mac) | misha:254, xlc2:229 |
| all | **MISHA:** name the CP2102N bridge `MISHA_<8 hex>` with Simplicity Studio **5** Xpress Configurator. Leave VID/PID `10C4:EA60`; **don't lock**. Letters, digits and `_` only. | Discovery matches the serial without opening ports. pyserial on Windows drops serials with other characters. | Panel not listed (Windows: `SER= LOCATION=…`) | V (2026-10-13; underscore rule 2026-11-23). Two panels still have hyphens. | misha:83-122 |
| all | **MISHA:** firmware ≥2.0.0 (Arduino IDE, or arduino-cli `arduino:avr:nano:cpu=atmega328`; libraries SoftPWM, Adafruit MCP23017). The 9 V supply must be on. | Driver floor; the bridge runs on USB power | Refused; "no MISHA answered" | V (version and supply); arduino-cli flashing U | firmware/misha/README, misha:250 |
| macOS | arduino-cli on Apple Silicon needs Rosetta (`softwareupdate --install-rosetta`) | AVR toolchain is x86 | — | A | firmware/misha/README:28 |
| all | **XLC2:** firmware ≥2.0.0 (2.1.0 for unit ID; library Adafruit DotStar; maybe `cpu=atmega328old`); then `el-devices xlc --set-id XLC2-NN`. Don't reflash rigs still on pgs-scan. | USB descriptors don't identify units | `(no ID)`; pgs-scan: `Invalid handshake response` | V (Mac, 2026-11-18); arduino-cli untried | xlc2:16-40, 234-277 |
| all | **X-Carve:** FTDI serial contains `XCONTROLLER`; `$10` includes MPos (bit 0); soft limits on | Discovery; position reports | Every move times out | V on one unit; other units U | xcarve:18-105 |
| macOS | No drivers needed (CP210x, FTDI and the XLC2's CDC are built in) | — | — | V | misha:53, xlc2:49, xcarve:18 |
| Linux | `sudo usermod -aG dialout $USER`, then **reboot** (relogging may not be enough), check with `id`. Arch uses `uucp`; **Fedora isn't covered**. | `/dev/ttyUSB*` is `root:dialout` | Permission denied | V (MISHA 2026-11-23; distro not named), A (X-Carve); **XLC2 has no Linux notes** | misha:61-71, xcarve:36-42 |
| Ubuntu | `sudo apt remove brltty` | Claims `10C4:EA60` and `0403:6001` as braille displays | Port vanishes right after it appears | A | misha:72, xcarve:39 |
| Windows | **MISHA:** Silicon Labs CP210x Universal Windows Driver, then replug | No in-box driver | Panel in "Other devices", no COM port | V (2026-11-23) | misha:76-81 |
| Windows | **XLC2:** in-box CDC driver; needs library ≥0.3.1 | — | `DeviceNotFound`, garbled replies | V (2026-11-02) | xlc2:68-131 |
| Windows | **X-Carve:** FTDI driver | — | — | **Not documented** | — |

## OpenCV viewer

| OS | Step | Why | When it's missing | Status | Source |
|---|---|---|---|---|---|
| all | `[viewer]` → opencv-python ≥4.8 (not in `[all]`) | `el-devices preview` | The `preview` subcommand isn't listed | V | guide:332, CLAUDE.md:39 |

## Unmerged: VIS-NIR MISHA (`misha-visnir_20261207`)

These steps join the serial rows above once that branch merges:

- **Naming:** a VIS-NIR panel's serial is `MISHA_VISNIR_<8 hex>`, with optional product string `MISHA LED Panels (VIS-NIR)`. `MishaLight` skips serials containing `VISNIR`.
- **Firmware:** VIS-NIR panels need firmware 2.1.0 built with `MISHA_LED_SET_VISNIR`. In the IDE, uncomment the define. With arduino-cli, add `--build-property compiler.cpp.extra_flags=-DMISHA_LED_SET_VISNIR`.
- **After flashing:** check `ID`. Firmware for the wrong LED set lights the wrong LEDs.
- **Status:** named, flashed and seen by `el-devices discover` on 2026-12-08 (that track's Task 4.1). The remaining hardware runs are owed.

## USB IDs the shipped rules have to cover

| VID[:PID] | Device | Linux access today |
|---|---|---|
| `1e10` | FLIR/Point Grey cameras | Spinnaker's `40-flir-spinnaker.rules` (`flirimaging` group, A), or Aravis's rule (V) |
| `1409` | IDS cameras | IDS peak's script (V), or Aravis's rule |
| `2676`, `199e`, `2ba2`, `2e03`, `1421`, `2bdf` | Basler, TIS, Daheng, Dahua, Omron Sentech, Hikrobot (in `aravis.rules`; not lab hardware) | — |
| class `EF/02/01`, interface `ef0500` | Any USB3 Vision camera | Aravis's generic rule (A) |
| `24ff` | Acroname | Lab rule, `MODE="0666"` (V) |
| `04f9:2019` | Brother PT-1950/1960 | Lab rule, `MODE="0666"` + `uaccess` (V) |
| `04b0` (Nikon) | Z7 II | **None documented**; the VID isn't recorded in the docs |
| `10c4:ea60`, `0403:6001`, `04d9:b534`, `1a86:7523` | Serial bridges | Through the `dialout` group, not udev |

Linux permissions currently use three styles: `MODE="0666"` alone, `0666` with `uaccess`, and a group (`flirimaging`, `dialout`).

## Contradictions and stale text to fix in Phase 4

1. **The `usb3-vision.md` Backends table (u3v:18-22) is stale.** FLIR cameras fully passed on Fedora through Aravis, and GenTL has run on Windows with both producers. `ids:16-17` likewise says GenTL is untried on Windows and that Aravis gets incomplete frames; both are superseded.
2. **`spinnaker.md`'s Windows section is still "unverified"**, yet the Windows rig runs Spinnaker.
3. **usbfs is verified (u3v:477), but marked A** at u3v:673 and ids:20. Teledyne describes the default as "2MB", while Aravis and the kernel say 16 MB.
4. **`GENICAM_GENTL64_PATH`:** some places say put the folder in it, others the `.cti` file (the IDS proxy fix). The guides need one rule.
5. **`ptpcamerad` fix is marked A** in gphoto2:94-96, though it was used on 2026-10-29.
6. **Acroname:** the driver's error says to install "Acroname's udev rules", while the doc gives the lab's own rule. The doc header also omits the Fedora run.
7. **Spinnaker's macOS recipe** installs the package from git, while README says to install from PyPI. `tech-stack.md:37` (git tags, "PyPI later") is stale too.
8. **README omits** the `[viewer]` extra in its extras table, and the Spinnaker 3.12 and SDK ≥4.4.0 limits.
9. **`tech-stack.md`** describes a `docs` group and a docs workflow that don't exist yet. This track adds them.
10. **MISHA firmware README** says the IDE is "for your windows computer", but the lab flashes from macOS.

## What a guide can't be written from yet

Each of these gets researched and settled in that platform's walkthrough (Phase 5), or the guide marks it unchecked:

- **Ubuntu:** nothing has been run on Ubuntu for any backend.
- **Fedora x86_64:** no run is tied to it. Spinnaker on Fedora or arm64 has no notes. FLIR's GenTL producer on Linux is undocumented. Fedora's serial group isn't named.
- **Windows:** the Spinnaker and IDS peak install steps actually used on the rig weren't recorded, nor how the producers were found. The FTDI driver for the X-Carve, BLE, and BrainStem are untested on Windows.
- **Linux gphoto2 permissions:** no udev rule for the Z7 II, and Nikon's VID isn't recorded.
- **Linux BLE:** BlueZ setup and permissions, and MAC addressing, are undocumented.
- **macOS:** which app gets the Bluetooth permission; whether Spinnaker needs `pkgconf`; how Spinnaker sets `GENICAM_GENTL64_PATH`.

## Install steps outside the hardware docs (Task 4.6 moves them)

- **`README.md`:**
  - 13-30: install and extras table.
  - 32-46: Spinnaker, Aravis, libusb and GenTL setup.
  - 72: `[viewer]`.
  - 78-101: dev setup. This stays, since it's for contributors.
- **`docs/guide.md`:**
  - 148-150: missing-SDK `ImportError`.
  - 270-272: the Windows clock.
  - 332-335: `[viewer]`.
  - 409-410: USB 3 warning.
  - 645: `simulate` as an install check.
- **`docs/preview.md`:**
  - 175-178: SpinView.
  - 283-284: `ptpcamerad`.
- **`conductor/tech-stack.md`:**
  - 5: Python constraints.
  - 13-22: the dependency table's install notes.
- **`CLAUDE.md`:**
  - 38: manual installs.
  - 46: Python constraints. These are agent context; keep them short and link to the guides.
