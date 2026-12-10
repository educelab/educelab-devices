# Setup Design

The `docs/setup/` layout (Task 1.2), the decisions Task 1.3 needs from the maintainer, and the `el-devices setup` interface (Task 1.4). The facts behind this design are in [setup-inventory.md](./setup-inventory.md).

## `docs/setup/` layout (Task 1.2)

```
docs/setup/
  index.md      start here, plus the backend × OS matrix
  macos.md      macOS arm64
  fedora.md     Fedora x86_64 and Asahi arm64 (content tabs where they differ)
  ubuntu.md     Ubuntu LTS
  windows.md    Windows 10/11
```

**`index.md`:**
1. Pick your platform page.
2. Install the package with the extras you need.
3. Run `el-devices setup check`.

Then the matrix: one row per backend, one column per platform. Each cell says *supported* (with the Python versions and a last-checked date), *unchecked* (with the reason) or *not supported* (with the reason, linked).

**Platform pages** are followed top to bottom and have the same shape:

1. **Before you start:** Python, a venv, and `pip install "educelab-devices[...]"`.
2. **Machine prep (Linux):** `el-devices setup install-rules` (udev rules and usbfs memory), the serial group, and a reboot. It comes once, before the backends, because every USB backend relies on it.
3. **One section per backend**, always in this order: Spinnaker, Aravis, GenTL, gphoto2, BrainStem (Acroname), serial devices (MISHA, XLC2, X-Carve), Bluetooth (Foldio360), USB printers (PT-1950/1960), and the preview viewer. A backend the platform doesn't support gets one line saying why, with a link.

**Each backend section:**

```markdown
## Aravis {#aravis}

Devices: USB3 Vision cameras (FLIR CM3, IDS U3-36P0XCP).

### Install
1. ...numbered steps, copy-pasteable...

### Check
`el-devices setup check --backend aravis`, then `el-devices genicam --backend aravis`.

### If something's missing {#aravis-problems}
| What you see | Cause | Fix |
```

Every heading has an explicit, stable anchor (`{#aravis}`, `{#machine-prep}`, `{#usbfs}`, and so on), so `setup check` can link to the exact section. Anchors are spelled the same on every platform page.

The hardware docs keep the facts and the reasons, and link to these sections for the steps.

## Decisions (Task 1.3)

The maintainer accepted all four on 2026-12-08:

1. **Where the shipped files live:** `src/educelab/devices/app/_files/`, read with `importlib.resources`. They're data for a CLI command, not part of the device API, so a new top-level `setup` subpackage would sit oddly beside the hardware-type subpackages.
2. **udev permission style:** `MODE="0666"` only. Rigs are lab machines, and some run headless or over SSH, where `uaccess` gives nothing. `uaccess` adds nothing alongside `0666`. The PT-1950 rule you verified uses both. A dedicated group would need a `usermod` and a reboot, like `dialout`.
3. **gphoto2:** one rule per vendor for the lab's bodies: Nikon `04b0` now, Canon `04a9` when one arrives. Generated per-model rules come from libgphoto2's camera list, which the wheel bundles but doesn't expose as a file. They'd be long and need regenerating.
4. **Vendor list:**
   - FLIR `1e10`, IDS `1409`, Acroname `24ff`, Brother `04f9:2019`, Nikon `04b0`.
   - Aravis's other USB3 Vision vendors, which the spec asks for: Basler `2676`, TIS `199e`, Daheng `2ba2`, Dahua `2e03`, Omron Sentech `1421`, Hikrobot `2bdf`.
   - Not the generic USB3 Vision class rule: it's untested, and it overlaps the per-vendor lines.
   - Serial bridges stay with the `dialout` group: no udev lines for `10c4:ea60`, `0403:6001`, `04d9:b534` or `1a86:7523`.

## `el-devices setup` (Task 1.4)

### Subcommands

```
el-devices setup check [--backend NAME]...   what's present and what's missing
el-devices setup install-rules               Linux: install the udev and usbfs files
```

Backend names are the ones `el-devices discover` prints: `acroname`, `aravis`, `foldio360`, `gentl`, `gphoto2`, `misha`, `ptouch`, `spinnaker`, `xcarve`, `xlc`. `--backend` may be repeated.

**`setup check` never opens a device.** Opening a serial port resets Arduino boards and the X-Carve's controller, and opening a camera can fight another program for it. It only imports SDKs, reads files, environment variables and sysfs, and lists ports or processes.

### What `check` reports

