# Specification: Acroname Hub Upstream Link Warning

**Track ID:** acroname-usb3-upstream_20261210
**Type:** Feature
**Created:** 2026-12-10
**Status:** Draft

## Summary

On the Asahi MacBook, once the Mac has slept (s2idle), its USB-C ports can't bring up
USB 3 until a reboot. The Acroname USBHub3p's downstream ports still report
`connected usb3`, so `el-devices hub` looks healthy while the cameras are unreachable.
From issue #79.

## Context

- **Cause (from logs):** sleep, not unplugging. After s2idle, `phy-apple-atc` logs
  `Failed to lock pipehandler` on plug-in and devices come up at USB 2 (or, once, not at
  all) on ports A and B. Rebooting with the hub plugged in restores USB 3.
- **Sleeping with the hub plugged in** hangs the Mac's USB controller on wake until the hub is unplugged.
- **A hub power cycle doesn't help** and left the cameras invisible.
- **`connected usb3` is a port-to-device link only.** It says nothing about the hub's link to the host.
- **Unknown:** whether BrainStem reports the hub's upstream link speed.
- **Unknown:** whether USB2 and DATA_OFF port settings survive `stem.system.reset()`.
- **Related upstream:** [AsahiLinux/linux#497](https://github.com/AsahiLinux/linux/issues/497) (M2 Max, kernels 6.19 and 7.0): devices attached during s2idle are lost on resume (`xHC error in resume, USBSTS 0x401, Reinit`) and come back on replug. So the sleep problem predates Fedora Asahi 45. #497 doesn't mention the pipehandler error or USB 2 only after a replug. Its workaround is `tuxvdmtool disconnect`.
- **Unknown:** whether the USB-2-only-after-sleep part is new with Fedora Asahi 45 or also happens on 44; whether port C, deeper sleep or lid-close behave differently; whether the hang clears without a replug.
- **Environment:** MacBook Pro 14" M3 Max, Fedora Asahi 45, kernel 7.3.4-401.asahi.fc45.aarch64+16k; USBHub3p serial 0x1A43352C, firmware 2.9.20.

## Requirements

1. Record the evidence in `docs/evidence/acroname-usbhub3p/2026-12-10-asahi-usb3-after-sleep.md`.
2. Add the known issue to the Fedora Asahi setup guide (workaround: `systemd-inhibit --what=sleep`, or turn off automatic suspend; reboot after sleeping), linked from the hub doc.
3. Find out whether BrainStem can report the hub's upstream link speed, and record the answer in the hub doc.
4. If it can, `el-devices hub` prints it and warns when downstream ports are at USB 3 and upstream is at USB 2.
5. If it can't, decide whether a Linux host-side check (is the hub's USB 3 product `USBHub3p-3[A]`, VID 24ff, enumerated?), possibly also in `el-devices setup check` is worth adding.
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
