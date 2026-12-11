# MISHA firmware

## Flashing the controller code
### Choosing the LED set
The same sketch drives both LED sets the panels are built with. Build it for the
LEDs fitted to the panel you're flashing:

| LED set | Bands | `ID` name |
|---|---|---|
| Original (the default) | 365–940 nm, 16 bands | `MISHA LED Panels` |
| VIS-NIR | 420–940 nm, 1040 nm and white | `MISHA LED Panels (VIS-NIR)` |

For a VIS-NIR panel in the IDE, uncomment `#define MISHA_LED_SET_VISNIR` near the top
of `MISHA.ino` before uploading, and comment it out again afterwards so the next
panel isn't flashed with it by mistake. From the command line, pass the define as a
build property instead (below).

> [!WARNING]
> Flashing the wrong LED set lights the wrong LEDs. VIS-NIR firmware on an original
> panel lights 365 and 385 nm ultraviolet for `1040`, and 395 nm for `WHITE`. Original
> firmware on a VIS-NIR panel lights the invisible 1040 nm LEDs for `365` and `385`,
> and the white light for `395`. After flashing, open the Serial Monitor at 9600 baud
> with Newline, send `ID`, and check the name. Then light position 3: VIS-NIR firmware
> should light white for `WHITE,25`, and original firmware violet for `395,25`. The
> `educelab-devices` driver refuses a panel whose name doesn't match the class used to
> open it.

### Download Arduino software 
1. Download and install the Arduino IDE for your computer (macOS, Windows or Linux): https://www.arduino.cc/en/software

###  Setup to program the Arduino Boards
1. Open Arduino IDE
2. Go to Tools → Manage Libraries...
  - Search for `Adafruit MCP23017` and install version 2.3.2+
  - Search for `SoftPWM` and install version 1.0.1+
3. Close the Library Manager
4. Go to Tools → Board → Arduino AVR Boards and select `Arduino Nano`
5. Go to Tools → Processor and select `ATmega328P`
6. Go to Tools → Port and select the device you want to program
7. Set the LED set (above), then use the regular `Upload` button

### Flashing from the command line
With [`arduino-cli`](https://arduino.github.io/arduino-cli/), from this directory:

```shell
arduino-cli core install arduino:avr
arduino-cli lib install SoftPWM "Adafruit MCP23017 Arduino Library"
arduino-cli compile -b arduino:avr:nano:cpu=atmega328 MISHA
arduino-cli upload -b arduino:avr:nano:cpu=atmega328 -p <port> MISHA
```

For a VIS-NIR panel, build and upload in one step with the define:

```shell
arduino-cli compile -b arduino:avr:nano:cpu=atmega328 \
  --build-property compiler.cpp.extra_flags=-DMISHA_LED_SET_VISNIR \
  -u -p <port> MISHA
```

On Apple silicon, the AVR compiler needs Rosetta 2 (`softwareupdate --install-rosetta`).

## Protocol
The board listens on its USB virtual COM port at 9600 baud. Commands are ASCII lines
ending in `\n`. Opening the port resets the board, which ignores commands for about
2 seconds while it boots.

### Identifying the device
Sending `ID` (or `?`) asks the board to identify itself. It replies with a single
comma-separated line, `name,hardware revision,software version`:

```
> ID
< MISHA LED Panels,1.1,2.1.0
```

A VIS-NIR panel answers `MISHA LED Panels (VIS-NIR),1.1,2.1.0`.

Use this to confirm a serial port belongs to a MISHA board before sending LED commands.
The hardware revision tracks the PCB (currently 1.1); the software version tracks
`MISHA.ino` and is set by the `SW_VERSION` define at the top of that file.

### Commands
Only one band is lit at a time, at an intensity from 0 to 100 percent. A band's key is
its wavelength in nm, or a word for a band without one (`WHITE`, matched ignoring case).

| Command | Effect | Reply |
|---|---|---|
| `<key>,<intensity>` | Lights band `<key>` at `<intensity>` and turns off the others. If it's already lit, only its intensity changes, with no dark gap. | `OK` |
| `<key>,0` | Turns off band `<key>` if it's lit. If another band is lit, it stays on. | `OK` |
| `OFF` | Turns everything off. `0,0` does the same, for hosts written for 1.0.0. | `OK` |
| `STATE` | Reports the lit band's key and its intensity, or `0,0` if all are off. | `OK <key>,<intensity>` |

Every command is answered with exactly one line: `OK` (with the answer, for `STATE`) if
it was carried out, or `ERR <reason>` if it wasn't. A rejected command changes nothing.

| Example | Reply |
|---|---|
| `420,100` | `OK`: 420 nm at 100% |
| `590,50` | `OK`: 590 nm at 50%, 420 nm off |
| `590,80` | `OK`: 590 nm brightens to 80% |
| `420,0` | `OK`: nothing changes, 420 nm wasn't lit |
| `STATE` | `OK 590,80` |
| `OFF` | `OK`: everything off |
| `600,50` | `ERR unknown wavelength` |
| `590,101` | `ERR intensity out of range` |
| `590,` | `ERR invalid command` |

Band keys:

- **Original:** 365, 385, 395, 420, 450, 470, 500, 530, 560, 590, 615, 630, 660, 730,
  850, and 940.
- **VIS-NIR:** 420, 450, 470, 500, 530, 560, 590, 615, 630, 660, 730, 850, 940, 1040,
  and `WHITE`. `365`, `385` and `395` are answered with `ERR unknown wavelength`.
  `1040` lights two LEDs per board and can't be seen: a panel lit at 1040 nm looks
  dark. `STATE` reports the white light as `OK WHITE,<intensity>`.

## Version history
- **2.1.0**: The VIS-NIR LED set, chosen at build time with `MISHA_LED_SET_VISNIR`
  (adds `1040` and `WHITE`, drops `365`, `385` and `395`, and changes the `ID` name).
  Bands are kept in a table of key to LED positions, so a band can light more than one.
  Built without the define, it behaves as 2.0.0 apart from the version in `ID`.
- **2.0.0**: Every command is answered with `OK` or `ERR <reason>`. Unknown
  wavelengths, intensities above 100, and malformed commands are rejected without
  changing the LEDs; previously an unknown wavelength turned everything off silently,
  and only malformed commands got a reply (`Invalid command`). Added `STATE` and `OFF`.
  Changing the lit wavelength's intensity no longer blinks it off, and `<nm>,0` no
  longer turns off a different wavelength. The `ID` reply is unchanged. `MishaLight` in
  `educelab-devices` needs this version or newer.
- **1.0.0**: `ID` handshake added. Commands other than `ID` are not acknowledged.
