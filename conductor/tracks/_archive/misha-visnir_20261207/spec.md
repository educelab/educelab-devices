# Specification: MISHA VIS-NIR Panels

**Track ID:** misha-visnir_20261207
**Type:** Feature
**Created:** 2026-12-07
**Status:** Draft

## Summary

Support a second LED set on the MISHA panels: VIS-NIR panels, where the two lowest band positions carry 1040 nm IR LEDs lit together and the third carries a white working light. One firmware serves both LED sets, chosen at build time, and each LED set gets its own driver class.

## Context

The lab has one VIS-NIR system (a pair of panels), not yet named or flashed. It's the same PCB (rev 1.1) as the original panels with three positions' LEDs swapped; resistors and everything else are unchanged. Facts from the BOM (`MISHA Public BOM_PCBWay Community.xlsx`), schematic, and datasheets:

| Position | Original | VIS-NIR |
|---|---|---|
| 1, 2 | 365, 385 nm | EPIGAP OSA OCI-460 ID1040-XS: 1040 nm peak (1020–1060), 40 nm FWHM, max 1500 mA (preliminary datasheet, 2026-02-09). Lit together as one band. |
| 3 | 395 nm | Luxeon Star MR-5000-503-20S (Lumileds LUXEON Rebel PLUS LX18-P150): 5000 K nominal, CRI 80, unbinned, max 1000 mA. A working light, on for long periods. |
| 4–16 | 420–940 nm | unchanged |

- Every position has its own STCS2A driver with R1 = 0.2 Ω, so 500 mA, one LED per position per board, the same position set on both boards.
- The 1040 nm band lights four drivers: about 2 A of the 9 V, 4 A supply (other bands about 1 A).
- Driver dissipation, about (9 V − Vf) × 0.5 A: white about 3.1 W (like the original 850 nm band, the hottest today), 1040 nm about 3.7 W. The white light is the first band held on continuously. The BOM's blower fan is unpopulated.

Decisions (grilling session, 2026-12-07; the maintainer agreed each):

