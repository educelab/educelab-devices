# XLC2 light controller

The XLC2 is a lab-built LED controller for the `pgs-scan` gantry rigs. It is an
Arduino-class board on USB serial. It drives a white DotStar pixel strip and the XL4
940 nm infrared array (the "XMount" LEDs). Its firmware lives in
[`firmware/xlc2/`](https://github.com/educelab/educelab-devices/tree/main/firmware/xlc2).
The firmware was copied from `pgs-scan` `dev` at `aed0b5e` (2022-11-01). It was updated
to 2.0.0 and 2.1.0 here (see [Version history](#version-history)).

**XLC1** was an earlier controller for one RGB strip. It is a separate device, not an
older revision of this board. Its units have been retired (maintainer, 2026-10-29), so
this package has no XLC1 driver or firmware. Its 1.1 firmware is in `pgs-scan` and in
this repository's history (commit `3f85a42`).

Driver: `educelab.devices.lights.xlc.XLC2`. Manual check: `el-devices xlc`.

## Start here

- **Give each board a unit ID.** Nothing in the USB descriptors tells two XLC2s apart,
    so firmware 2.1.0 stores an ID you set. See [Setting a unit ID](#setting-a-unit-id).
- **Close other programs that use serial ports before you probe.** Opening a port
    resets the board, and probing opens every port with a matching bridge. See
    [Finding boards](#finding-boards) and [Hazards](#hazards).
- **Check the firmware.** The driver needs 2.0.0 or newer. Don't reflash a rig's board
    until that rig moves to this package's drivers
    ([Compatibility](#compatibility-with-pgs-scan-dev)).
- **Find and open a board.** `discover()` lists candidate ports without opening them.
    `XLC2.probe()` handshakes with them and reports each XLC2's unit ID and firmware.
    Open a board with `port=`, or with `serial_number=` set to its unit ID.

## Where the facts come from

Unless marked otherwise, everything below is **assumed**. It comes from the firmware
source and from `pgs-scan`'s `XLC2` class (`pgs_scan/components/lights.py`, `dev`), not
from a board. The 2.0.0 replies were checked by compiling the sketch on a host against
stubbed Arduino libraries, not on a board.

## Identity

- **Handshake reply**: `EduceLab XLC2,1.0,2.1.0,<unit ID>` from 2.1.0, with the unit ID
    empty until one is set; `EduceLab XLC2,1.0,2.0.0` in 2.0.0; `EduceLab XLC2 (FW 1.2.0)`
    before.
- **Unit ID**: 1–16 characters from `A–Z`, `a–z`, `0–9`, `_` and `-`. `<U,id>` stores it
    in the Nano's EEPROM (see [Setting a unit ID](#setting-a-unit-id)). The lab labels
    units `XLC2-NN`; nothing enforces it.
- **Hardware version**: `1.0`, the `HW_VERSION` define compiled into the firmware. Like
    MISHA's, it is a label. The board doesn't report it.
- **Lights**: an Adafruit DotStar strip, 60 LED/m, white 6000–6500 K (`XLSγ` in
    `pgs-scan`), and the EduceLab XL4 IR940 array (`XL4`). These are `pgs-scan`'s labels.
    They are not checked against the hardware.
- **USB IDs**: `pgs-scan` searches for VID `0x1A86` (the generic WCH CH340) or `0x04D9`
    (Holtek). Neither identifies an XLC2. Only the handshake does so reliably.

### How an XLC2 shows up on the host

**Verified** on one XLC2 on macOS, 2026-10-29, with `pyserial-ports -v`:

| | |
|---|---|
| Port | `/dev/cu.usbmodem00001` |
| USB VID:PID | `04D9:B534` |
| USB serial number | `0000` |
| USB description | `USB TO UART BRIDGE` |

`04D9:B534` is a Holtek HT42B534 USB-to-UART bridge (**assumed**, from the VID:PID).

Its serial number `0000` is a placeholder, not a unique value. Its descriptors can't
tell this XLC2 from another XLC2, or from any other HT42B534. Unlike MISHA's CP2102N,
this board's descriptors can't be rewritten (maintainer, issue #37, 2026-11). That is
why the unit ID lives in the firmware's EEPROM instead.

The `usbmodem` name suggests the bridge is a USB CDC device, which macOS names from the
serial number (**assumed**). Other units may have other bridges, since `pgs-scan` also
searches for the CH340's VID.

On Windows 11 (2026-11-02, the same board as COM4) it has the same VID:PID and serial
number. Windows binds Microsoft's in-box CDC driver. pyserial reports the description
`USB Serial Device (COM4)` and the manufacturer `Microsoft`. **Verified**.

### What the firmware drives

- A 222-pixel DotStar strip on hardware SPI, color order BRG, always set to grey
    (`r = g = b`).
- The XL4 array, one PWM output on pin 6.
- Both start off at power-up.
- **Lit together**: the strip and the array have separate outputs, so `XLC2` declares
    `concurrency = ChannelConcurrency.INDEPENDENT`. **Verified**: both lit at once,
    2026-11-19 (see [Last run](#last-run)).
- **Flashes on reset**: the strip flashes briefly at some point when the port opens
    (**verified**, observed by the maintainer, 2026-10-29). This is harmless, but a camera
    exposing while the port opens could catch it.
- **Likely cause of the flash** (**assumed**): the Nano's bootloader blinks its LED on
    D13, which is also the SPI clock to the strip. Stray bits reach the strip until
    `setup()` clears it.

### Finding boards

Opening a port resets the board behind it (DTR). A reset loses an X-Carve's homing and
turns an XLC2's lights off. `discover()` never opens a port. `XLC2.probe()` and
`XLC2(serial_number=...)`, which uses it, open a port only if both of these hold:

- Its VID:PID is a bridge seen on XLC2s: `04D9:B534` (Holtek HT42B534) or `1A86:7523`
    (WCH CH340, which `pgs-scan` searches for; **assumed**, no CH340 unit checked yet).
- It opens. Every serial port is opened exclusively, so a port another program holds
    is skipped.

    - On Windows, the lock stops any program.
    - On Linux and macOS, pyserial takes an advisory `flock`. It only stops programs that
        also lock the port: this package, or pyserial with `exclusive=True`.
    - `screen`, `minicom` and a plain pyserial script don't lock, so their boards can
        still be reset. Close them before probing.

The allowlist must never include another driver's ports. The X-Controller is an FTDI
`0403:6001` and MISHA is a CP2102N `10C4:EA60`. A test checks that the bridges' vendor
IDs don't overlap.

Probing opens all candidates at once. A probe takes about 4 s however many there are:
2 s for the reset to settle, then up to 2 s for the handshake. A port that doesn't
answer with an XLC2 handshake is skipped and logged at debug level.
`XLC2(serial_number=...)` keeps the matching board's port open from the probe, so that
board is reset once, not twice.

## Hazards

- **Probing resets other boards on the same bridge.** `XLC2.probe()`,
    `XLC2(serial_number=...)` and `el-devices xlc` without `--port` open every unlocked
    port with an XLC2's bridge (see [Finding boards](#finding-boards)). That resets any
    other CH340 or HT42B534 board on the host. The X-Controller and MISHA panels are on
    other bridges, so probing doesn't reset them.
- **Reflashing a board in use.** `pgs-scan` `dev` refuses 2.0.0 boards (see
    [Compatibility with `pgs-scan` `dev`](#compatibility-with-pgs-scan-dev)). Reflash a
    rig's board only when that rig moves to this package's drivers.

## Manual check

Run `el-devices xlc` to identify an XLC2, light its white strip and then its 940 nm array
in turn, and turn both off. The 940 nm array is invisible, so check it with a camera.
`--level` (default 0.25) and `--dwell` (default 2 s) set how bright and how long.

With no `--port` or `--serial-number`, the tool finds the board by probing, which resets
every board on an XLC2's USB bridge. Only `--port` skips probing. `--serial-number` takes
a board's unit ID and still probes to find it. The two can't be combined. `--set-id ID`
stores a unit ID instead of lighting the board (firmware 2.1.0 or newer), so it can't be
combined with `--level` or `--dwell`. Dated runs are in [Hardware runs](#hardware-runs).

### Still owed

Issue #39 tracks these.

- Run `el-devices xlc` with no port while the X-Carve is attached and homed. The
    X-Carve must stay homed.
- Check exclusive open on Windows (and Linux, if a rig is available), and for MISHA and
    X-Carve ports.
- Record the VID:PID of any unit with a CH340.

## State and recovery

- Nothing persists. Both outputs are off after a reset, including the reset that opening
    the port causes.
- The board can't report its outputs, so the driver's levels are the last ones it set.
- The driver turns both outputs off on open and close, as `pgs-scan` does. It sends each
    off command even if the other fails, so a missed reply can't leave the 940 nm array
    lit.

## Transport

- 9600 baud, 8N1, through the board's USB virtual COM port.
- Opening the port resets the board (DTR). `pgs-scan` waits 2 s before sending the
    handshake. The firmware prints no boot banner.
- Replies end in `\r\n` (Arduino `Serial.println`).
- **On Windows, changing the port's timeout while a reply is arriving kills the
    link.** **Verified** on Windows 11 with pyserial 3.5, 2026-10-30 and 2026-11-02:

    - Setting `Serial.timeout` just after sending `<?>` cut the reply to a few bytes
        plus garbage (`Edu\x16%`, `du\x00\x16%`).
    - After that, the same handle got nothing for at least 6 s.
    - DTR and RTS stayed asserted and the port's settings were unchanged.
    - The board didn't reset. It boots in under 2 s and never answered again.
    - Closing and reopening the port brought it straight back.
    - Changing the timeout while nothing was arriving was harmless.

    pyserial applies a timeout change on Windows by reconfiguring the whole port
    (**assumed**). Which part stays wedged is **unknown**: the in-box CDC driver, the
    HT42B534 or the firmware.

    So the transport opens each port with a fixed 50 ms read timeout and never changes
    it. `read_line` polls up to its own deadline.

    Library 0.3.0 changed the timeout right after sending the handshake. It never found
    an XLC2 on Windows (see the [2026-11-02 run](#run-of-2026-11-02)).

    The fixed timeout has been run on Windows only from the `fix/serial-fixed-timeout`
    branch. No released version has been tried on Windows with an XLC2.

## Protocol (2.1.0)

Commands are framed by `<` and `>`. Anything outside a frame is ignored, so a trailing
line ending is harmless.

- A `<` inside a frame starts a new frame and drops the unfinished one.
- Commas separate fields. Spaces around a number are allowed.
- A frame longer than 31 characters is rejected.

`<?>` or `<ID>` (any case) is the handshake. The reply is one line:
`name,hardware version,firmware version,unit ID`. The first three fields have the same
shape as MISHA's. The unit ID is empty until one is set (ADR 0004).

```
> <?>
< EduceLab XLC2,1.0,2.1.0,XLC2-01
```

Every other command gets exactly one line back: `OK` if the board carried it out, or
`ERR <reason>` if not (ADR 0004). A rejected command changes nothing. Levels are whole
numbers from 0 to 255.

| Command | Effect |
|---|---|
| `<B,n>` | Every strip pixel to grey `n` |
| `<X,n>` | XL4 PWM duty `n` |
| `<S,a,b,c,d>` | Clears the strip, then sets four segments (pixels 0–54, 55–110, 111–166, 167–221) to grey `a`–`d` |
| `<L,i,n>` | Pixel `i` (0–221) to grey `n` |
| `<U,id>` | Stores unit ID `id` in EEPROM (2.1.0) |

The driver uses `<B>` for channel `white` and `<X>` for channel `940nm`. These channel
IDs are stable. Consumers store them in presets and metadata (`pgs-scan` does, and keeps
its own display labels `XLSγ` and `XL4`), so renaming one is a breaking change.

A level is the duty divided by 255. Every whole duty from 0 to 255 survives the round
trip through a level exactly, which a test pins.

| Reply | Cause |
|---|---|
| `ERR unknown command` | The command letter isn't one of these, or the frame is empty |
| `ERR invalid command` | Wrong number of fields, a value that isn't a number from 0 to 255, a unit ID that isn't 1–16 allowed characters, or a frame that's too long |
| `ERR index out of range` | `<L>` with an index past the strip |

2.0.0 is the same, except that its handshake has no fourth field and `<U>` gets
`ERR unknown command`.

### Setting a unit ID

```shell
el-devices xlc --port /dev/cu.usbmodem00001 --set-id XLC2-01
```

or call `XLC2.set_unit_id("XLC2-01")` on an open board. With no port,
`el-devices xlc --set-id` probes, and it refuses unless exactly one XLC2 answers.

The firmware writes the ID to EEPROM as a magic byte (`0xEC`), a length, then the
characters. Blank EEPROM (`0xFF`) has no magic byte, so it reads as unset. The magic
byte is cleared before the characters are written and set last. A write cut short
therefore reads as unset, not garbled.

The ID survives power cycles and reflashing from the Arduino IDE, because uploading a
sketch through the Nano's bootloader leaves EEPROM alone (**verified**, 2026-11-18). A
board that has never had an ID reports an empty field (**verified** on one board).

## Protocol before 2.0.0 (FW 1.2.0)

Boards in the field run this protocol until they're reflashed. Framing is the same as
2.0.0, except that the receive buffer holds 31 characters and extra characters
overwrite the last one. Values are clamped to 0–255, not rejected.

| Command | Effect | Lines sent back |
|---|---|---|
| `<?>` | Identify | `EduceLab XLC2 (FW 1.2.0)` |
| `<B,n>` | Every strip pixel to grey `n` | `Got a brightness command`, `Setting brightness to n` |
| `<X,n>` | XL4 PWM duty `n` | `Got a xmount command` |
| `<S,a,b,c,d>` | As in 2.0.0 | `Got a segment command` |
| `<L,i,n>` | Pixel `i` to grey `n` | `Got an index command` |
| anything else | Nothing | `Unknown Command`, `Unknown Command` |

`pgs-scan` uses only `<?>`, `<B,…>` and `<X,…>`.

A host can't rely on any reply to tell success from failure. Some commands send one
line, some send two, and an unknown command looks the same as a failure.

This firmware has two hazards, both fixed in 2.0.0:

- **Missing fields**: a command with too few fields (for example `<S,10>`) passes a null
    pointer to `atoi`. On AVR this reads whatever is at address 0. The value is garbage,
    not a crash (**assumed**).
- **`<L>`**: the firmware doesn't check the index. `Adafruit_DotStar::setPixelColor`
    ignores indices past the strip (**assumed**). `<L>` also shares its brightness
    variable with `<B>`.

## Unknowns

- The USB-serial bridge in the units not yet checked, and whether they're all Nanos.
    Plug in each unit and record its `list_ports` entry to settle this.
- Whether CH340 units use PID `7523`, the only CH340 PID probed.
- Whether probing leaves a homed X-Carve homed. It should, because its FTDI bridge isn't
    on the allowlist, but nobody has tried it with both attached.
- Whether exclusive open behaves on Windows and Linux as on macOS.
- The XL4's current and thermal limits at full duty.
- Whether any deployed unit runs firmware other than 1.2.0.
- What a mid-reply timeout change on Windows wedges: the CDC driver, the HT42B534 or
    the firmware. Reopening the port resets the board and reconfigures the port, so the
    probes so far can't tell. This doesn't matter while the transport never changes the
    timeout.

## Version history

- **2.1.0**: adds a unit ID. `<U,id>` stores it in EEPROM, and the handshake reports it
    as a fourth field, empty until set. Drivers for 2.0.0 that split the reply into
    exactly three fields don't recognize it.
- **2.0.0**: every command is answered with `OK` or `ERR <reason>`, and the debug lines
    are gone. The firmware rejects these without changing anything: values outside 0–255,
    missing or extra fields, pixel indices past the strip, and over-long frames. The
    handshake reply is now `name,hardware version,firmware version`, like MISHA's. `<ID>`
    is accepted as well as `<?>`. A `<` inside a frame starts a new one. The
    `educelab-devices` driver requires this version.
- **1.2.0**: as used by `pgs-scan` `dev` (see
    [Protocol before 2.0.0](#protocol-before-200-fw-120)).

## Flashing

Open `firmware/xlc2/XLC2_firmware/` in the Arduino IDE, or use
[`arduino-cli`](https://arduino.github.io/arduino-cli/). The sketch needs the
**Adafruit DotStar** library. The board is an **Arduino Nano** (maintainer, 2026-10-29).
The maintainer flashed 2.0.0 to it from the Arduino IDE. The `arduino-cli` route is
untried:

```shell
arduino-cli lib install "Adafruit DotStar"
arduino-cli compile -b arduino:avr:nano firmware/xlc2/XLC2_firmware
arduino-cli upload -b arduino:avr:nano -p <port> firmware/xlc2/XLC2_firmware
```

Nanos with the old bootloader need `arduino:avr:nano:cpu=atmega328old` instead. Which
bootloader this board has is **unknown**.

## Compatibility with `pgs-scan` `dev`

Checked by reading `pgs_scan/components/lights.py` on `dev` against the 2.0.0 replies,
2026-10-29:

- **Handshake**: `XLC2` matches `EduceLab XLC2 (FW 1.\d.\d)`. The 2.0.0 reply doesn't
    match, so `dev` logs `Invalid handshake response` and disconnects.
- **Commands**: `dev` sends only `<B,…>` and `<X,…>`, and both are still valid. It never
    reads replies after the handshake, so it would ignore the `OK` lines, as it ignored
    the old debug lines.

## Hardware runs

### Last run

2026-11-19, macOS 27.2.1, Python 3.12, pyserial 3.5, branch `light-concurrency`. The
HT42B534 board (VID:PID 04D9:B534) at `/dev/cu.usbmodem00001`, unit ID `XLC2-01`,
firmware 2.1.0, hardware 1.0, the only USB-serial device attached.

- **White and 940 nm lit together**: `test_channels_stay_lit_together` lights both and
    holds them for 3 s. At 0.25, and at white 0.1 with 940 nm 0.25, the light was too
    bright to tell for sure. With both at 0.1, both were on at the same time
    (maintainer, watching the 940 nm array through a camera). This backs the
    `INDEPENDENT` declaration. The test's assert only checks that the board acknowledged
    both commands, so the result rests on watching the rig.

### Run of 2026-11-18

2026-11-18, macOS 27.2, Python 3.12, pyserial 3.5, the HT42B534 board at
`/dev/cu.usbmodem00001` (serial `0000`), the only USB-serial device attached. Branch
`xlc2-unit-id`.

On 2.0.0, before reflashing:

- `XLC2.discover()` listed the port without opening it; `XLC2.probe()` found the board
    (firmware 2.0.0, no unit ID) in 2.0 s.
- `el-devices xlc` with no port probed, found the board, and lit and cleared both
    channels.
- `pytest -m hardware tests/test_xlc_hardware.py`: 9 passed, 2 skipped (unit ID).
- **Exclusive open**: with the port held by one process, `el-devices xlc --port`
    in another failed with `Could not exclusively lock port … [Errno 35] Resource
    temporarily unavailable`, without resetting the board; a probe skipped the port. Once
    the first process closed it, the port opened normally.

Flashed 2.1.0 from the Arduino IDE (maintainer):

- `el-devices xlc` reported `(no ID)`; `--set-id XLC2-01` was acknowledged, and
    `--serial-number XLC2-01` then found and opened the board by probing.
    `--serial-number XLC2-02` failed with `no XLC2 has unit ID 'XLC2-02'; found XLC2-01
    at /dev/cu.usbmodem00001`.
- `XLC2_UNIT_ID=XLC2-01 pytest -m hardware tests/test_xlc_hardware.py`: 11 passed.
- The ID was still `XLC2-01` after a power cycle (unplug and replug; same port name)
    and after reflashing 2.1.0 from the Arduino IDE.

### Run of 2026-11-02

2026-11-02, Windows 11, Python 3.12, pyserial 3.5, the same board at COM4. This was the
`fix/serial-fixed-timeout` branch, which never changes the port's timeout.

- `el-devices xlc`: found `XLC2 at COM4, firmware 2.0.0, hardware 1.0`, then set white
    and 940 nm to 25% and turned all off, with no errors. On library 0.3.0 the same check
    failed with `DeviceNotFound` (see [Transport](#transport)).

### Run of 2026-10-29

2026-10-29, macOS, the XLC2 at `/dev/cu.usbmodem00001` (HT42B534 bridge, serial `0000`),
flashed with 2.0.0 from the Arduino IDE by the maintainer. Its port kept the same name
after flashing.

- `el-devices xlc`: handshake `EduceLab XLC2,1.0,2.0.0`; `<B,64>`, `<X,64>` and the
    zeros each answered with one `OK`.
- `pytest -m hardware tests/test_xlc_hardware.py` with `XLC2_PORT` set: 8 passed. Each
    channel and all-off were acknowledged, and `<B,256>`, `<B>`, `<L,222,9>` and `<Q>`
    were rejected with the documented reasons. **Verified**: the [2.0.0 protocol](#protocol-210).
