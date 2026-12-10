# Implementation Plan: Documentation Site and Machine Setup

**Track ID:** docs-site_20261012
**Spec:** [spec.md](./spec.md)
**Created:** 2026-10-12 (setup scope merged in 2026-10-23)
**Status:** [x] Complete (merged as #77, 2026-12-10)

## Overview

First the setup steps scattered through the docs are collected into one inventory, and the open design questions are settled. Then the shipped files and `el-devices setup` are built test-first. The guides are written against them, and each is followed on a real machine. Last, the site is built and published, with the guides as a section. PR #12 (usb3-vision-camera_20261021) has merged.

**Phase sign-off:** the maintainer approved Phase 1 and waived the stops between later phases (2026-12-08: "Continue as far as you can without me"). Each phase still ends with the suite, Ruff and format passing. Anything that needs the maintainer goes under "Owed to the maintainer" below, to be done together at the end. That covers machines and hardware, reviews, GitHub Pages, and approving the wording of the Task 7.4 rule.

## Owed to the maintainer

- **Phase 2, Linux machine (Fedora 45, 2026-12-09):**
  - Done: `install-rules` ran without root (it printed the sudo command) and with it. It needs the full `sudo "$VIRTUAL_ENV/bin/python" -m …` form, since `sudo` can't see the venv. `usbfs_memory_mb` reads 1000, including after a reboot. `usbcore` is built in. `udevadm verify` on the rules file reports no errors.
  - Done: a FLIR camera, the Acroname hub and the PT-1950 open without root on Fedora 45 (2026-12-10).
- **Task 7.4, wording approved 2026-12-09 and added to `CLAUDE.md` and `workflow.md`** (kept here for reference):
  - `CLAUDE.md`, a new bullet after "Setup guides":
    > **Docs site:** Update the docs site once the work is done, as the last step before a track or PR closes, rather than while it's under way. Review what the change touched: the setup guides and their matrix, `docs/basics.md` and the device pages, the hardware docs, `docs/reference/` for new public classes or modules, and `mkdocs.yml`'s `nav` for new pages. Then run `zensical build --strict`.
    > **Knowledge vs evidence.** Device pages (`docs/hardware/<model>.md`) state what we know about a device: identity, hazards, behavior, limits, settings, unknowns. State each fact once, keep its evidence label (verified, assumed, unknown) on the claim it qualifies, and link to other pages instead of repeating it. Logs, traces, per-run results and exploratory notes that support a claim go in `docs/evidence/<model>.md`, which is excluded from the published site (`exclude_docs` in `mkdocs.yml`). Date each result with its setup, since throughput and timing depend on link speed, camera and on-camera settings. A new result that differs from a recorded one is added to the evidence page with its conditions, and the device page changes only if the settled fact does. Indent nested lists four spaces and put a blank line before every list and code block.
  - `conductor/workflow.md`, a new step at the end of "Branches and pull requests":
    > Before the track's PR is opened, and again before it merges, review the docs site as `CLAUDE.md` ("Docs site") describes.
- **Follow-up track, evidence split:** move run logs, traces and exploratory results out of the ten hardware pages into `docs/evidence/<model>/YYYY-MM-DD-topic.md` (one file per run, append-only), excluded from the build, and leave the settled facts with links. Filed as #76. Related to #75 (long pages) and note it makes the conflicting-figure questions (e.g. 190.9 vs 180.864 MB/s) moot on the site.
- **Phase 4:** review the guides (`docs/setup/`), and the hardware docs' moved sections.
- **Phase 6:** review the site with `zensical serve`.
- **Task 7.2:** enable GitHub Pages with the Actions source (Settings > Pages). The README link is dead until then.
- **Phase 3, the same Linux machine:**
  - Done: before `install-rules`, `setup check` and `discover` named the devices this user couldn't open. After it, `setup check` reported nothing missing.
  - Not available: a user outside `dialout` to try.
- **Code review of `src/` and `tests/` (2026-12-10):** `/code-review high --fix`, `/ux-writing` and `/simplify` ran on the setup check, `install-rules` and `discover` changes, and their fixes are committed.
  - A missing or different udev rules file is now a note, not a failure. A known device that can't be opened is still a failure.
  - `el-devices discover --verbose` says why a backend isn't set up. Without it, `discover` only names those backends.
  - Larger refactors from `/simplify` (a shared import helper, one backend registry, generating the rules file) were left out on purpose.

## Phase 1: Inventory and design

Collect every setup step that exists today and settle the spec's open questions.

### Tasks

- [x] Task 1.1: Inventory the setup steps for each backend and OS from `README.md`, `docs/guide.md`, `conductor/tech-stack.md` and every `docs/hardware/*.md`. For each step, record what it is, why it's needed, how a missing step shows up, and whether it has been verified. Keep the inventory in the track as `setup-inventory.md`.
  - [setup-inventory.md](./setup-inventory.md). Nothing has run on Ubuntu, and no run is tied to Fedora x86_64. The Windows rig's Spinnaker and IDS peak installs weren't recorded.
- [x] Task 1.2: Draft the `docs/setup/` layout: an index with the backend × OS matrix, one page per platform, and a common shape for each backend's section.
  - [setup-design.md](./setup-design.md#docssetup-layout-task-12).
- [x] Task 1.3: Decide, with the maintainer:
  - where the shipped files live in the package;
  - udev `MODE="0666"` vs `TAG+="uaccess"`;
  - gphoto2 rules per vendor vs generated per model;
  - the full vendor ID list.

  Record the decisions in this plan.
  - Decided 2026-12-08:
    - **Files:** in `src/educelab/devices/app/_files/`, read with `importlib.resources`.
    - **Permissions:** `MODE="0666"` only, no `uaccess`.
    - **gphoto2:** one rule per vendor. Nikon `04b0` now, Canon `04a9` when a body arrives.
    - **Vendors:** FLIR `1e10`, IDS `1409`, Acroname `24ff`, Brother `04f9:2019`, Nikon `04b0`, plus Aravis's other USB3 Vision vendors (Basler `2676`, TIS `199e`, Daheng `2ba2`, Dahua `2e03`, Omron Sentech `1421`, Hikrobot `2bdf`).
    - **Left out:** the generic USB3 Vision class rule, and serial bridges, which stay with the `dialout` group.
    - **One rules file**, always installed whole. There's no per-category selection, because a rule for absent hardware does nothing. Revisit if rules for the generic serial bridges are ever added: then `install-rules --backend` would make sense.
- [x] Task 1.4: Design the `el-devices setup` interface: the subcommands, what a check reports, the exit codes, and how a check names the guide section that fixes it.
  - [setup-design.md](./setup-design.md#el-devices-setup-task-14). `setup check` never opens a device. Fix links point to the published site.

### Verification

- [x] The maintainer has reviewed the inventory, the layout and the decisions (2026-12-08).

## Phase 2: Shipped setup files

### Tasks

- [x] Task 2.1: Write tests that the rules file covers every listed vendor ID and parses as udev rules, and that the `modprobe.d` file sets `usbfs_memory_mb=1000`.
  - `tests/test_setup_files.py`. The rules must match `app/_usb.py`'s `KNOWN_DEVICES` exactly, which `setup check` also reads. `udevadm verify` runs where it exists (systemd 254+).
- [x] Task 2.2: Add the udev rules and `modprobe.d` files as package data, and confirm they're in a built wheel.
  - **Deviation: `tmpfiles.d`, not `modprobe.d`.** Fedora and Ubuntu build `usbcore` into the kernel, which never reads `modprobe.d` options for it. A `tmpfiles.d` line writes the sysfs parameter at every boot either way. (A; check `modinfo usbcore` on the Linux run.)
  - **Deviation: `ATTR`, not the docs' `ATTRS`.** `ATTRS{idVendor}=="24ff"` also matches parent devices, so every device plugged into an Acroname hub would become world-writable.
  - Both files are in the wheel (`educelab/devices/app/_files/`).
- [x] Task 2.3: Write tests for `el-devices setup install-rules`:
  - it writes the files and reloads udev as root;
  - without root it prints the `sudo` command and writes nothing;
  - it refuses on macOS and Windows.

  Use a fake filesystem root and a fake command runner.
  - `tests/test_setup_install_rules.py`, against `tests/fakes/machine.py`. The design's testing seam is `app/_machine.py`'s `Machine`.
- [x] Task 2.4: Implement `install-rules`.
  - `app/setup.py`.
    - Without root it prints `sudo <venv python> -m educelab.devices setup install-rules`: the venv's Python, because `sudo` drops the venv from `PATH`.
    - A machine that's already set up needs neither root nor any change.
    - It writes 1000 to the live usbfs parameter unless that's already 1000 or 0 (unlimited).

### Verification

- [x] Suite, Ruff and format pass (2026-12-08: 3974 passed).
- [x] `install-rules` works on a Linux machine, and the devices it covers open without root. Confirmed on Fedora 45 with a FLIR camera, the Acroname hub and the PT-1950.

## Phase 3: `el-devices setup check`

### Tasks

- [x] Task 3.1: Write tests for each check against fakes:
  - a fake import of each SDK, which succeeds, fails or comes with the wrong Python version;
  - Aravis typelib and library loading;
  - GenTL producers on `GENICAM_GENTL64_PATH`, including one that fails to load;
  - a fake sysfs tree with readable and unreadable devices from known vendors;
  - `usbfs_memory_mb`;
  - serial group membership;
  - `ptpcamerad` running on macOS.
  - `tests/test_setup_check.py`.
- [x] Task 3.2: Implement the checks and `setup check [--backend NAME]`, with the report and exit codes from Task 1.4.
  - `app/_checks.py`; `find_producers()` takes an environment now.
  - Changes from the design:
    - Without `--backend`, machine findings cover only installed backends (`ptpcamerad` doesn't matter without gphoto2).
    - A GenTL producer that fails is a note, since the driver skips it. It's a problem only when none loads.
    - Output is ASCII.
  - Tried on the lab Mac with real pyserial, bleak and pyusb.
- [x] Task 3.3: Write tests that `el-devices discover` mentions `setup check` when a device from a known vendor can't be opened, and stays quiet when everything is readable. Then implement it.
  - `tests/test_setup_discover_hint.py`.

### Verification

- [x] Suite, Ruff and format pass (2026-12-08: 4028 passed).
- [x] On the Fedora machine, `setup check` reports the missing rule before `install-rules` runs, and reports nothing missing after (2026-12-09).

## Phase 4: Setup guides

### Tasks

- [x] Task 4.1: Write `docs/setup/index.md`: the backend × OS matrix, which page to read, and `el-devices setup check` as the first step.
  - The matrix dates are the last time each backend worked on a lab machine of that platform. Each walkthrough adds its own date.
- [x] Task 4.2: Write the macOS arm64 guide.
- [x] Task 4.3: Write the Fedora guide, for x86_64 and Asahi arm64.
  - Spinnaker is "unchecked" on Fedora, because Teledyne's Linux installer installs Debian packages. FLIR cameras go through Aravis, as pgs-scan does.
  - The Aravis source-build dependency list is unconfirmed.
- [x] Task 4.4: Write the Ubuntu LTS guide.
  - The page says plainly that nothing on it has run on a lab machine.
- [x] Task 4.5: Write the Windows 10/11 guide.
  - `tests/test_setup_guides.py`: every anchor `setup check` links to exists on each page.
- [x] Task 4.6: Take the install steps out of the hardware docs, `README.md`, `docs/guide.md` and `conductor/tech-stack.md`, and link to the guides instead. The hardware docs keep the facts and the reasons.
  - Done by two agents (cameras; serial, USB and the rest), then reviewed. Hardware docs keep version checks and verified runs as facts, and link the guides' sections.
  - Steps they found only in the hardware docs went into the guides: `blacklist usblp`, Arch's `uucp` group, the `flirimaging` relogin, IDS's apt source, the macOS Aravis alternatives, the Silicon Labs download link.
  - Stale claims fixed on the way: Windows Spinnaker and GenTL are verified on the rig; usbfs at 1000 is verified on Fedora; Aravis on Linux works in async mode; a `GENICAM_GENTL64_PATH` entry can be a `.cti` file.
  - The drivers' install hints (Spinnaker, Aravis, GenTL, Acroname) now point at the setup guides or `el-devices setup install-rules`.
  - The Acroname and PT-1950 matrix dates come from hand-written `ATTRS` rules. The shipped `ATTR` rules are untested with either device (in the Phase 2 run).
- [x] Task 4.7: Update `CLAUDE.md`: setup steps go in `docs/setup/`, and a driver change isn't done until its setup steps are there.
  - A new "Setup guides" bullet. It also requires the backend to be covered by `setup check` and any Linux USB device by `_usb.py` and the rules.

### Verification

- [x] No install step is left outside `docs/setup/`. Verifying each guide on its platform is deferred to #71–#74 (2026-12-09).

## Phase 5: Platform walkthroughs

Manual, at each machine. Each run follows a guide end to end on a machine without that setup, ends with `el-devices setup check` clean and each backend's `el-devices` check passing, and puts a last-checked date in the matrix. Problems found are fixed in the guide, or in `setup check` when it missed them.

### Tasks

- [x] Task 5.1: Walk through the macOS arm64 guide. Moved to #71.
- [x] Task 5.2: Walk through the Fedora guide (x86_64 and/or Asahi arm64). Moved to #72.
- [x] Task 5.3: Walk through the Ubuntu LTS guide. Moved to #73.
- [x] Task 5.4: Walk through the Windows 10/11 guide. Moved to #74.

### Verification

- [x] Every row of the matrix has a last-checked date or is marked unchecked, with the reason.

The maintainer handed the walkthroughs to a student (2026-12-09), so they don't hold this track open. Each guide opens with a "Not yet verified" banner linking its issue (#71 macOS, #72 Fedora, #73 Ubuntu, #74 Windows). The student follows the page, fixes it, dates the matrix, removes the banner, and opens a PR that closes the issue.

## Phase 6: Site

### Tasks

- [x] Task 6.1: Add the `docs` dependency group.
- [x] Task 6.2: Write `mkdocs.yml` (Material theme, navigation with Setup, mkdocstrings) and `docs/index.md`.
  - Headings get GitHub-style anchors (`pymdownx.slugs.slugify`), so the docs' existing in-page links work both on GitHub and on the site.
  - Material for MkDocs reaches end of life on 2027-05-05, so the site builds with Zensical 0.1.6, its successor, instead (maintainer's call, 2026-12-08). Zensical reads `mkdocs.yml`; `zensical.toml` isn't needed yet. The maintainer picked the modern variant over classic after comparing them side by side. Checked: the API reference renders the same members, heading anchors are unchanged, and `--strict` exits 1 on a missing page or anchor.
- [x] Task 6.3: Add API reference pages for each subpackage.
  - `docs/reference/`: each subpackage's `__all__`, plus the drivers it doesn't export (`SpinnakerCamera`, `GPhoto2Camera`, `MishaLight`, `XLC2`, `PTouchPrinter`).
- [x] Task 6.5: Reorganize the site by device type (maintainer's request, 2026-12-09).
  - Top level: Home, Setup, Get started (a tutorial, then Basics), Cameras, Lights, Stages, Hubs, Printers, Hardware, Developers, API reference.
  - `docs/guide.md` is split: what every device shares went to `basics.md`, each role's details to its device page, simulated devices and writing a driver to `developers/`, and the roles table to the API reference. The camera pages moved into `docs/cameras/`, and the guide's preview section merged into `cameras/preview.md`.
  - Hardware is by category, with an overview page each (`docs/hardware/cameras.md` and so on); model files stay where they are, since drivers' error messages link them. The rules for writing hardware notes moved to `developers/hardware-notes.md`.
  - The ADRs are under Developers, with an index (`adr/README.md`).
  - New text: the tutorial, each device page's opening and example, and the overview pages. Every example was run against the simulated devices.
- [x] Task 6.4: Fix any strict-build warnings in the existing docs.
  - Links to files outside `docs/` (source, firmware) now go to GitHub. The strict build passes.

### Verification

- [x] `zensical build --strict` passes locally, and the maintainer has looked over `zensical serve` (2026-12-09: good for a start, changes expected).

## Phase 7: Publish

### Tasks

- [x] Task 7.1: Write `.github/workflows/docs.yml`: build on PRs, deploy from `main`.
  - Uses `zensical build --strict --clean` and the current Pages actions, all node24: `configure-pages@v6`, `upload-pages-artifact@v5`, `deploy-pages@v5`. Checkout and setup-python match `tests.yml`.
- [x] Task 7.2: The maintainer enables GitHub Pages with the Actions source (2026-12-09).
- [x] Task 7.3: Link the site from `README.md`, and document the docs commands in `CLAUDE.md`.
  - The README link stays dead until Pages is enabled (Task 7.2).
- [x] Task 7.4: Add the agent rule to `CLAUDE.md` and to the track lifecycle in `conductor/workflow.md`: once the work is done, review the docs site for updates as the last step before a track or PR closes. Don't keep the site in step during the work. Get the wording approved first.

### Verification

- [x] The site is live and the deploy job is green. (2026-12-10: the Docs run on the merge commit passed, and the site answers at the Pages URL.)

## Final Verification

- [x] All acceptance criteria met, except the live-site check after merge
- [x] Tests passing
- [x] Documentation updated
- [x] Ready for review

---

_Generated by Conductor. Tasks will be marked [~] in progress and [x] complete._
