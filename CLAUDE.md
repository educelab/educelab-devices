# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

`educelab-devices` is the basis for all hardware-interfacing projects at EduceLab. It consolidates the Python APIs for the lab's imaging hardware (cameras, lights, turntables, gantries, USB hubs, label printers) that were previously duplicated across projects such as `pgs-scan`. It installs as `educelab.devices` in the `educelab` namespace package. Licensed under AGPLv3.

Device APIs must stay simple and low-dependency so any consumer can wrap them (e.g. `pgs-scan` wraps devices in `QObject`s for signals/slots). Don't add Qt or other framework dependencies here; see `docs/adr/0001-framework-free-blocking-device-apis.md`.

Domain vocabulary lives in `CONTEXT.md` and design decisions in `docs/adr/`. Use the glossary's terms in code and docs.

## Commands

Both pip and uv are supported. Don't introduce anything that requires uv.

```bash
# pip (25.1+ for --group)
pip install -e . --group dev
pytest                         # all tests
pytest tests/test_version.py::test_version   # single test
ruff check . && ruff format .

# uv equivalents
uv run pytest
uv run ruff check . && uv run ruff format .

uv build                       # or: python -m build

# docs site (Zensical, configured by mkdocs.yml); CI runs the strict build on every PR
pip install -e . --group docs  # or: uv run --group docs zensical ...
zensical serve                 # preview at http://localhost:8000
zensical build --strict        # fails on broken links and anchors
```

A new page under `docs/` needs an entry in `mkdocs.yml`'s `nav`. Link to files outside `docs/` (source, firmware) with GitHub URLs, since the site has no copy of them.

## Architecture and conventions

- **Namespace package:** `src/educelab/` must stay empty: no files, and no `__init__.py`. That is what lets several `educelab.*` distributions share the namespace. Packages are discovered with `namespaces = true` in `[tool.setuptools.packages.find]`, so subpackages such as `app/` work without an `__init__.py`.
- **Package layout:** Everything lives in `src/educelab/devices/`, organized into subpackages by hardware type (e.g. `educelab.devices.cameras`, `educelab.devices.lights`). Never organize by vendor or consuming project at the top level.
- **Packaging:** All metadata lives in `pyproject.toml` (PEP 621, setuptools backend). There is no `setup.cfg` or `requirements.txt`.
- **Dependencies:** Runtime dependencies go in `[project] dependencies`. Dev tools go in `[dependency-groups] dev` (PEP 735), which both pip and uv read.
- **Versioning:** The version is set statically in `pyproject.toml`. `__version__` reads it back through `importlib.metadata`.
- **Vendor dependencies:** Import vendor SDKs (PySpin, Aravis through PyGObject, genicam, gphoto2, bleak, pyserial, brainstem, pyusb) lazily inside their backend module, so importing any subpackage works without them. Declare each PyPI-hosted SDK as an optional extra named for its backend (`[gphoto2]`, `[foldio360]`, `[serial]`, `[acroname]`, `[gentl]`, `[usb]`, `[all]`). PySpin and Aravis/PyGObject are installed manually (PySpin isn't on PyPI; PyGObject builds against system libraries), and pyusb needs the system's libusb; the setup guides carry the steps.
- **CLI:** There is a single console script, `el-devices`, with one subcommand per manual hardware check (e.g. `el-devices foldio`). Its code lives in `src/educelab/devices/app/`. Don't register additional scripts; add subcommands instead. `el-devices preview` is a development viewer that needs OpenCV (the `[viewer]` extra, not part of `[all]`) and is only registered when `cv2` can be found.
- **Hardware docs:** Everything known about a piece of hardware goes in `docs/hardware/<model>.md`, with a row on its category's page (`docs/hardware/<category>/index.md`). A wire protocol too long for that page goes on its own page: the model then gets a folder, `docs/hardware/<model>/index.md` and `protocol.md`, which becomes a section in `mkdocs.yml`'s `nav`. A driver change isn't done until its hardware doc reflects what was learned.
- **Setup guides:** Machine setup (SDK installs, system libraries, udev rules, permissions) lives only in `docs/setup/<platform>.md`. Hardware docs keep the facts and reasons and link there. A driver change isn't done until its setup steps are in the guides, `el-devices setup check` covers its backend (`app/_checks.py`), and any USB device Linux must open is in `app/_usb.py` and the shipped rules (`app/_files/`).
- **Docs site:** Update the docs site once the work is done, as the last step before a track or PR closes, rather than while it's under way. Review what the change touched: the setup guides and their matrix, `docs/basics.md` and the device pages, the hardware docs, `docs/reference/` for new public classes or modules, and `mkdocs.yml`'s `nav` for new pages. Then run `zensical build --strict`.
- **Knowledge vs evidence:** Device pages (`docs/hardware/<model>.md`) state what we know about a device: identity, hazards, behavior, limits, settings, unknowns. State each fact once, keep its evidence label (verified, assumed, unknown) on the claim it qualifies, and link to other pages instead of repeating it. Logs, traces, per-run results and exploratory notes that support a claim go in `docs/evidence/<model>/YYYY-MM-DD-topic.md`, one file per run or investigation, append-only, with its setup stated. `docs/evidence/` is excluded from the published site (`exclude_docs` in `mkdocs.yml`). Date each result with its setup, since throughput and timing depend on link speed, camera and on-camera settings. A new result that differs from a recorded one gets its own evidence file with its conditions, and the device page changes only if the settled fact does. Which unit ran which firmware is setup, so it goes in the evidence file, not the device page. `docs/developers/hardware-notes.md` has the rules for both kinds of file. Indent nested lists four spaces and put a blank line before every list and code block.
- **Onboarding:** A new model in an existing category runs that category's checklist in `docs/hardware/onboarding/` (GenICam cameras: `genicam-cameras.md`; printers: `printers.md`) before a rig relies on it. A new category of device gets its own checklist there, written with its first driver.
- **Tests:** Tests run under pytest with `--import-mode=importlib`, so `tests/` needs no `__init__.py`. Tests import from the installed package, so do an editable install first. Each role has a contract suite in `tests/contracts/` (importable as `contracts` through pytest's `pythonpath`). Every driver's tests subclass the contract for each role the driver offers, and so does every simulated device's. `docs/basics.md` and the device pages (`docs/cameras/`, `docs/lights.md`, `stages.md`, `hubs.md`, `printers.md`) describe the behavior every device must have; update them when a role or the `Device` base changes in a way callers could notice.
- **Typing:** The package ships a `py.typed` marker, included through `[tool.setuptools.package-data]`.
- **CI:** `.github/workflows/tests.yml` runs Ruff and an advisory mypy check, then pytest on Linux, macOS, and Windows for every supported Python version. CI uses pip rather than uv on purpose, so it also confirms the project doesn't require uv. When you change the supported Python versions, update the matrix along with `requires-python` and the classifiers.
- **Releases:** `.github/workflows/publish.yml` builds and publishes to PyPI (trusted publishing, `pypi` environment) when a `v*` tag is pushed. The tag must match the `pyproject.toml` version or the build fails. The release steps are in the README.
- **Python:** Requires 3.11 or newer. PySpin (Spinnaker SDK 4.4.0, the oldest the driver accepts) only ships cp310 and cp312 wheels, so the Spinnaker driver works on 3.12 only; its cp312 wheel requires numpy>=2. Other drivers support every version in the CI matrix; genicam (`[gentl]`) ships wheels only, with none for Intel macOS. numpy 2 is the floor.
