# Specification: Split the Hardware Pages into Knowledge, Reference and Evidence

**Track ID:** hardware-notes-split_20261211
**Type:** Docs
**Created:** 2026-12-11
**Status:** Approved

## Summary

The hardware pages mix what we know about a device with the runs, traces and research
behind it. The two longest (`usb3-vision.md`, `spinnaker.md`) are over 14,000 words, and
dated runs sit beside settled figures so they read as conflicts. From issues #75 and #76.

## Requirements

1. `docs/hardware/<model>.md` keeps what we know: identity, hazards, behaviour, limits,
   settings, unknowns. Each fact is stated once, with its evidence label, and links to
   the evidence behind it.
2. Hardware runs, "Last run" sections, capture provenance, exploratory checks and
   research notes move to `docs/evidence/<model>/YYYY-MM-DD-topic.md`: one file per run
   or investigation, with its setup stated, as `docs/developers/hardware-notes.md`
   describes. USB3 Vision's research notes (sections 1–6) go there as one dated
   investigation, once any install steps still in use are confirmed in `docs/setup/`.
3. Protocol and transport references too long for the model page move to a published
   `docs/hardware/<model>-protocol.md` beside it, with a nav entry. Short ones stay.
4. A test checks that every `docs/evidence/` link in `docs/hardware/`, `src/` and
   `tests/` points at an existing file, and that the anchors code and tests link to
   still exist.
5. Model pages keep their paths and the anchors drivers and tests link to. Every link
   that moves is updated in the same change.
6. Each page follows the section order in `docs/developers/hardware-notes.md`.

## Scope

Spinnaker, USB3 Vision, IDS U3-36P0XCP, gphoto2, Foldio360, PT-1950, XLC2, X-Carve,
Acroname USBHub3p and MISHA. MISHA already has evidence files but isn't fully compliant.

## Constraints

- A move, not a rewrite: every measurement keeps its verified/assumed/unknown label.
- Conflicting figures from different runs (e.g. 190.9 vs 180.864 MB/s on the USB3
  Vision page) become one stated fact on the page, with its conditions, linking to each
  run.
- No hardware runs needed.

## Acceptance criteria

- No hardware page holds a dated run log, capture provenance or research notes.
- The link and anchor test passes; `zensical build --strict` passes.
- `pytest`, `ruff check .` and `ruff format --check .` pass.

## Out of scope

- New measurements, and the Acroname evidence that `acroname-usb3-upstream_20261210`
  will add.
