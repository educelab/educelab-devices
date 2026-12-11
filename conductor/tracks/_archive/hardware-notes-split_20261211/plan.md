# Implementation Plan: Split the Hardware Pages into Knowledge, Reference and Evidence

**Track ID:** hardware-notes-split_20261211
**Spec:** [spec.md](./spec.md)
**Created:** 2026-12-11
**Status:** [x] Complete (archived)

**Hardware:** none.

## Phase 1: Link check

- [x] Task 1.1: Test that every `docs/evidence/` link in `docs/hardware/`, `src/` and `tests/` points at an existing file, and that the hardware-doc anchors code and tests link to still exist.

## Phase 2: Spinnaker and USB3 Vision

- [x] Task 2.1: `spinnaker.md`: hardware runs (#59, CM3 runs, the 2026-10 runs, Last run) to evidence; Protocol section to `spinnaker-protocol.md`.
    - Deviation (maintainer, 2026-12-11): the "Protocol" section is behaviour, not a protocol, so it stays on the page, promoted to top-level sections before State and recovery. `-protocol.md` pages are only for real protocols.
- [x] Task 2.2: `usb3-vision.md`: hardware runs, "Checked on a lab Mac" and research notes to evidence; settle conflicting figures into one stated fact linking each run.
    - 16 evidence files; the research notes are one of them. The page gained an Unknowns section (moved from the runs), and Sharing a USB link now precedes Timing. The 190.9 vs 180.864 MB/s figures are Mono16 and Mono8 maxima, now stated as such.
- [x] Task 2.3: Fix the links between these pages and `cameras/preview.md`.
    - Only `ids-u3-36p0xcp.md` needed a fix; `zensical build --strict` passes.

## Phase 3: IDS, gphoto2, Foldio360, PT-1950

- [x] Task 3.1: `ids-u3-36p0xcp.md`
- [x] Task 3.2: `gphoto2-cameras.md`
- [x] Task 3.3: `foldio360.md` (protocol to `foldio360-protocol.md` if long and a real protocol; capture provenance to evidence)
- [x] Task 3.4: `pt-1950.md` (same)
    - Foldio360 and PT-1950 protocols moved to `-protocol.md` pages with their capture provenance, which documents the protocol and is page content under `hardware-notes.md`, not evidence.

## Phase 4: XLC2, X-Carve, Acroname, MISHA

- [x] Task 4.1: `xlc2.md` (version history stays: it states device facts)
- [x] Task 4.2: `xcarve-grbl.md`
- [x] Task 4.3: `acroname-usbhub3p.md`
- [x] Task 4.4: `misha.md`: full pass; it has evidence files but isn't fully compliant.
    - Four evidence files for investigations recorded only on the page (2026-10-13 naming, 2026-10-14 boot time and flicker, 2026-11-23 Windows and Linux). Verified claims link their evidence, and unit names moved there except in the lab's panel list and unit-specific unknowns. "Sources" became "Where the facts come from", and the hardware-test description moved to Manual check.
    - Acroname's Protocol (BrainStem SDK calls) stays on its ~410-line page.

## Phase 5: Docs site

- [x] Task 5.1: Section order per `hardware-notes.md` on every page; `mkdocs.yml` nav.
- [x] Task 5.2: Review the docs site as CLAUDE.md ("Docs site") describes; `zensical build --strict`.
    - `hardware-notes.md` documents `<model>-protocol.md` pages and the link test; the hardware README's **verified** now points to evidence; CLAUDE.md's Hardware docs rule names protocol pages. Setup guides, `basics.md`, device pages and `docs/reference/` needed no change.
