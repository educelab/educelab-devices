# ADRs

Architecture decision records (ADRs) are the design decisions behind the API. Each says what was decided, why, and what follows from it. Read the ones for the area you're changing before you change it.

| ADR | Decision |
|---|---|
| 0001 | [Device APIs are blocking and framework-free](0001-framework-free-blocking-device-apis.md) |
| 0002 | [Cameras return what the hardware produces and never decode raw files](0002-cameras-do-not-decode-raw-files.md) |
| 0003 | [Stages report machine coordinates; origins belong to consumers](0003-stages-report-machine-coordinates.md) |
| 0004 | [Lab firmware acknowledges every command](0004-lab-firmware-acknowledges-every-command.md) |
| 0005 | [Settings have no type field](0005-settings-have-no-type-field.md) |
| 0006 | [GenICam cameras share a core, with one backend per transport library](0006-genicam-cameras-share-a-core.md) |
| 0007 | [Preview is an explicit camera state](0007-preview-is-an-explicit-camera-state.md) |
| 0008 | [Timing settings are held, not just written](0008-timing-settings-are-held-not-just-written.md) |
| 0009 | [Preview keeps a capture's auto-exposure reach](0009-preview-keeps-a-captures-auto-exposure-reach.md) |
| 0010 | [Printers print images; layout belongs to consumers](0010-printers-print-images-layout-belongs-to-consumers.md) |
| 0011 | [MISHA LED sets share a firmware and differ by driver class](0011-misha-led-sets-share-a-firmware-and-differ-by-driver-class.md) |
