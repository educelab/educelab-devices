# Specification: Acroname Hub Upstream Link Warning

**Track ID:** acroname-usb3-upstream_20261210
**Type:** Feature
**Created:** 2026-12-10
**Status:** Draft

## Summary

On the Asahi MacBook the Acroname USBHub3p can link to the Mac at USB 2 while its
downstream ports report `connected usb3`. The cameras are then unreachable and
`el-devices hub` looks healthy. From issue #79.

## Context

- **Cause (confirmed from logs):** after an unplug or sleep, `phy-apple-atc` fails with
  `Failed to lock pipehandler` and can't bring USB 3 up again until the Mac reboots.
  Rebooting with the hub plugged in restoring USB 3 is inferred, not tried.
- **Unknown:** whether this began with Fedora Asahi 45 or also happens on 44.
- **`connected usb3` is a port-to-device link only.** It says nothing about the hub's link to the host.
- **Unknown:** whether BrainStem reports the hub's upstream link speed.
- **Unknown:** whether USB2 and DATA_OFF port settings survive `stem.system.reset()`.
- **Environment:** MacBook Pro 14" M3 Max, Fedora Asahi, kernel 7.3.4-401.asahi.fc45.aarch64+16k; USBHub3p serial 0x1A43352C, firmware 2.9.20.

## Requirements

1. Record the evidence in `docs/evidence/acroname-usbhub3p/2026-12-10-asahi-usb3-fallback.md`.
2. Add the known issue and workarounds to the Fedora Asahi setup guide, linked from the hub doc.
3. Find out whether BrainStem can report the hub's upstream link speed, and record the answer in the hub doc.
4. If it can, `el-devices hub` prints it and warns when downstream ports are at USB 3 and upstream is at USB 2.
5. If it can't, decide whether a Linux host-side check (is the hub's USB 3 product `USBHub3p-3[A]`, VID 24ff, enumerated?) is worth adding.
6. Optional: `AcronameHub.reset()` and `el-devices hub reset`, after testing whether port settings survive it.
7. Optional: report the replug failure to Asahi upstream.

## Acceptance criteria

- [ ] Evidence note, setup-guide entry and hub-doc link are in place.
- [ ] The hub doc says whether upstream speed is readable.
- [ ] The warning (or the decision not to add one) is implemented and tested against the fake hub.
- [ ] Contract tests, `docs/reference/` and the docs site are updated per CLAUDE.md.

## Out of scope

- Fixing `phy-apple-atc`.
- Making a hub power cycle recover USB 3 (it didn't).
