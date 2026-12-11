# USB-C ports lose USB 3 after s2idle until reboot; xHCI hangs on resume with devices attached (M3 Max, t6031)

## Summary

After the system has been through s2idle once, none of the USB-C ports tested can bring up a USB 3 link until the next reboot. Devices connect at High-Speed (480M) only. At connect time, `phy-apple-atc` logs `Pipehandler lock not acked` / `Failed to lock pipehandler`, and the SuperSpeed root hub stays empty.

If a USB 3 hub is attached during s2idle, it's worse. On resume, the xHCI controller stops responding: `usb_hub_wq` workers block in D state, and `lsusb` and reads under `/sys/bus/usb/devices` hang. This continues until the device is unplugged. The controller is then torn down with command timeouts and re-probed, and again comes up with only High-Speed working.

Before the first s2idle, USB 3 works on every port tested, both for devices present at boot and for hot-plugged ones.

## System

- **Machine:** MacBook Pro 14", M3 Max, 16 CPU cores, Nov 2023 (`apple,j514c`, `apple,t6031`)
- **Distribution:** Fedora Asahi Remix 45
- **Kernel:** `7.3.4-401.asahi.fc45.aarch64+16k`
- **Bootloader:** m1n1 stage 1 v1.6.1, stage 2 v2.0.1 (`m1n1-2.0.1-1.fc45`); `uboot-images-armv8-2026.07-101.fc45`; `asahi-scripts-20250713-8.fc45`
- **Sleep:** `/sys/power/mem_sleep` = `[s2idle]`
- **macOS / system firmware version:** _TODO: fill in, or attach `asahi-diagnose` output_

## Devices used

- A USB 3.0 hub (Acroname USBHub3p, VID `24ff`). It enumerates as a USB 2 hub tree on the High-Speed bus and a USB 3 hub tree on the SuperSpeed bus.
- Behind it: six USB 3 (USB3 Vision) cameras, and a CP210x serial adapter.
- The same hub and devices run at USB 3 on other hosts, and on this machine after a fresh boot. The problem has also appeared with just the hub attached, so the cameras aren't needed to reproduce it.

USB-C ports tested, by controller and PHY:

| Port | dwc3/xHCI | ATC PHY |
| --- | --- | --- |
| A | `f02280000.usb` | `f03000000.phy` |
| B | `702280000.usb` | `703000000.phy` |
| C | `b02280000.usb` | (corresponding ATC PHY) |

## Steps to reproduce

**Without a device attached during sleep:**

1. Boot with the USB 3 hub connected to a USB-C port. `lsusb -t` shows the hub and its devices on the SuperSpeed bus at 5000M.
2. Unplug the hub.
3. Suspend (s2idle) for about 2 minutes, then resume.
4. Plug the hub back in, into the same or a different USB-C port.
5. **Expected:** the hub enumerates on the SuperSpeed bus at 5000M.
6. **Actual:** `Failed to lock pipehandler` is logged at connect. The hub and its devices enumerate on the High-Speed bus only (480M), and the SuperSpeed root hub is empty. Only a reboot recovers it.

**With a device attached during sleep:**

1. Boot with the USB 3 hub connected.
2. Suspend (s2idle) for about 30 s, then resume.
3. **Actual:** the disconnect handling for the hub's devices starts and stalls. `usb_hub_wq` kworkers sit in D state, and `lsusb` and sysfs reads block. This lasted more than 3.5 minutes, until the hub was unplugged. The controller teardown then times out on every slot, and on replug the hub comes up at High-Speed only.

## Observations

| Condition | Result |
| --- | --- |
| Hub attached at boot (ports A and B) | SuperSpeed OK; no pipehandler error at connect |
| Hot-plug with no s2idle since boot (ports A and C) | SuperSpeed OK; no pipehandler error at connect |
| Unplug at any time | `Failed to lock pipehandler` logged at disconnect; next connect is fine as long as there's been no s2idle |
| After an s2idle with the port empty, then hot-plug (ports A and B) | `Failed to lock pipehandler` at connect; High-Speed only |
| First connect to port B after s2idle | `Failed to lock pipehandler` at connect, and **nothing** enumerated on either bus. A replug then gave High-Speed only |
| s2idle with the hub attached (port A) | xHCI hang on resume, as described above; then High-Speed only |
| Reboot | SuperSpeed OK again on every port tested |

