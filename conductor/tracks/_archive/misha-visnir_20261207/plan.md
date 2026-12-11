# Implementation Plan: MISHA VIS-NIR Panels

**Track ID:** misha-visnir_20261207
**Spec:** [spec.md](./spec.md)
**Created:** 2026-12-07
**Status:** [x] Complete (2026-12-10)

## Overview

The firmware comes first, then the driver, CLI and discovery, then the docs. All hardware runs are batched in Phase 4.

**Phase sign-off:** waived for Phases 1–3 by the maintainer (2026-12-07). Each still ends with the full suite passing. Stop before Phase 4, which needs the maintainer at the bench. ADR 0011 and the `CONTEXT.md` wording still need approval before they're committed.

## Phase 1: Firmware

- [x] Task 1.1: Fake firmware first: `tests/fakes/misha.py` takes an LED set (original or VIS-NIR), with `1040`, `WHITE`, `STATE` answering `OK WHITE,<percent>`, and the VIS-NIR `ID` name. Add tests for the fake.
- [x] Task 1.2: `MISHA.ino` 2.1.0: band table of key → position mask, plus device name. `MISHA_LED_SET_VISNIR` selects VIS-NIR (default original). Track the lit band by table entry, and match `WHITE` as a word before numbers.
- [x] Task 1.3: Compile both LED sets with `arduino-cli` (the define, and `--build-property`).
  - Built with arduino-cli 1.6.0 (bundled with the Arduino IDE), arduino:avr 1.8.8: original, the in-sketch define, and `--build-property compiler.cpp.extra_flags=-DMISHA_LED_SET_VISNIR` all compile with no sketch warnings (11,170 bytes flash, 848 bytes RAM). `HashMap.h` is gone; the band table replaced it.
- [x] Task 1.4: Firmware README: choosing the LED set in the IDE and with `arduino-cli`, the wrong-set warning, the VIS-NIR commands, and a 2.1.0 history entry.

## Phase 2: Driver, CLI and Discovery

- [x] Task 2.1: Tests, then a shared MISHA base in `lights/misha.py`. `MishaLight` keeps its API, and each class declares its channels, accepted `ID` name, serial match, backend and model.
- [x] Task 2.2: Tests, then `MishaVisNirLight`: channels `420nm`…`940nm`, `1040nm`, `white`. `_set_level` and `STATE` parsing use band keys. Export it from `educelab.devices.lights` if `MishaLight` is exported there.
  - `MishaLight` isn't exported there, so neither is `MishaVisNirLight`.
- [x] Task 2.3: Tests, then the wrong-class refusal: a `DeviceError` naming the right class, the port closed, and nothing lit.
- [x] Task 2.4: Tests, then discovery: the `MISHA_VISNIR` match and `MishaLight`'s `VISNIR` exclusion. Add the `misha-visnir` backend to `app/discover.py`.
- [x] Task 2.5: Both classes subclass the light contract against the matching fake LED set.
- [x] Task 2.6: Tests, then `el-devices misha`: the class from the serial name, `--visnir`, and help text listing both LED sets.
- [x] Task 2.7: Hardware tests: `tests/test_misha_hardware.py` covers both classes (a VIS-NIR panel picked by `MISHA_SERIAL_NUMBER` or the one attached), plus the wrong-class refusal.

## Phase 3: Docs

- [x] Task 3.1: Draft ADR 0011 and the `CONTEXT.md` entries ("LED set", "VIS-NIR panel"); get the wording approved, then commit.
- [x] Task 3.2: `docs/hardware/misha.md`: an LED sets section (band tables, parts and datasheets, currents and dissipation, VIS-NIR identity and USB name, hazards: wrong-set flash, invisible 1040 nm, white held on, unpopulated fan), naming steps for `MISHA_VISNIR_`, and the fixed IR1050 line. Hardware index row.
- [x] Task 3.3: `docs/guide.md`, `README.md`, `conductor/product.md` (roadmap row) and `CLAUDE.md`, wherever they list MISHA.
  - Only `README.md` lists MISHA backends. The roadmap row was already written at planning, `CLAUDE.md` doesn't mention MISHA, and the guide's "`EXCLUSIVE` light (MISHA)" holds for both LED sets.