- **Protocol:** `1040,<percent>` and `WHITE,<percent>` (case-insensitive); `STATE` answers `OK WHITE,<percent>` when white is lit. Colour temperature goes in the docs, not the key.
- **Firmware:** one sketch, table-driven (band key → position mask, plus the `ID` name). The LED set is chosen at compile time by `MISHA_LED_SET_VISNIR`; the default is the original, because VIS-NIR firmware on an original panel lights UV for `1040` and `WHITE`. Both LED sets report firmware 2.1.0 and hardware 1.1. The VIS-NIR `ID` reply is `MISHA LED Panels (VIS-NIR),1.1,2.1.0`.
- **Driver:** a shared base with `MishaLight` (original, API unchanged) and `MishaVisNirLight`, each with static channels. Opening a panel with the wrong class is refused. `MIN_FIRMWARE` stays 2.0.0.
- **USB names:** VIS-NIR panels are `MISHA_VISNIR_<8 hex>`, product string `MISHA LED Panels (VIS-NIR)`. Original panels stay `MISHA_<hex>`. An unqualified "MISHA" means the original LED set everywhere.
- **Terms:** "LED set" (the BOM's word) for which LEDs a panel has fitted; "layout" is kept for the PCB layout.
- **Brightness:** no limit in the driver or firmware. A soak test decides whether one is needed.

## User Story

As a developer of a capture app, I want to drive a VIS-NIR MISHA panel through the same light role as the original, with 1040 nm and white channels, so that the lab can image in the near infrared and light a work area without a separate tool.

## Acceptance Criteria

**Firmware**
- [x] `MISHA.ino` 2.1.0 keeps its band table as key → position mask. Built with no define, it behaves exactly as 2.0.0 apart from the version in `ID`.
- [x] Built with `MISHA_LED_SET_VISNIR`, it accepts `420`–`940`, `1040` (positions 1 and 2) and `WHITE` (position 3), and rejects `365`, `385` and `395` with `ERR unknown wavelength`. `STATE`, `OFF` and `<key>,0` follow ADR 0004 for every key.
- [x] The firmware README gives IDE and `arduino-cli` steps for both LED sets, warns about flashing the wrong set, and adds 2.1.0 to the version history.
- [x] Both LED sets compile with `arduino-cli`.

**Driver**
- [x] `MishaVisNirLight` offers `420nm`…`940nm`, `1040nm` (`wavelength_nm=1040.0`) and `white` (no wavelength), in that order, `EXCLUSIVE`. `info` reports backend `misha-visnir` and model `MISHA VIS-NIR`.
- [x] Each class accepts only its own `ID` name. Opening the wrong panel raises `DeviceError` naming the right class, and nothing is lit.
- [x] Discovery: `MishaVisNirLight` finds serials containing `MISHA_VISNIR`; `MishaLight` finds those containing `MISHA` but not `VISNIR`. `PortMatch` is unchanged.
- [x] Both classes and both fake firmware LED sets pass the light contract, with protocol tests against `tests/fakes/misha.py`, which gains an LED-set parameter.
- [x] `el-devices discover` lists the `misha-visnir` backend. `el-devices misha` picks the class from the serial name and takes `--visnir` for `--port` or an unnamed panel; it never retries with the other class.

**Docs**
- [x] ADR 0011, "MISHA LED sets share a firmware and differ by driver class": the four decisions, the alternatives turned down, and a section "When a new MISHA doesn't fit this" (see Technical Notes).
- [x] `CONTEXT.md` gains "LED set" and "VIS-NIR panel".
- [x] `docs/hardware/misha.md` gains an LED sets section (band tables, parts, datasheet links, currents and dissipation, VIS-NIR identity and USB name, the wrong-set flash hazard, invisible 1040 nm output, the unpopulated fan), fixes the "planned IR1050 variant" line, and records the hardware runs. The hardware index lists "MISHA (original and VIS-NIR)".
- [x] `docs/guide.md`, `README.md`, `conductor/product.md` and `CLAUDE.md` are updated wherever they list MISHA drivers or backends.

**Hardware**
- [x] The VIS-NIR system is named, flashed, and passes `el-devices misha` and its hardware tests.
- [x] White soak: 100% for 60 minutes, with star and white-position STCS2A temperatures and `STATE` recorded every 10 minutes. The result decides whether a firmware limit is needed. *Replaced by the hold tests (thermal shutdown at 100%, no dropouts at 60% and 70% for 20 minutes); no limit, decided 2026-12-10. Temperature readings moved to #82.*
- [x] One original panel runs 2.1.0 and passes its hardware tests.
- [x] Opening with the wrong class is refused on hardware.

## Dependencies

- Existing code: `lights/misha.py`, `_serial.py`, `app/misha.py`, `app/discover.py`, `tests/fakes/misha.py`, `tests/contracts/lights.py`.
- `serial-drivers_20261104` (pending) moves MISHA's open sequence into a shared lab board connection. Whichever track lands second adapts to the other.
- Hardware: the VIS-NIR system, one original panel, Simplicity Studio 5 (naming), and an IR thermometer or thermocouple.

## Out of Scope

- EEPROM or hardware-strap LED set selection.
- A colour temperature field on `Channel`.
- Renaming original panels, apart from the hyphen-to-underscore renames already owed.
- Reflashing original panels other than the one used for the regression run.
- Brightness or flicker measurements of the new LEDs, and a brightness limit unless the soak test calls for one.

## Technical Notes

- **Boundary for ADR 0011:** a new MISHA is just another LED set only if it keeps the drive structure (16 positions on two MCP23017s at `0x21`/`0x20`, set alike on both boards), one shared PWM line (so it stays exclusive), the Nano behind a CP2102N, and the protocol apart from new band keys. A PCB revision that keeps these stays inside, and both LED sets then report its revision. Anything else gets its own firmware, decision record and probably hardware doc. A drive-current (R1) change stays inside, but the current and heat table must be redone.
- **Approval (workflow.md):** the concepts for ADR 0011 and the `CONTEXT.md` terms were agreed on 2026-12-07; their wording is shown to the maintainer before it's committed.
- Arduino copies the sketch elsewhere to build, so the LED set is a define at the top of `MISHA.ino` (IDE) or an `arduino-cli --build-property` flag, not a second sketch.
- `parseNumber` already takes 4 digits, so `1040` parses. `WHITE` is matched as a word before number parsing.
- The original LED set's protocol is unchanged, so hosts written for 2.0.0 keep working.

---

_Generated by Conductor. Review and edit as needed._