A hub power cycle, done in the hub's own firmware without unplugging the cable, doesn't recover SuperSpeed. Afterwards the hub's USB 3 tree links its downstream devices at SuperSpeed, but has no SuperSpeed path to the host, so those devices become invisible to Linux.

## Logs

### 1. Hot-plug after s2idle, port empty during sleep (port A)

```text
08:56:57 usb 1-1: USB disconnect, device number 2
08:56:58 xhci-hcd xhci-hcd.3.auto: remove, state 1
08:56:58 xhci-hcd xhci-hcd.3.auto: USB bus 2 deregistered
08:56:58 xhci-hcd xhci-hcd.3.auto: USB bus 1 deregistered
08:56:58 phy-apple-atc f03000000.phy: Failed to lock pipehandler
08:57:08 PM: suspend entry (s2idle)
08:58:57 PM: suspend devices took 1.090 seconds
08:58:57 PM: resume devices took 0.067 seconds
08:58:57 PM: suspend exit
08:59:43 phy-apple-atc f03000000.phy: Pipehandler lock not acked.
08:59:43 phy-apple-atc f03000000.phy: Failed to lock pipehandler
08:59:43 xhci-hcd xhci-hcd.3.auto: new USB bus registered, assigned bus number 1
08:59:43 xhci-hcd xhci-hcd.3.auto: new USB bus registered, assigned bus number 2
08:59:43 usb 1-1: new high-speed USB device number 2 using xhci-hcd
          (no SuperSpeed enumeration follows; bus 2 stays empty)
```

### 2. Second port after the same s2idle (port B, not used before the suspend)

```text
09:00:52 phy-apple-atc 703000000.phy: Pipehandler lock not acked.
09:00:52 phy-apple-atc 703000000.phy: Failed to lock pipehandler
09:00:52 xhci-hcd xhci-hcd.3.auto: irq 148, io mem 0x702280000
09:00:52 xhci-hcd xhci-hcd.3.auto: new USB bus registered, assigned bus number 1
09:00:52 xhci-hcd xhci-hcd.3.auto: new USB bus registered, assigned bus number 2
          (nothing enumerated on either bus)
09:02:36 phy-apple-atc 703000000.phy: Failed to lock pipehandler      [unplug]
09:02:41 phy-apple-atc 703000000.phy: Failed to lock pipehandler      [replug]
09:02:41 xhci-hcd xhci-hcd.3.auto: new USB bus registered, assigned bus number 1
09:02:41 xhci-hcd xhci-hcd.3.auto: new USB bus registered, assigned bus number 2
09:02:43 usb 1-1: new high-speed USB device number 2 using xhci-hcd
          (High-Speed only)
```

### 3. Good case: hot-plug without s2idle since boot (port A)

```text
08:46:44 usb 1-1: USB disconnect, device number 2
08:46:45 usb 2-1: USB disconnect, device number 2
08:46:45 phy-apple-atc f03000000.phy: Pipehandler lock not acked.
08:46:45 phy-apple-atc f03000000.phy: Failed to lock pipehandler
08:46:53 usb 1-1: new high-speed USB device number 2 using xhci-hcd
08:46:53 usb 2-1: new SuperSpeed USB device number 2 using xhci-hcd
```

### 4. s2idle with the hub attached: hang on resume (port A)

