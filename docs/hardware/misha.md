# MISHA LED panels

LED panels used for spectral imaging, controlled over USB serial, with 16 LED positions
fitted in one of two [LED sets](#led-sets): the original (16 bands, 365–940 nm) or
VIS-NIR (420–940 nm, 1040 nm and a white working light). The
board design (Carlos Barrios, RIT, schematic rev 1.1, 2021) and the original firmware
(Reed Terdal, 2021) come from outside the lab; the lab owns its units and maintains
the firmware in [`firmware/misha/`](../../firmware/misha/README.md). Because the design
is external, units may differ in parts such as the USB-serial bridge. Record what each
unit has.

Board facts below come from the schematic and bill of materials in the lab's OneDrive
(EduceLab - General › FLEX › Photo Lab Outfitting › MISHA Spectral System), not from
inspecting a board.

Drivers: `educelab.devices.lights.misha.MishaLight` (original) and `MishaVisNirLight`
(VIS-NIR), one per LED set ([ADR 0011](../adr/0011-misha-led-sets-share-a-firmware-and-differ-by-driver-class.md)).
Manual check: `el-devices misha`.

## Identity

- **Name**: the `ID` reply's first field is `MISHA LED Panels`, or
  `MISHA LED Panels (VIS-NIR)` for a [VIS-NIR panel](#led-sets). Each driver class
  accepts only its own and refuses the other, naming the class to use.
- **Hardware revision**: `1.1`, as reported in the `ID` reply. This is the
  `HW_VERSION` define compiled into the firmware, not something read from the board,
  so it's only as accurate as whoever last edited the firmware.
- **Firmware versions**: `1.0.0` (from `usb-dslr-capture-demo`), and `2.0.0` and
  `2.1.0` (this repository). 2.1.0 adds the VIS-NIR LED set, chosen when the firmware
  is built; built for the original set it behaves as 2.0.0. `MishaLight` needs 2.0.0
  or newer, and VIS-NIR panels need 2.1.0. See the
  [version history](../../firmware/misha/README.md#version-history). **Verified**:
  `MISHA-2108d7a8` and `MISHA-e6a00ad8` both report firmware 2.0.0, hardware 1.1,
  2026-10-20; so does `MISHA_5d5bbef1`, 2026-11-23, and it reports 2.1.0 built for the
  original set on 2026-12-10.
- **USB-serial bridge**: Silicon Labs CP2102N, VID:PID `10C4:EA60`, with a factory
  unique 128-bit serial number. **Verified** on three units: `MISHA-e6a00ad8` and
  `MISHA-2108d7a8`, 2026-10-13 (one of them had factory serial `c6f2674f…`), and
  `MISHA_5d5bbef1` (factory serial `d840451d…`), 2026-11-23. Units come from an
  external design, so check each new one.

### What the firmware drives

- **Two boards per panel**: the main board carries an Arduino Nano module (ATmega328P,
  16 MHz); the second is the same PCB without it, reached over a cable that carries
  I²C and the brightness line.
- **Band enables**: one MCP23017 I/O expander per board, at I²C `0x21` on the main
  board (Arduino pin 4 drives its `A0` high) and `0x20` on the second. Arduino pin 7
  resets the main board's; the cable doesn't carry it to the second. Each expander
  output enables one LED position (1 to 16, expander pins 0 to 15), and the
  firmware's band table maps each band key to the positions it lights, the same on
  both boards. The enables are pulled down, so every band is off while the expanders
  are in reset.
- **Brightness**: Arduino pin D3 is one PWM line to every band's LED driver on both
  boards. The drivers (ST STCS2A) ramp their current on and off over about 1.8 ms,
  which limits how the firmware can dim (see
  [Brightness and exposure](#brightness-and-exposure)).
- **One band at a time**: all bands share the one brightness line, and each lit band
  draws about 1 A from the panel's 9 V, 4 A supply (about 2 A for VIS-NIR's 1040 nm,
  which lights two positions; see [LED sets](#led-sets)). Both driver classes declare
  `concurrency = ChannelConcurrency.EXCLUSIVE`. Because a band set to 0% doesn't turn
  the lit one off, the driver sends any level above 0 as at least 1%.
- **Power**: the Arduino Nano runs on USB power. Its VIN pin isn't connected, and its
  5 V pin supplies the expanders on both boards. The 9 V barrel jack (CUI PJ-002BH)
  feeds only the LED drivers, the fan header and the second board's drivers, through
  the power switch, a reverse-polarity diode and a 220 µF capacitor (**assumed**, from
  the schematic). So with the 9 V off, the board still answers and accepts commands
  but lights nothing. **Verified** on `MISHA_VISNIR_bc4a3981`, 2026-12-09.

### How a panel shows up on the host

| | Before naming | After naming |
|---|---|---|
| USB serial number | 32 hex digits, e.g. `c6f2674f1fc0ef1181095c04cce47fdf` | e.g. `MISHA_2108d7a8` |
| USB description | `CP2102N USB to UART Bridge Controller` | the product string, e.g. `MISHA LED Panels` (**verified** on macOS; on Linux **assumed**) |
| macOS port | e.g. `/dev/cu.usbserial-110` (named by USB location) | `/dev/cu.usbserial-MISHA_2108d7a8` (named by serial) |

The macOS port names are **verified**, 2026-10-13. On Linux the port
is `/dev/ttyUSB<n>` (**verified** 2026-11-23). Windows gives a renamed device a new
COM port number (**assumed**, from how Windows names CP210x ports).

**Linux needs the user in the serial group.** The kernel's `cp210x` driver handles
the bridge, so no vendor driver is needed, but the port belongs to `root` and the
`dialout` group (`uucp` on Arch). Opening it without that group fails with
permission denied. Run `sudo usermod -aG dialout $USER`, then **reboot**: logging
out may not be enough, because a running systemd user session, tmux server or IDE
remote server keeps the old groups. Check with `id`, not `getent group dialout`,
which reads the database rather than what your session has. **Verified** 2026-11-23:
`id` lacked `dialout` until a reboot. On Ubuntu, `brltty` may claim `10C4:EA60` as a
braille display, making the port disappear right after it appears; remove it with
`sudo apt remove brltty` (**assumed**, from reports about CP210x devices).

**Windows needs Silicon Labs' CP210x driver.** Without it the panel sits under
Device Manager's Other devices and gets no COM port. Install the CP210x Universal
Windows Driver from silabs.com (Simplicity Studio 5 also installs it) and replug.
The port's description is then the driver's name (`Silicon Labs CP210x USB to UART
Bridge (COM<n>)`), not the product string; discovery doesn't use the description.
**Verified** 2026-11-23.

## LED sets

The original and VIS-NIR LED sets use the same PCB (rev 1.1) and the same drive
components, resistors included. Only the LEDs at positions 1–3 differ (**assumed**,
from the VIS-NIR bill of materials and schematic, in the OneDrive folder above). The
lab has one VIS-NIR system, a pair of panels.

| Position | Original | VIS-NIR |
|---|---|---|
| 1, 2 | 365 nm, 385 nm (two bands) | 1040 nm, both lit together as one band |
| 3 | 395 nm | white |
| 4–16 | 420–940 nm | the same |

| | Original | VIS-NIR |
|---|---|---|
| Driver | `MishaLight` | `MishaVisNirLight` |
| Channels | `365nm` … `940nm` | `420nm` … `940nm`, `1040nm`, `white` (no wavelength) |
| Band keys | the wavelength, e.g. `450` | the wavelength, or `WHITE` |
| `ID` name | `MISHA LED Panels` | `MISHA LED Panels (VIS-NIR)` |
| USB serial number | `MISHA_<8 hex>` | `MISHA_VISNIR_<8 hex>` |
| USB product string | `MISHA LED Panels` | `MISHA LED Panels (VIS-NIR)` |
| `discover` backend, model | `misha`, `MISHA` | `misha-visnir`, `MISHA VIS-NIR` |
| Firmware | 2.0.0 or newer | 2.1.0 or newer, built with `MISHA_LED_SET_VISNIR` |

### The VIS-NIR parts

From the VIS-NIR bill of materials and the parts' datasheets (copies in the OneDrive
folder), **assumed**:

- **1040 nm**: EPIGAP OSA OCI-460 ID1040-XS
  ([distributor page](https://www.endrich.com/en/product-categories/sensors/optical-sensors/biosensoren-und-multileds/oci-460-id1040-xs-swir-led-1040nm)).
  Peak 1040 nm (1020–1060 nm), 40 nm FWHM, at most 1500 mA, per the preliminary
  datasheet of 2026-02-09. One at position 1 and one at position 2 on each board.
- **White**: Luxeon Star MR-5000-503-20S, a Lumileds LUXEON Rebel PLUS LX18-P150 on a
  20 mm star. 5000 K nominal, CRI 80, unbinned, at most 1000 mA. It's a working light
  for lighting the work area, expected to stay on for long periods.

### Current and heat

Every position has its own STCS2A driver with R1 = 0.2 Ω, which sets 500 mA, driving
a string of LEDs in series on each board: one for 365–420 nm (positions 1–4, so also
1040 nm and white), three for 940 nm and two for every other band (**assumed**, from
the schematic and the bill of materials). Each driver dissipates about
(9 V − the string's forward voltage) × 0.5 A:

| Band | Drivers lit (both boards) | Panel current | Each driver dissipates |
|---|---|---|---|
| VIS-NIR 1040 nm | 4 | about 2 A of the 4 A supply | about 3.7 W |
| VIS-NIR white | 2 | about 1 A | about 3.1 W |
| Any other band | 2 | about 1 A | up to about 3.1 W (850 nm, the hottest original band) |

Both new LEDs run below their rated maximum, but their drivers don't: see
[Thermal shutdown](#thermal-shutdown). The blower fan in the bill of materials is
unpopulated. A change to R1 or to the supply voltage changes every figure in this table.

The two-LED strings need most of the 9 V. The bill of materials measured them at 5.3–6.2 V
at 173 mA (530 nm highest), and they need more at 500 mA, plus about 0.35 V for the
driver (its 0.1 V sense voltage and dropout, per the datasheet). So 530 nm needs about
7–7.5 V, and the supply can't go much below 9 V.

### Thermal shutdown

**At 100%, the 1040 nm and white drivers overheat and switch themselves off.** The
STCS2A turns its output off when its junction reaches 155 °C and back on once it has
cooled by 25 °C (datasheet). Held on, a hot LED blinks off for a moment at a time and
comes back. The firmware doesn't notice, and `STATE` still reports the set level.
**Measured** on `MISHA_VISNIR_bc4a3981`, 2026-12-09 and 10: each run held one band
from cold and photographed the panel once a second, tracking each LED separately.

| Band and level | Each driver dissipates | Hold | First dropout |
|---|---|---|---|
| 1040 nm at 100% | about 3.65 W | 2 min | 33–48 s |
| White at 100% | about 3.05 W | 5 min | 127 s on one board, 297 s on the other |
| 1040 nm at 75% | about 2.7 W | 2 min, then 5 min | none in 2 min; 135 s in 5 min |
| White at 70% | about 2.1 W | 20 min | none |
| White at 60% | about 1.8 W | 20 min | none |

- **One board always tripped first**, for both bands, so the boards' cooling differs.
- **The trip point fits about 50 °C/W** from junction to air, the datasheet's figure
  for the recommended footprint with no extra copper (**estimate**). By that figure,
  white reaches about 115 °C at 60% and about 130 °C at 70% (unmeasured; the datasheet
  specifies operation up to 125 °C).
- **The working light**: hold white at 60% or less. 70% held for 20 minutes, but how
  much margin it leaves isn't known. Below 100% the light flickers at about 60 Hz, so
  frame and focus under it with exposures of 1/60 s or longer (see
  [Brightness and exposure](#brightness-and-exposure)).
- **1040 nm captures**: a single exposure at 100% is safe. On 99% Spectralon, 1040 nm
  needed 4.9 times the exposure of 730 nm, 14.5 times 850 nm and 15 times 940 nm (IDS
  U3-36PxXCP-M, 2026-12-10). Scaled to the Nikon Z 7II scans of 2026-11-05 (f/11,
  ISO 400, an original panel), that is about 2–5 s, well inside the 33 s before the
  first dropout. Don't hold 1040 nm on for framing or focusing, and let the panel rest
  between repeated captures.
- **A lower supply voltage won't fix it.** The supply is shared by every band, and the
  two-LED strings need about 7–7.5 V (see [Current and heat](#current-and-heat)). At
  7.5 V a 1040 nm driver would still dissipate about 2.9 W, more than the 2.7 W that
  tripped at 75% (**estimate**).
- **The fan the design leaves out probably would.** The bill of materials lists a Delta
  BFB04512HHA-DV52 blower (45 mm, 12 V) as FAN1, unpopulated, wired to the 4-way
  terminal J3 (black, white, yellow, red) on the 9 V supply. The LEDs, drivers and fan
  all mount on the back of the board, and the light shines through holes to the front.
  In the Gerbers, FAN1's footprint sits beside the driver grid, almost touching the
  first column: the drivers for positions 1–3, so 1040 nm and white on a VIS-NIR
  board. A blower draws air in through its face, here pointing away from the scene,
  and blows it sideways from an outlet along the board. The silkscreen doesn't show
  which way the outlet faces; it should face the drivers. Untested: repeat the 100%
  holds with a fan fitted.

Neither the firmware nor the driver limits brightness: the limits above are documented
instead, because single captures at 100% are safe and the fix belongs in the hardware
(decided 2026-12-10).

## Naming a panel

`MishaLight.discover()` and `MishaLight()` without arguments only recognize a panel
whose USB serial number contains `MISHA`, because recognizing it any other way means
opening its port (see [Hazards](#hazards)). Naming is optional: an unnamed panel still
opens with `MishaLight(serial_number="<factory serial>")` or `MishaLight("<port>")`.

Names are `MISHA_` and 8 random hex digits, so nobody has to keep a sequence. A
VIS-NIR panel is named `MISHA_VISNIR_` and 8 hex digits, which is how discovery tells
the LED sets apart without opening a port: a named panel whose serial number contains
`VISNIR` is VIS-NIR, and every other named panel is original.

```shell
python3 -c "import secrets; print('MISHA_' + secrets.token_hex(4))"
python3 -c "import secrets; print('MISHA_VISNIR_' + secrets.token_hex(4))"
```

**Use only letters, digits, and underscores.** On Windows, pyserial (3.5) reads the
serial number from the device instance ID and discards it if it has any other
character, taking it for an ID Windows made up. The port then reports an empty serial
(`hwid` shows `SER= LOCATION=…`) and discovery can't see the panel. **Verified**
2026-11-23: a panel named with a hyphen wasn't found on Windows; renamed with an
underscore, it was. The first two panels were named `MISHA-e6a00ad8` and
`MISHA-2108d7a8` (records below use those names); rename them to `MISHA_e6a00ad8` and
`MISHA_2108d7a8`.

To write the name (**verified** on `MISHA-e6a00ad8` and `MISHA-2108d7a8`, 2026-10-13,
including rewriting `MISHA-2108d7a8`'s product string after it was first programmed):

1. Install **Simplicity Studio 5**. Studio 6 doesn't support CP210x devices or Xpress
   Configurator (Silicon Labs community answer, 2026-10-13).
2. Plug in the panel and open **Xpress Configurator** from Compatible Tools.
3. Set the **Serial String** to the name. Optionally set the Product String to
   `MISHA LED Panels`, or `MISHA LED Panels (VIS-NIR)` for a VIS-NIR panel.
4. Leave the VID and PID as they are. The driver and the operating systems' CP210x
   drivers rely on `10C4:EA60`.
5. **Don't lock the configuration.** The lock is permanent; unlocked, the name can be
   rewritten (the CP2102N's configuration memory is rated for at least 20,000 writes,
   per its datasheet, Rev 1.3, §3.1.4).
6. Program the chip, unplug and replug the panel, and check that
   `el-devices discover` lists it.

The name lives in the bridge chip, so it stays with the board through power cycles and
firmware reflashes. Write the name on the panel's housing too.

## Transport

- USB serial at 9600 baud, 8N1 (the firmware's `Serial.begin(9600)`).
- Ports are opened exclusively, so a second program, or a second device object, can't
  open a port that's in use. On Linux and macOS this is an advisory lock that only
  stops programs that also lock the port ([xlc2.md](xlc2.md#finding-boards)).
- The transport never changes an open port's timeout: on Windows, doing it while a reply
  was arriving cut an XLC2 off ([xlc2.md](xlc2.md#transport)). Untested on a panel.
- ASCII lines ending in `\n`. The firmware trims surrounding whitespace, so `\r\n`
  also works.
- A command without a newline is still processed after about 1 second, when the
  firmware's `readStringUntil` times out (**assumed**, from Arduino's default stream
  timeout).

## Protocol

Firmware 2.0.0 and 2.1.0 follow [ADR 0004](../adr/0004-lab-firmware-acknowledges-every-command.md):
every command gets exactly one reply line, and a rejected command changes nothing.

**Verified** on `MISHA-2108d7a8` and `MISHA-e6a00ad8`, firmware 2.0.0, 2026-10-20, by
the hardware tests (see [Last run](#last-run)): `ID`, `STATE`, lighting each band,
switching bands, changing the lit band's level, `<nm>,0` on lit and unlit bands, `OFF`,
and all three `ERR` replies, each leaving the lit band as it was. Not exercised on
hardware: `?`, `0,<percent>`, and blank lines.

| Command | Effect | Reply |
|---|---|---|
| `ID` or `?` | Identifies the board. | `<name>,<hardware>,<firmware>`, e.g. `MISHA LED Panels,1.1,2.0.0` |
| `STATE` | Reports the lit band's key and its intensity. | `OK <key>,<percent>`, e.g. `OK 450,50` or `OK WHITE,40`, or `OK 0,0` if all are off |
| `<key>,<percent>` | Lights band `<key>` at `<percent>` (0–100) and turns off the others. If it's already lit, only its intensity changes. | `OK` |
| `<key>,0` | Turns off band `<key>` if it's lit; a different lit band stays on. | `OK` |
| `OFF`, or `0,<percent>` | Turns everything off. `0,0` is how 1.0.0 hosts do it. | `OK` |

Errors: `ERR unknown wavelength` (a number that isn't one of the LED set's bands),
`ERR intensity out of range` (above 100), and `ERR invalid command` (anything else,
including trailing characters such as `365,50x`, and a word the LED set doesn't have).
Blank lines are ignored and get no reply.

A band key is its wavelength in nm, or a word, matched ignoring case, for a band without
one:

- **Original**: 365, 385, 395, 420, 450, 470, 500, 530, 560, 590, 615, 630, 660, 730,
  850, 940. `1040` is an unknown wavelength and `WHITE` an invalid command, exactly as
  in 2.0.0.
- **VIS-NIR**: 420 to 940 as above, 1040, and `WHITE`. `365`, `385` and `395` are
  unknown wavelengths. `STATE` reports white as `WHITE`.

The driver's channel IDs are the wavelengths with `nm` appended, e.g. `"450nm"`, and
`"white"`.

Firmware 1.0.0 replied only to `ID` and to malformed commands (`Invalid command`), and
an unknown wavelength silently turned everything off. The driver refuses it.

## Timing

| Constant | Value | Why |
|---|---|---|
| `RESET_SETTLE_S` | 2.0 s | Opening the port resets the board (DTR), and it ignores commands until its bootloader hands over. **Verified**: ready about 1.67 s after the port opens. |
| `HANDSHAKE_TIMEOUT_S` | 2.0 s | Wait for the `ID` reply after the settle. `ID` takes about 36 ms. |
| `REPLY_TIMEOUT_S` | 1.0 s | Wait for `OK`/`ERR`. `STATE` takes about 19 ms, nearly all of it the reply crossing at 9600 baud (about 1 ms per character). |

Opening a panel therefore takes about 2 seconds.

**Measured** 2026-10-14 on `MISHA-e6a00ad8`, firmware 2.0.0, from macOS. A probe
opened the port, waited a set delay, and sent `ID` once, three times for each delay in
50 ms steps. Nothing answered at 1.55 s or less; everything answered from 1.60 s, and
the slower replies at 1.60 s and 1.65 s put the board ready at about 1.665 s. Most of
that is the bootloader: `setup()` itself has only about 20 ms of delays. Opening the
port took 5–115 ms more. Round trips over 20 tries: `ID` 36 ms median (max 37 ms),
`STATE` 19 ms (max 21 ms). Other units may boot at a different speed.

## State and recovery

- **Power-up and reset**: every band off (the firmware's `setup()`). Any reconnect
  that resets the board (most do; see Hazards) leaves it dark. **Verified** on both
  panels, firmware 2.0.0, macOS, 2026-10-20: a band lit at 25%, then the port closed
  without `OFF` and reopened, read back dark.
- **`STATE`** reports what the firmware last commanded, not what the LEDs are doing.
  A failed LED or a loose cable still reads as lit.
- **Driver**: `open()` reads `STATE` rather than changing anything, so reconnecting to a
  board that didn't reset leaves its band on. `level()` asks the panel every time.
  `close()` sends `OFF`; if the panel was unplugged, it logs a warning and closes
  anyway.
- **A reply that arrives after its timeout**: the driver discards unread input before
  each command, so a late `OK` can't be taken as the next command's reply.

## Brightness and exposure

**Run bands at 100% and set exposure with the camera.** Below 100% the light flickers,
so dimming a band changes brightness from frame to frame unless the exposure is long
enough. The exception is holding 1040 nm or white on for long periods: see
[Thermal shutdown](#thermal-shutdown). To trim exposure against a reference such as Spectralon, keep to these limits:

| Level | Exposure that stays within ~1% frame to frame |
|---|---|
| 95–100% | any tested (1/60 s to 1 s) |
| 90% | 1/15 s or longer |
| 25–80% | 1/4 s or longer |
| 10% | 1 s or longer |
| 5% | avoid: about half as bright as set |

At a looser 3%: 90% and up at any tested speed except 1/40 s, 80% at 1/15 s or longer,
and 50–70% at 1/8 s or longer. Exposures shorter than 1/60 s weren't tested; flicker
grows as exposure shortens, so expect even 95% to vary by a few percent at 1/125 s.

**Measured** 2026-10-14 at 530 nm on one panel running firmware 1.0.0 (the PWM code is
unchanged in 2.0.0), with a Nikon Z 7II photographing Spectralon: 10 RAW frames per
level and shutter speed, comparing the frame-to-frame spread of the mean against the
~1% spread at 100%. With 10 frames, differences under about 1% are within noise.

- **100% is steady.** Its spread was 0.7–1.4% at every shutter speed, with no rise at
  1/40 s, where flicker shows most. Any flicker at 100% is below that.
- **Dimming uses a ~60 Hz software PWM.** The firmware drives D3 with the SoftPWM
  library: Timer 2, a period of about 16.7 ms on a 16 MHz part (`SoftPWM.cpp`). Below
  100% the light blinks at that rate, so exposures that aren't a whole number of
  periods vary in brightness. Flicker was worst at 1/40 s (about 1.5 periods): 18% at
  50%, 2.5% at 90%. The results fit ~60 Hz; the frequency wasn't measured directly.
- **No shutter speed reliably avoids it.** 1/60, 1/30, and 1/15 s are close to whole
  periods at their nominal lengths, yet flickered by up to 7% between 50% and 80%. The
  camera's actual exposure times differ from the labels (cameras commonly time 1/60 s
  as 1/64 s), so don't rely on matching the period.
- **Brightness tracks the level from 25% to 100%**, within about 3% (at 1 s: 50% gave
  51.4%, 90% gave 92.1%, 95% gave 97.8%). Below that it falls off: 10% gave 8.4% and 5%
  gave 2.1%.
- **The LED drivers ramp over about 1.8 ms**, which explains the fall-off. Each
  driver's 22 nF slope capacitor sets its rise and fall time: 800 µs at 10 nF, linear in
  the capacitance (STCS2A datasheet, Rev 3). So each pulse of light is a trapezoid, and
  at low levels the pulses are shorter than a ramp. A model of a 60 Hz PWM with 1.8 ms
  ramps predicted 0.47× at 5% (measured 0.42×) and roughly bounds the flicker above.
  A newly lit band reaches full brightness about 2 ms after `OK` (**assumed**).
- **Faster PWM won't fix dimming on these boards.** With 1.8 ms ramps, a period below
  about 4 ms (above about 250 Hz) never lets the current settle: it climbs to full
  above 50% duty and falls to zero below it. Faster dimming would need smaller slope
  capacitors on every driver, a change to the boards.

## Hazards

- **The board runs on USB power.** The 9 V supply only lights the LEDs, so with it off
  or unseated, a panel answers and acknowledges every command but stays dark
  (**verified** on `MISHA_VISNIR_bc4a3981`, 2026-12-09). On a USB port that can't
  power the board, the port still appears and discovery still lists the panel, but
  nothing answers at any baud rate and opening fails with "no MISHA answered"
  (**verified** on `MISHA_5d5bbef1`, 2026-11-23). If nothing answers, try another port
  or a powered hub; if nothing lights, check the supply.
- **Opening the port resets the board.** The DTR line pulses when a port opens, which
  resets an Arduino-style board. Asking pyserial to keep DTR low doesn't reliably stop
  it on Linux or macOS. **Verified** on macOS: reopening a MISHA panel resets it (see
  [State and recovery](#state-and-recovery)), and it ignores commands for about 1.6 s
  after the port opens (see [Timing](#timing)). Any tool that opens ports to see what's there can reset
  *other* boards, e.g. an X-Carve's GRBL controller, which then loses its homing. So
  the driver never opens a port it hasn't matched from USB descriptors or been given
  explicitly.
- **UV bands.** The original set's 365, 385, and 395 nm are ultraviolet. `close()`
  turns everything off, but a crashed program can leave a band lit; the board keeps
  its state until it's told otherwise or reset.
- **Flashing the wrong LED set.** The firmware can't tell which LEDs are fitted.
  VIS-NIR firmware on an original panel lights 365 and 385 nm ultraviolet for `1040`
  and 395 nm for `WHITE`; original firmware on a VIS-NIR panel lights the 1040 nm LEDs
  for `365` and `385`, and white for `395`. After flashing, check the `ID` name. The
  driver refuses a panel whose name doesn't match its class, but it can't catch a
  panel named and flashed for the wrong set.
- **1040 nm is invisible.** A VIS-NIR panel lit at 1040 nm looks dark, so you can't
  tell by looking whether it's on. Ask `STATE`, or check with a camera without an IR
  cut filter.
- **1040 nm and white overheat at 100%.** Held on, their drivers switch off and back
  on by themselves within a minute or two, and the panel reports nothing wrong (see
  [Thermal shutdown](#thermal-shutdown)). Run the white working light at 60% or less,
  and don't hold 1040 nm on between captures.
- **Locking the bridge's configuration** in Xpress Configurator is permanent.

## Unknowns

- **How hot the drivers actually get.** The working-light limit rests on dropouts, not
  temperatures. Reading the hotter board's white STCS2A after 20 minutes at 70% would
  show its margin: under about 120 °C, 70% is comfortable; near 140 °C, keep to 60%.
- **Whether a fan stops the dropouts.** A blower beside the first column of drivers,
  blowing across them, then the 100% holds of 1040 nm and white repeated with the
  camera, would settle it.
- **The 1040 nm exposure on the Nikon Z 7II.** The 2–5 s under
  [Thermal shutdown](#thermal-shutdown) is scaled from another camera; one test shot
  would settle it.
- The 1040 nm LED's spectral width. The preliminary datasheet gives 40 nm FWHM, but a
  distributor lists 80 nm for the `-XS-T` variant. A spectrometer would settle it.
- Whether units beyond the three checked use the CP2102N, and what else they might use.
  Check each new unit's USB IDs.
- Boot time on units other than `MISHA-e6a00ad8`. `MISHA-2108d7a8` opened every time
  with the 2 s settle (2026-10-20), but wasn't timed; the probe described under
  [Timing](#timing) would settle it.
- The exact PWM frequency and current ramp time. An oscilloscope on D3 and on one
  band's LED current would settle both.
- Whether other bands, panels, and cameras flicker the same way; only 530 nm on one
  panel with one camera was measured. Repeating the exposure test would settle it.
- Where the ~1% frame-to-frame spread at 100% comes from (camera shutter or light).
  Repeating it with a steady DC light source would separate the two.

## Manual check

`el-devices misha` identifies the panel, steps through every band, and turns everything
off. It takes the LED set from the serial number (`MISHA_VISNIR_…` is VIS-NIR); pass
`--visnir` with `--port` or for an unnamed VIS-NIR panel. A wrong guess is refused, not
retried, and the error says whether to add or leave out `--visnir`. With no arguments
and named panels of both LED sets attached, it lists them and asks for
`--serial-number`.

The hardware tests (`pytest -m hardware tests/test_misha_hardware.py`) run
once per LED set, on the one named panel of that set attached, or on
`MISHA_SERIAL_NUMBER` if it names one; a set with no panel attached is skipped. They
light bands at 25%, and also check that the other set's keys are rejected and that
opening the panel with the other set's class is refused.

### Last run

**2026-12-10, original set on 2.1.0**, macOS (MacBook Pro), Python 3.12.
`MISHA_5d5bbef1`, firmware 2.1.0 built for the original set, hardware 1.1.

- `el-devices misha`: nothing lit when opened, every band from 365 to 940 nm
  acknowledged at 25%, nothing lit after all off. With `--visnir` it refused the
  panel and said to leave the flag out.
- Hardware tests: 27 passed, 31 skipped (the VIS-NIR set, and 1040 nm and white).

**2026-12-09, VIS-NIR**, macOS (MacBook Pro). `MISHA_VISNIR_bc4a3981`, firmware 2.1.0,
hardware 1.1.

- `el-devices discover` listed it as `misha-visnir`. `el-devices misha` read back every
  band, and refused the panel without `--visnir`, saying to add it.
- Hardware tests: 26 passed, 32 skipped (the original set and the UV bands).
- Band positions, checked by eye: each band from 420 to 940 nm lit the right colour at
  the same position on both boards, in order. `1040nm`, seen through a phone camera,
  lit two positions per board, and `white` lit the white LED on both.
- Hold tests and band brightness, 2026-12-09 and 10: see
  [Thermal shutdown](#thermal-shutdown).

**2026-10-20, original set**, macOS (Apple Silicon), Python 3.14. Two panels, both firmware 2.0.0,
hardware 1.1: `MISHA-2108d7a8` and `MISHA-e6a00ad8`. Raw logs: `misha-1-check.log`,
`misha-2-tests*.log`.

- `el-devices misha` on `MISHA-2108d7a8` (`/dev/cu.usbserial-MISHA_2108d7a8`): nothing
  lit when opened, every band from 365 to 940 nm acknowledged at 25%, nothing lit after
  all off.
- Hardware tests: 25 of 25 passed on each panel, about 23 s per run. That covers
  identification on current firmware, every band lit alone and turned off, lighting a
  band turning off the lit one, changing the lit band's level, zeroing an unlit band,
  all off, `ERR` for an unknown wavelength, an intensity over 100 and a malformed
  command (each changing nothing), and a reopened panel resetting dark.
