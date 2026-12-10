# MISHA LED sets share a firmware and differ by driver class

A MISHA panel's LED set is which LEDs are fitted to its 16 positions. The original set has 16 bands from 365 nm to 940 nm. The VIS-NIR set fits 1040 nm LEDs at positions 1 and 2, lit together as one band, and a white working light at position 3, on the same PCB with nothing else changed (as far as the VIS-NIR bill of materials and schematic show). Panels with different LED sets are the same device with different channels, so they share everything but the band table:

- **Protocol**: unchanged apart from new band keys. 1040 nm is sent by its wavelength, `1040,<percent>`, and the white light, which has none, as a word: `WHITE,<percent>`. `STATE` answers `OK WHITE,<percent>` when white is lit. The white light's colour temperature goes in the hardware doc, not the key.
- **Firmware**: one sketch, `MISHA.ino`, with a table of band key to LED positions. The LED set is chosen when it's built, with `MISHA_LED_SET_VISNIR`; without it the sketch builds the original set, because VIS-NIR firmware on an original panel lights ultraviolet for `1040` and `WHITE`. Both sets report the same firmware and hardware versions; the `ID` name tells them apart (`MISHA LED Panels (VIS-NIR)`).
- **Driver**: one class per LED set, `MishaLight` and `MishaVisNirLight`, on a shared base, each declaring its channels statically. Opening a panel with the other set's class is refused with an error naming the right class, before anything is lit.
- **USB names**: VIS-NIR panels are named `MISHA_VISNIR_<8 hex>`, so discovery tells the sets apart from USB descriptors alone, without opening a port (which resets the board). An unqualified "MISHA" means the original LED set.

## Considered Options

- **A sketch per LED set**: nothing to choose when flashing, but the protocol code would be copied and drift apart. Arduino copies a sketch's folder to build it, so the two couldn't easily share a source file.
- **The LED set stored in EEPROM or read from a strap**: one firmware image for every panel, but the PCB has no strap, and EEPROM would need its own command and tooling to set, and a default for blank boards anyway.
- **One driver class that reads the LED set from `ID` when it opens**: fewer classes, but a light's channels wouldn't be known until it opened, and swapping a panel would change them under the consumer. Consumers declare channels when they build a rig.
- **The colour temperature in the white light's key** (e.g. `5000K`): names the part rather than what it's for, so fitting a different white LED would change the protocol.
- **The same `MISHA_<hex>` names for both sets**: discovery would have to open each port to ask, resetting every board it touches.

## When a new MISHA doesn't fit this

A new MISHA counts as another LED set only if it keeps:

- the drive structure: 16 positions on two MCP23017s at `0x21` and `0x20`, set alike on both boards;
- one shared PWM line, so the panel stays exclusive;
- the Arduino Nano behind a CP2102N;
- the protocol, apart from new band keys.

A PCB revision that keeps these stays inside, and every LED set then reports the new revision. A change to the drive current (R1) stays inside too, but the current and heat figures in the hardware doc must be worked out again. Anything else gets its own firmware, its own decision record, and probably its own hardware doc.

## Consequences

- Flashing a panel means building for its LED set. Flashing the wrong one lights the wrong LEDs (ultraviolet for `1040` on an original panel), so the firmware README warns about it and the driver refuses a panel whose `ID` name doesn't match its class.
- Each new LED set adds a band table to the sketch, a driver class and its entry in the `ID`-name lookup, a `discover` backend and an `el-devices setup check` backend, a USB name prefix, how `el-devices misha` picks the class, and a section of `docs/hardware/misha.md`.
- `MishaLight`'s API and the original set's protocol are unchanged, so hosts written for firmware 2.0.0 keep working.
