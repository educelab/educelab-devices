# Writing hardware notes

Everything the lab learns about a piece of hardware goes in its notes: one file per model in `docs/hardware/`, named `<model>.md` in lowercase (e.g. `misha.md`). A model with a protocol page gets a folder instead: `<model>/index.md` and `<model>/protocol.md` (e.g. `foldio360/`). Developers write drivers against them, so a driver change isn't done until its notes reflect what the change taught us.

A model has two kinds of record:

- **Its page** states what we know about the model: identity, hazards, behavior, limits, settings and unknowns. Each fact is stated once.
- **Its evidence files** record the runs and investigations behind those facts, each with the setup it ran on. See [Evidence files](#evidence-files).

When you add a model's notes, add a row for it to its category's page (`docs/hardware/cameras/index.md` and so on) and an entry to the `nav` in `mkdocs.yml`. Before a rig relies on a new model, run its category's onboarding checklist in `docs/hardware/onboarding/`.

## How sure we are

Mark every non-obvious fact with how we know it:

- **verified**: observed directly on real hardware. Say what was observed, the
  conditions it depends on, such as firmware, and when, e.g. "verified on firmware
  `V1.0.2_1712M02669`, 2026-10". Link to the evidence file that records it. Which
  units were checked belongs in that file, not on the page.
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
3. **Identity**: model, vendor, the firmware versions that exist, what each changes and
   which the driver needs, how to read the version, and how the device shows up on the
   host (USB IDs, serial port names, BLE advertisement).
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
    command). A wire protocol too long for the page goes on its own page, with the
    captures it was decoded from, and the page's Protocol section links there. The
    model's notes then move into a folder, `<model>/index.md` and `<model>/protocol.md`,
    and the folder becomes a section in `mkdocs.yml`'s `nav` that opens on the model's
    page. Behaviour sections stay on the page, however long.
11. **Unknowns**: open questions that matter to a driver, each with what would settle it.
12. **Hardware runs**: links to the model's evidence files, in date order, with a line
    on what each covers. The runs themselves go in the evidence files.
13. **History and logs**: capture provenance, version history and similar records, last.

Constants in driver code that encode hardware behavior (a timeout, a settle delay, a
magic byte) link to the section here that justifies them.

## Evidence files

Logs, traces, per-run results and exploratory notes go in
`docs/evidence/<model>/YYYY-MM-DD-topic.md`, one file per run or investigation. The
folder is left out of the published site, so link to these files with GitHub URLs.
`tests/test_hardware_doc_links.py` checks that those links, the evidence files' own
links, and the `docs/hardware/` paths and anchors cited in code all resolve.

Each file has:

1. **A title** with the date and topic, and a sentence on what the run checked.
2. **Setup**: everything the result depends on. The unit (its serial number or name),
   firmware version, hardware revision, host and operating system, Python version,
   hubs, cables and power supply, and for imaging, the camera and its settings.
3. **What was done**, if the setup doesn't make it clear.
4. **Results**, and where the raw logs are kept.

Files are append-only. A later result that differs from a recorded one gets its own
file with its conditions, and the page changes only if the settled fact does. Fix a
mistake in place only before the file is merged; after that, add a dated correction at
the end.

When a run settles or changes a fact, update the claim on the page and link it to the
file.