```text
08:47:59 PM: suspend entry (s2idle)
08:48:27 PM: suspend devices took 1.026 seconds
08:48:27 PM: resume devices took 2.141 seconds
08:48:27 usb 1-1.2: USB disconnect, device number 3
08:48:27 usb 2-1: USB disconnect, device number 2
08:48:27 usb 1-1: USB disconnect, device number 2
08:48:27 usb 2-1.3: USB disconnect, device number 3
08:48:27 usb 2-1.3.2: USB disconnect, device number 9
08:48:27 PM: suspend exit
          (no further USB messages; disconnect processing stalls here)
          (ps: three "kworker/N:1+usb_hub_wq" in D state; lsusb and sysfs reads block)
08:52:02 xhci-hcd xhci-hcd.3.auto: remove, state 1                    [user unplugs the hub]
08:52:07 usb 1-1.3: USB disconnect, device number 4
08:52:07 usb 2-1.3.4: USB disconnect, device number 10
08:52:18 usb 2-1.4: USB disconnect, device number 4
08:52:23 usb 2-1.4.2: USB disconnect, device number 7
08:52:28 usb 2-1.4.3: USB disconnect, device number 6
08:52:33 xhci-hcd xhci-hcd.3.auto: Unsuccessful disable slot 9 command, status 25
08:52:38 xhci-hcd xhci-hcd.3.auto: Unsuccessful disable slot 8 command, status 25
08:52:43 xhci-hcd xhci-hcd.3.auto: Unsuccessful disable slot 6 command, status 25
08:52:48 xhci-hcd xhci-hcd.3.auto: Unsuccessful disable slot 2 command, status 25
08:52:48 xhci-hcd xhci-hcd.3.auto: USB bus 2 deregistered
08:52:48 xhci-hcd xhci-hcd.3.auto: remove, state 4
08:52:48 xhci-hcd xhci-hcd.3.auto: Host halt failed, -110
08:52:48 xhci-hcd xhci-hcd.3.auto: Host controller not halted, aborting reset.
08:52:48 xhci-hcd xhci-hcd.3.auto: USB bus 1 deregistered
08:52:48 phy-apple-atc f03000000.phy: Pipehandler lock not acked.
08:52:48 phy-apple-atc f03000000.phy: Failed to lock pipehandler
08:52:49 phy-apple-atc f03000000.phy: Pipehandler lock not acked.
08:52:49 phy-apple-atc f03000000.phy: Failed to lock pipehandler
08:52:49 usb 1-1: new high-speed USB device number 2 using xhci-hcd
          (High-Speed only; bus 2 empty)
```

### 5. Earlier in the same boot: a different warning at dwc3 probe

```text
dwc3-apple f02280000.usb: late IOMMU probe at driver bind, something fishy here!
WARNING: drivers/iommu/iommu.c:656 at __iommu_probe_device.part.0+0x4c/0x210
```

This may be unrelated. It's included in case it matters.

## Notes

- The `Failed to lock pipehandler` message on **disconnect** appears in every case and doesn't predict failure. The same message at **connect**, just before the xHCI buses are registered, coincides with SuperSpeed failing.
- The behavior looks like ATC PHY or USB 3 pipe state that isn't restored after s2idle resume, on all ATC PHYs, not only the one in use when the system suspended.
- Not yet tested: lid-close vs. manual suspend; suspend length beyond about 2 minutes; s2idle followed by hot-plug on port C; whether the hang on resume eventually clears without a replug.
- Possibly related: [AsahiLinux/linux#497](https://github.com/AsahiLinux/linux/issues/497) (M2 Max, 6.19 and 7.0) reports devices attached during s2idle missing on resume after `xHC error in resume, USBSTS 0x401, Reinit`. That matches our hang case, but #497 doesn't report the pipehandler error or a High-Speed-only replug. _TODO: check whether the hang boot logged `USBSTS 0x401` on resume or `CMD_RUN timeout` on suspend, and whether `tuxvdmtool disconnect` (the workaround in #497) restores SuperSpeed._
- Happy to test patches, or collect more debug output (dynamic debug for `phy-apple-atc`, `dwc3`, `xhci_hcd`, or traces).

Attachments: _TODO: `asahi-diagnose` output, and full `journalctl -k -b <n>` for the affected boots_