## Phase 4: Hardware Runs (maintainer at the bench)

- [x] Task 4.1: Name the VIS-NIR bridge `MISHA_VISNIR_<hex>` (product string `MISHA LED Panels (VIS-NIR)`) and flash 2.1.0 with the VIS-NIR set.
  - Named, flashed and reported by `el-devices discover` (2026-12-08). The rest of Phase 4 runs on the VIS-NIR system's machine.
- [x] Task 4.2: `el-devices discover`, `el-devices misha` and `pytest -m hardware tests/test_misha_hardware.py` on the VIS-NIR system, including the wrong-class refusal.
  - `MISHA_VISNIR_bc4a3981` on the MacBook Pro, 2026-12-09: discovered as `misha-visnir`; `el-devices misha` read back every band ok; 26 hardware tests passed (32 skipped: original set and UV bands); the CLI refuses it without `--visnir` and says to add it. First run was dark: the supply cable wasn't seated, but the board answered and accepted every command on USB power.
  - Band positions checked by eye, 2026-12-09: each band 420–940 nm lit the right colour at the same position on both boards, in order; `1040nm` (seen on a lab camera) lit two positions per board; `white` lit the white LED on both.
- [x] Task 4.3: White soak: 100% for 60 min. Every 10 min, record the star and white-position STCS2A temperatures and `STATE`. Also one exposure-length run of `1040nm` at 100%. A firmware limit follows only if this shows a problem.
  - Without a temperature gun, held bands while photographing the panel once a second, tracking each LED (2026-12-09 and 10). At 100% the STCS2A drivers hit thermal shutdown: 1040 nm from 33–48 s, white from 127 s. 1040 nm at 75% tripped at 135 s. White at 60% and 70% held for 20 minutes with no dropouts. `STATE` reported the set level throughout. Results in `docs/hardware/misha.md` (Thermal shutdown).
  - 1040 nm on Spectralon needs about 15 times the exposure of 850 and 940 nm; scaled to the Nikon scans, about 2–5 s, so single captures at 100% are safe.
  - Decision (maintainer, 2026-12-10): no firmware or driver limit for now; the limits are documented instead. Single captures at 100% are safe, and the lasting fix is in the hardware: a lower supply won't work (the two-LED strings need about 7–7.5 V), but the unpopulated blower beside positions 1–3's drivers probably would.
  - Closed 2026-12-10: the hold tests replaced the 60-minute soak. The STCS2A temperature readings and the fan test need parts that hadn't arrived, so they moved to #82.
- [x] Task 4.4: Flash 2.1.0 (original set) onto one original panel and run its hardware tests.
  - `MISHA_5d5bbef1`, 2026-12-10: reports 2.1.0, hardware 1.1. `el-devices misha` lit every band from 365 to 940 nm and refused `--visnir`, saying to leave it out. 27 hardware tests passed (31 skipped: the VIS-NIR set).
- [x] Task 4.5: Record the results in `docs/hardware/misha.md` (units, firmware, dates, Last run).
  - Recorded 2026-12-10: Thermal shutdown, the power wiring, the corrected USB-power hazard, and Last run for both LED sets. The temperature readings owed under 4.3 are tracked in #82. Later review fixes (2026-12-10) moved the runs into `docs/evidence/misha/`.

## Final Verification

- [x] All acceptance criteria met, except the 60-minute soak with temperatures: the hold tests replaced it, and the temperature readings moved to #82
- [x] `pytest`, `ruff check .`, `ruff format --check .` pass (4113 passed, 91 skipped, 2026-12-10)
- [x] Hardware doc reflects the runs

---

_Generated by Conductor. Tasks will be marked [~] in progress and [x] complete._