```
aravis: ready
  ok    PyGObject 3.58.1
  ok    Aravis 0.8.36
gphoto2: not installed
        fix: pip install "educelab-devices[gphoto2]"
spinnaker: not ready
  ok    Python 3.12
  FAIL  Spinnaker SDK 4.2.0.46 is installed; 4.4.0 or newer is needed
        fix: https://educelab.github.io/educelab-devices/setup/fedora/#spinnaker
  FAIL  needs the machine fixes below

machine:
  ok    udev rules in /etc/udev/rules.d/70-educelab-devices.rules
  ok    usbfs_memory_mb is 1000
  FAIL  1 USB device(s) can't be opened by lab:
          FLIR 1e10:3300 at /dev/bus/usb/002/004
        fix: el-devices setup install-rules
             https://educelab.github.io/educelab-devices/setup/fedora/#machine-prep
```

The output is ASCII only, because Windows consoles with legacy code pages can't print ✓ and ✗. Without `--backend`, the machine section covers only installed backends.

- Each backend is **ready**, **not ready**, **not installed** (its Python package is absent) or **not supported** (on this OS or Python).
- A problem line names the exact fix: a command, or a link to a guide section. Links point to the published site, so they work from a pip install with no checkout. The base URL is one constant.
- **Machine checks**, each run only where it applies:
  - `usbfs_memory_mb` (Linux);
  - known-vendor devices this user can't open (Linux, from sysfs and `/dev/bus/usb` access);
  - whether the shipped rules file is installed (Linux);
  - serial group membership (Linux);
  - `ptpcamerad` running (macOS).

### Which backends are checked, and exit codes

- **Without `--backend`:** every backend is checked, and those not installed are listed as such. Exit 1 if an installed backend, or a machine check that one of them needs, has a problem. Otherwise exit 0.
- **With `--backend`:** only those backends, plus the machine checks they need. Exit 1 unless every one is ready. A requested backend that isn't installed counts as not ready.
- **Exit 2:** usage errors (argparse).

### Checks per backend

| Backend | Checks |
|---|---|
| spinnaker | Python is 3.12; PySpin imports; library version ≥4.4.0 (`System.GetLibraryVersion()`); on Linux, the user can open FLIR devices |
| aravis | `gi` imports; `Aravis 0.8` typelib found (`GI_TYPELIB_PATH` named if set); library loads; udev and usbfs (Linux) |
| gentl | `genicam` imports; each producer on `GENICAM_GENTL64_PATH` is listed and loaded, naming any that fail (and warning about IDS's proxy beside `ids_u3vgentl.cti`); udev and usbfs (Linux) |
| gphoto2 | Not supported on Windows; `gphoto2` imports (version); `ptpcamerad` (macOS); Nikon devices openable (Linux) |
| acroname | `brainstem` imports, naming the native-library failure (`OSError`) and the distro failure separately; `24ff` openable (Linux) |
| misha, xlc, xcarve | `serial` imports; serial group (Linux); the matching ports are listed **without opening them** (MISHA: unnamed CP2102N bridges are flagged) |
| foldio360 | `bleak` imports. The Bluetooth permission and the adapter can't be checked without scanning, so it prints a pointer to the guide. |
| ptouch | `usb` imports; libusb found (`NoBackendError`); `04f9:2019` openable (Linux) |

### `install-rules`

- **One file, installed whole.** There's no per-category selection: a rule for hardware that isn't attached does nothing. Revisit if rules for the generic serial bridges are ever added.
- **Linux only.** On macOS and Windows it says nothing is needed or possible there and exits 1.
- **As root**, it writes:
  - `/etc/udev/rules.d/70-educelab-devices.rules`;
  - `/etc/modprobe.d/educelab-devices-usbfs.conf` (`options usbcore usbfs_memory_mb=1000`);

  then it runs `udevadm control --reload-rules` and `udevadm trigger`, writes 1000 to `/sys/module/usbcore/parameters/usbfs_memory_mb` so the setting takes effect now, and says to replug devices.
- **Without root**, it writes nothing, prints the exact command (`sudo /full/path/to/el-devices setup install-rules`, with the full path because `sudo` drops the venv from `PATH`) and exits 1.
- **If the files are already up to date**, it says so and exits 0.

### `discover` hint

On Linux, after the backend listing, if any attached known-vendor device can't be opened, `discover` adds:

```
1 attached device from a known vendor can't be opened by this user (FLIR 1e10:3300).
Run `el-devices setup check` for the fix.
```

Otherwise it prints nothing extra.

### Testing seams

The checks read the machine through one small object that holds:
- the platform and Python version;
- the environment variables;
- a filesystem root (for sysfs, `/dev`, `/etc` and `/proc`);
- an import function;
- the current user's groups;
- a process lister;
- a command runner (for `udevadm`).

Tests pass fakes for each, so nothing needs root or a device.
