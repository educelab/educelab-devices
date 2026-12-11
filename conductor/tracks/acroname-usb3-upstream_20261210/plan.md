# Implementation Plan: Acroname Hub Upstream Link Warning

**Track ID:** acroname-usb3-upstream_20261210
**Spec:** [spec.md](./spec.md)
**Created:** 2026-12-10
**Status:** [ ] Pending

**Hardware:** the Asahi MacBook and the hub are needed for Phase 1 and the end-of-track run. List what's owed here and run it together at the end.

## Phase 1: Probe and record

- [ ] Task 1.1: Write the evidence note (`2026-12-10-asahi-usb3-after-sleep.md`) from the issue's findings and the log excerpts in the upstream draft; check the journal for a hung-task warning from the hang boot.
- [ ] Task 1.2: List the BrainStem usb/system entity calls on the USBHub3p. Does any report the upstream link speed? Record the answer in the hub doc's SDK section.
- [ ] Task 1.3: Test whether USB2 and DATA_OFF port settings survive `stem.system.reset()`. Record the result.
- [ ] Task 1.4: Decision stop: pick the warning's source (BrainStem or host-side check) with the maintainer.

## Phase 2: Warning

- [ ] Task 2.1: Tests first, against the fake hub: downstream USB 3 with upstream USB 2 warns; matching speeds don't.
- [ ] Task 2.2: Implement the upstream speed or host-side check and the `el-devices hub` output.
- [ ] Task 2.3: Optional `AcronameHub.reset()` and `el-devices hub reset`, with reconnect, if Task 1.3 shows it is useful.

## Phase 3: Docs

- [ ] Task 3.1: Add the known issue to the Fedora Asahi setup guide and link it from the hub doc.
- [ ] Task 3.2: Update the hub doc, `docs/reference/` and the contract tests.
- [ ] Task 3.3: Review the docs site as CLAUDE.md ("Docs site") describes; `zensical build --strict`.

## Owed to the maintainer

- Hardware run for Tasks 1.2, 1.3 and 2.2 on the Asahi MacBook.
- Whether to report to Asahi upstream (draft: [asahi-usb3-after-s2idle-report.md](./asahi-usb3-after-s2idle-report.md); its TODOs are the macOS/firmware version and the `asahi-diagnose` and journal attachments).
- Port C after sleep, deeper sleep or lid-close, and whether the wake hang clears without a replug.
- Whether to try another USB-C port on the Mac, or Fedora 44, to see if the USB-2-only part is new with 45 (the sleep problem itself isn't: see [AsahiLinux/linux#497](https://github.com/AsahiLinux/linux/issues/497)). Say so in the setup-guide entry and the evidence note either way.
- Check the hang boot's journal for `xHC error in resume, USBSTS 0x401, Reinit` and `CMD_RUN timeout`. If present, the attached-during-sleep part is #497.
- Try `tuxvdmtool disconnect` after a sleep (does it support the M3 Max?). If it restores USB 3 without a reboot, it goes in the setup-guide workaround.
- Rewrite the upstream draft by hand before posting; #497 asked a reporter not to paste Claude output. File it as its own issue and link #497.
