# Specification: Printers and the Brother PT-1950/1960

**Track ID:** label-printer_20261204
**Type:** Feature
**Created:** 2026-12-04
**Status:** Draft

## Summary

Add printers as a device category: a `Printer` role that prints black-and-white images onto the loaded media and reports what that media can take, a driver for the Brother PT-1950/1960 label printer over raw USB, a simulated printer, and the category's onboarding checklist.

## Context

The lab wants sample labels (a QR code and two lines of text) printed from acquisition software. The PT-1950/1960 it already owns has been worked out from P-touch Editor captures and test prints, recorded in `docs/hardware/pt-1950.md` with a working prototype in `docs/hardware/pt-1950/pt.py`:

- Jobs are `ESC i M`, `ESC i K`, `M 02` and PackBits raster lines of 112 dots, ending in `1A`, which prints, feeds and cuts.
- Status (`ESC @`, `ESC i S`) reports tape width and type. During a job the printer sends phase-change and "printing completed" messages.
- Jobs over about 4 KB go through only when the host reads those messages while sending.
- Only 12 mm tape is measured (head dots 13–94); 6, 9 and 18 mm are assumed.

Printers differ in what they can do (wider or longer media, color), so the role describes the loaded media and the printer's capabilities rather than assuming a label. Label layout (QR codes, text) belongs to consumers.

## User Story

As a developer of a consumer such as `pgs-scan`, I want to print an image I've laid out onto whatever media is loaded, and to know beforehand how large an image that media takes, so that I can print sample labels without Brother's software.

## Acceptance Criteria

**Role** (terms and signature approved by the maintainer before code)
- [x] `CONTEXT.md` gains the approved terms: at least the printer role and the loaded media.
- [x] A `Printer` role in `educelab.devices.printers` prints a sequence of images as one batch and returns once the printer reports it done, raising a `DeviceError` if the printer reports an error. The caller chooses whether the printer cuts after each label or only at the end of the batch; a printer that can't do the chosen option refuses it rather than faking it.
- [x] *(Widened in Task 2.1, approved 2026-12-04: images are of an `ImageKind`, bilevel, grayscale or color, and a printer lists the kinds it takes; the PT-1950/1960 takes bilevel.)* An image is a 2-D boolean numpy array: rows run across the media (row 0 at the top when the print reads left to right), columns along it, `True` is ink. The library never converts images: another dtype or shape raises `TypeError` or `ValueError`, as does an image taller than the media's printable height or an empty one, before anything is sent.
- [x] The role reports the loaded media (kind, width, printable height in dots) and the printer's resolution, read from the printer, so a consumer can size an image before printing. Capabilities other printers may have (color, cut options) have a place to go without changing the signature.
- [x] A simulated printer keeps what it printed, for consumers' tests.
- [x] A contract suite in `tests/contracts/printers.py`, passed by the simulated printer and the driver.
- [x] `docs/guide.md` lists the role in "Roles at a glance", describes its image layout, and adds image conversion to "What the library deliberately doesn't do".

**Driver**
- [x] `PTouchPrinter` (`educelab.devices.printers.ptouch`) talks to the PT-1950/1960 (`04f9:2019`) through pyusb, imported lazily and declared as an extra.
- [x] `discover()` lists attached printers by VID:PID with their USB serial numbers, without sending anything.
- [x] Opening reads status; a latched communication error is read once and cleared, and a real printer error (such as a cutter jam) raises. Opening without a cassette succeeds, and `media()` reports `None` (decided 2026-12-04).
- [x] Printing sends the job as Brother's software does and reads the status endpoint until "printing completed". A 5 KB or larger job prints on hardware.
- [x] Chained printing is tested on hardware early in the track: several labels in one job (`ESC i K` without `08`), with and without a cut between them, and whether the leader is fed once. The driver offers what's verified; without chaining, a batch prints as separate jobs, each cut.
- [x] Tape width maps to printable dots through a table that links to the hardware doc; widths not measured are marked assumed there.
- [x] Media detection is explored: which status bytes P-touch Editor uses to report the loaded tape (width, type, colors), recorded in the hardware doc.
- [x] On Linux, opening detaches the `usblp` kernel driver if it has claimed the printer, and a permission failure raises a `DeviceError` that names the udev rule.
- [x] On Windows, opening raises a clear `DeviceError` saying the driver needs libusb access the Brother driver holds; Windows support is filed as an issue.
- [x] Protocol tests run against a fake USB transport that replays the printer, including refusing a large job when the status endpoint isn't read.

**CLI**
- [x] `el-devices ptouch` shows status and loaded media; `el-devices ptouch test` prints a calibration pattern made with numpy (no Pillow).

**Docs**
- [x] `docs/hardware/onboarding/printers.md`: the checklist for a new printer model or media size (identity and status, media detection, geometry per media width, resolution along the media, cutting and leader, large jobs, the hardware tests).
- [x] `docs/hardware/pt-1950.md` documents Linux access: the udev rule for `04f9:2019` (its text, a file name, and the install and reload commands), what `usblp` and CUPS do with the printer, and how the driver handles them. Verified on a Linux machine.
- [x] The `docs-site_20261012` spec lists Brother `04f9` among the vendors its shipped rules file covers.
- [x] `docs/hardware/pt-1950.md` updated to the driver, with a Manual check from `el-devices ptouch`; the prototype `pt.py` removed once the driver covers it (`decode_prn.py` stays).
- [x] `product.md`, `tech-stack.md`, `CLAUDE.md` and the hardware index list the new category, extra and driver.

## Dependencies

- Existing code: `device.py` (`Device`, `DeviceInfo`), `errors.py`, `app/cli.py`, `tests/contracts/device.py`.
- Knowledge: `docs/hardware/pt-1950.md`, `docs/hardware/pt-1950/pt.py`.
- System: libusb (Homebrew or apt). On Linux, non-root access needs a udev rule, documented in this track; the docs-site track later ships it.

## Out of Scope

- Label layout: QR codes, text, fonts.
- Windows (spooler or WinUSB); filed as an issue.
- Other Brother models and other printer kinds, beyond leaving room for them in the role.
- Copies, cut marks and half cuts. A batch of identical images is just a sequence.
- Measuring 18 mm tape; that's a run of the onboarding checklist when tape arrives, filed as an issue.

## Technical Notes

- Approval needed (workflow.md): the new role's signature, the `CONTEXT.md` terms, and an ADR if the maintainer wants "printers take images; layout belongs to consumers" recorded as one.
- On Linux, `usblp` binds printer-class interfaces (7/1/2), so libusb can't claim the interface until it's detached, and CUPS may also open the printer (**assumed**; check in Phase 6).
- The udev rule's permission style (`MODE="0666"` or `TAG+="uaccess"`) follows the docs-site track's decision if made by then; otherwise use the style `usb3-vision.md` documents and note it.
- Extra name: `[usb]` (pyusb), so later USB devices can share it; libusb is installed manually like Aravis.
- The prototype's 0.6 s wait before a job isn't needed (verified); the driver can drop it.
- About 25 mm of tape is fed before each job, more than a third of a 66 mm label, which is why batches matter. A printer may report it through the role if the maintainer wants.
- P-touch Editor's two-copy captures differ from one-copy ones only in the `.prn` header's copies byte, so how Brother's port software sends copies on the wire is unknown.
- Hardware checks are batched into the final phase.

---

_Generated by Conductor. Review and edit as needed._
