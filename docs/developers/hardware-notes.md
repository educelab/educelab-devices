# Writing hardware notes

Everything the lab learns about a piece of hardware goes in its notes: one file per model in `docs/hardware/`, named `<model>.md` in lowercase (e.g. `foldio360.md`, `misha.md`). Developers write drivers against them, so a driver change isn't done until its notes reflect what the change taught us.

When you add a model's notes, add a row for it to its category's page (`docs/hardware/cameras/index.md` and so on) and an entry to the `nav` in `mkdocs.yml`. Before a rig relies on a new model, run its category's onboarding checklist in `docs/hardware/onboarding/`.

## How sure we are

Mark every non-obvious fact with how we know it:

- **verified**: observed directly on real hardware. Say what was observed, on which unit
  or firmware, and when, e.g. "verified on firmware `V1.0.2_1712M02669`, 2026-10".
- **assumed**: believed but not tested, e.g. taken from vendor docs, another project's
  code, or extrapolated from a related measurement. Say where it came from.
- **unknown**: an open question that matters to a driver. Say what would settle it.

Drivers treat **assumed** and **unknown** behavior as hazards: validate defensively, use
loose timeouts, and say so in a comment that links back here.

## Generalizing

Don't record one unit's or one session's measurements as properties of the model. A
timing measured on one turntable, or a quirk seen on one firmware version, is a fact
about that unit or version, so record it that way. Promote it to a fact about the model
only when it has been seen on more than one unit, or the vendor documents it.

When a later observation contradicts the doc, fix the doc and note what changed. Don't
leave both versions for the reader to reconcile.

## What a hardware doc covers

Use the headings that apply, in this order:

1. **Start here**: what to expect and what to do first, as pointers to the sections below.
2. **Where the facts come from**: the sources and units behind the page, when that isn't obvious.
3. **Identity**: model, vendor, firmware versions seen, how to read the version, and
   how the device shows up on the host (USB IDs, serial port names, BLE advertisement).
4. **Hazards**: anything that can damage hardware, lose data, or silently give a wrong
   answer.
5. **Manual check**: the `el-devices` subcommand for this device and what to look for.
6. **Behavior sections**: whatever the model needs, such as geometry, settings or driver
   behavior.
7. **State and recovery**: what survives a power cycle or reconnect, failure modes seen,
   and how to recover from each.
8. **Timing**: how long operations take, settle delays, and the timeouts the driver uses
   and why.
9. **Transport**: connection parameters (baud rate, BLE services, SDK version) and how
   to find the device.
10. **Protocol**: commands and responses, the framing, and what an error looks like.
    For lab firmware, this follows ADR 0004 (one `OK` or `ERR <reason>` line per
    command).
11. **Unknowns**: open questions that matter to a driver, each with what would settle it.
12. **Hardware runs**: dated logs of runs on real hardware (date, firmware, unit,
    anything surprising). Run logs go here, not in the sections above.
13. **History and logs**: capture provenance, version history and similar records, last.

Constants in driver code that encode hardware behavior (a timeout, a settle delay, a
magic byte) link to the section here that justifies them.
