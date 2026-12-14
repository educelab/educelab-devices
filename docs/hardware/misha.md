# MISHA LED panels

LED panels used for spectral imaging, controlled over USB serial. Each has 16 LED
positions, fitted with one of two [LED sets](#led-sets): the original (16 bands,
365–940 nm) or VIS-NIR (420–940 nm, 1040 nm and a white working light).
Driver classes: `educelab.devices.lights.misha.MishaLight` (original) and
`MishaVisNirLight` (VIS-NIR), one per LED set ([ADR 0011](../adr/0011-misha-led-sets-share-a-firmware-and-differ-by-driver-class.md)).
Manual check: `el-devices misha`.

## Start here

- **Set up the machine.** Linux needs your user in the serial group, and Windows needs
  Silicon Labs' CP210x driver
  ([How a panel shows up](#how-a-panel-shows-up-on-the-host)).
- **Plug in the USB cable and switch on the 9 V supply.** The board runs on USB power;
  the supply only lights the LEDs ([Hazards](#hazards)).
- **Name each panel.** `el-devices discover`, `MishaLight()` and `MishaVisNirLight()`
  find named panels; unnamed ones need a serial number or port
  ([Naming a panel](#naming-a-panel)).
- **Use the driver class for the panel's LED set.** `MishaVisNirLight` for a VIS-NIR
  panel, `MishaLight` for an original one. Each refuses the other's panels
  ([LED sets](#led-sets)).
- **Check the firmware.** `MishaLight` needs 2.0.0 or newer and `MishaVisNirLight`
  2.1.0. `el-devices misha` prints the panel's version ([Identity](#identity)).
- **Check the panel with `el-devices misha`.** On an original panel it lights the
  ultraviolet bands too ([Manual check](#manual-check)).
- **For captures, run bands at 100% and set exposure with the camera.** Dimming makes
  the light flicker ([Brightness and exposure](#brightness-and-exposure)). Keep the
  white working light at 70% or less in an open room, and don't leave 1040 nm on
  between captures ([Thermal shutdown](#thermal-shutdown)).
- **Allow about 2 s to open a panel.** Opening usually resets the board, so every band
  starts off ([Timing](#timing)).

## Where the facts come from

The board design (Carlos Barrios, RIT, schematic rev 1.1, 2021) and the original firmware
(Reed Terdal, 2021) come from outside the lab. The lab owns its units and maintains
the firmware in [`firmware/misha/`](https://github.com/educelab/educelab-devices/blob/main/firmware/misha/README.md). The design is external, so
units may differ in parts such as the USB-serial bridge. Record what each unit has.

Unless marked **verified**, board facts on this page come from the schematic, bill of
materials and Gerbers that RIT provided, not from inspecting a board. The marked ones
come from at most four units. Each verified fact links to the evidence file that
records its run, with the unit and setup ([Hardware runs](#hardware-runs)).

## Identity

A panel identifies itself in two ways. The `ID` command ([Protocol](#protocol)) replies
with its name, hardware revision and firmware version: `<name>,<hardware>,<firmware>`.
Those are the same on every panel with the same build. Its USB-serial bridge carries a
serial number, which tells one panel from another once it's named
([Naming a panel](#naming-a-panel)).

- **Name**: which LED set the firmware was built for. `MISHA LED Panels` for the
  original set, `MISHA LED Panels (VIS-NIR)` for the [VIS-NIR set](#led-sets). Each
  driver class accepts only its own and refuses the other, naming the class to use.
- **Hardware revision**: the PCB revision, `1.1` on every panel checked. It's a
  `HW_VERSION` define compiled into the firmware, not read from the board, so it's only
  as accurate as whoever last edited the firmware.
- **Firmware version**: the lab's firmware in
  [`firmware/misha/`](https://github.com/educelab/educelab-devices/blob/main/firmware/misha/README.md#version-history).
  The driver classes check it on every open, and refuse a panel that's too old.

    | Version | What it changed | Needed by |
    |---|---|---|
    | 1.0.0 | The `ID` reply, from `usb-dslr-capture-demo`. Only `ID` and malformed commands get a reply. | nothing here |
    | 2.0.0 | Every command answered with `OK` or `ERR` ([ADR 0004](../adr/0004-lab-firmware-acknowledges-every-command.md)), and `STATE` and `OFF` added. | `MishaLight` |
    | 2.1.0 | The VIS-NIR LED set, chosen when the firmware is built. Built for the original set, it behaves as 2.0.0. | `MishaVisNirLight` |

- **Serial number**: the bridge's USB serial number. A factory-unique 32 hex digits
  until it's named, then `MISHA_<8 hex>` or `MISHA_VISNIR_<8 hex>`.
- **USB-serial bridge**: Silicon Labs CP2102N, VID:PID `10C4:EA60` (**verified** on the
  three original panels checked; the VIS-NIR panel has the same USB IDs). The design is
  external, so check each new unit.

### What the firmware drives

This section is from the schematic; units may differ.

- **Two boards per panel**: the main board carries an Arduino Nano module (ATmega328P,
  16 MHz). The second board is the same PCB without the Nano. A cable joins them and
  carries I²C, the brightness line and the 9 V supply.
- **Band enables**: each board has one MCP23017 I/O expander. Each expander output
  enables one LED position (1 to 16, expander pins 0 to 15). The firmware's band table
  maps each band key to the positions it lights, the same on both boards.

    - The main board's expander is at I²C `0x21`; Arduino pin 4 drives its `A0` high.
    - The second board's is at `0x20`.
    - Arduino pin 7 resets the main board's expander. The cable doesn't carry that
      line to the second board.
    - The enables are pulled down, so every band is off while the expanders are in
      reset.

- **Brightness**: Arduino pin D3 sends one PWM line to every band's LED driver on both
  boards. The drivers (ST STCS2A) ramp their current on and off over about 1.8 ms.
  That limits how the firmware can dim (see
  [Brightness and exposure](#brightness-and-exposure)).
- **One band at a time**: all bands share the one brightness line. Each lit band draws
  about 1 A from the panel's 9 V, 4 A supply, and VIS-NIR's 1040 nm, which lights two
  positions, about 2 A ([Current and heat](#current-and-heat)).

    - Both driver classes declare this as `concurrency = ChannelConcurrency.EXCLUSIVE`.
    - The panel turns a band off at 0% only if it's the lit one, and leaves any other
      lit band on. So the class sends a level above 0 as at least 1%, which lights that
      band and turns the others off.

- **Power**: the Arduino Nano runs on USB power. Its VIN pin isn't connected, and its
  5 V pin supplies the expanders on both boards. The 9 V barrel jack (CUI PJ-002BH,
  2.5 × 5.5 mm) feeds only the LED drivers, the fan terminal and the second board's
  drivers. It goes through the power switch, a reverse-polarity diode and a 220 µF
  capacitor.

    - So the board can answer with the 9 V supply off. What was seen is under
      [Hazards](#hazards).

### How a panel shows up on the host

| | Before naming | After naming |
|---|---|---|
| USB serial number | 32 hex digits, e.g. `c6f2674f1fc0ef1181095c04cce47fdf` | e.g. `MISHA_2108d7a8` |
| USB description | `CP2102N USB to UART Bridge Controller` | the product string, e.g. `MISHA LED Panels` (**verified** on macOS; on Linux **assumed**) |
| macOS port | e.g. `/dev/cu.usbserial-110` (named by USB location) | `/dev/cu.usbserial-MISHA_2108d7a8` (named by serial) |

The macOS port names are **verified**, 2026-10-13, with the panels plugged straight
into the Mac ([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-10-13-naming-and-macos-ports.md)). On 2026-12-09 the VIS-NIR
panel, on an Acroname hub, appeared as `/dev/cu.usbserial-21310`, named by location
([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-12-09-visnir-hardware-checks.md)). It may not have been replugged after
naming; why is **unknown**.

On Linux the port is `/dev/ttyUSB<n>` (**verified** 2026-11-23,
[evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-11-23-windows-and-linux.md)). Windows gives a renamed
device a new COM port number (**assumed**, from how Windows names CP210x ports).

**Linux needs your user in the serial group.** The kernel's `cp210x` driver handles the
bridge, so you need no vendor driver. But the port belongs to `root` and the `dialout`
group (`uucp` on Arch), and opening it without that group fails with permission denied.

- Joining the group takes a reboot. Logging out may not be enough, because a running
  systemd user session, tmux server or IDE remote server keeps the old groups.
- `id` shows the groups your session has. `getent group dialout` reads the database
  instead.
- **Verified** 2026-11-23: `id` lacked `dialout` until a reboot
  ([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-11-23-windows-and-linux.md)).
- On Ubuntu, `brltty` may claim `10C4:EA60` as a braille display. The port then
  disappears right after it appears (**assumed**, from reports about CP210x devices).

Setup steps: [Fedora](../setup/fedora.md#machine-prep),
[Ubuntu](../setup/ubuntu.md#machine-prep).

**Windows needs Silicon Labs' CP210x driver.** Without it, the panel sits under Device
Manager's Other devices and gets no COM port. Simplicity Studio 5 also installs the
driver. Setup steps: [Windows](../setup/windows.md#serial).

With the driver, the port's description is the driver's name (`Silicon Labs CP210x USB
to UART Bridge (COM<n>)`), not the product string. Discovery doesn't use the
description. **Verified** 2026-11-23 ([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-11-23-windows-and-linux.md)).

## Hazards

- **The board runs on USB power.** The 9 V supply only lights the LEDs. Two panels
  behaved differently with the supply off, and why is **unknown**
  ([Unknowns](#unknowns)):

    - The VIS-NIR panel, its supply plug not fully in, answered and acknowledged
      every command but stayed dark. **Verified** 2026-12-09, macOS
      ([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-12-09-visnir-hardware-checks.md)).
    - An original panel, its supply off, didn't answer at any baud rate, and opening
      failed with "no MISHA answered". Its port still appeared, discovery listed it,
      and its bridge could be renamed. **Verified** 2026-11-23, Windows
      ([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-11-23-windows-and-linux.md)).
    - If nothing lights or nothing answers, check the supply first.

- **Opening the port resets the board.** The DTR line pulses when a port opens, which
  resets an Arduino-style board. Asking pyserial to keep DTR low doesn't reliably stop
  it on Linux or macOS.

    - A reopened MISHA panel resets and comes back dark
      ([State and recovery](#state-and-recovery)). It ignores commands for a while
      ([Timing](#timing)).
    - A tool that opens ports to see what's there can reset *other* boards, e.g. an
      X-Carve's GRBL controller, which then loses its homing.
    - So the driver never opens a port it hasn't matched from USB descriptors or been
      given explicitly.

- **UV bands.** The original set's 365, 385, and 395 nm are ultraviolet. The lab has
  no written safety rule for them.

    - `el-devices misha` and the hardware tests light them, at 25% unless told
      otherwise. Don't look straight at the panel while they're lit. Not lighting them
      by default is tracked in
      [#83](https://github.com/educelab/educelab-devices/issues/83).
    - `close()` turns everything off, but a crashed program can leave a band lit. The
      board keeps its state until it's told otherwise or reset. Running
      `el-devices misha` again ends with every band off.

- **1040 nm and white overheat at 100%.** Held on, their LED drivers switch off and
  back on by themselves, and the panel reports nothing wrong. See
  [Thermal shutdown](#thermal-shutdown) for how long they last and the limits to use.
- **1040 nm is invisible.** A VIS-NIR panel lit at 1040 nm looks dark, so you can't
  tell by looking whether it's on. `STATE` only reports what was commanded. A camera
  without an IR-cut filter shows it; a phone camera might.
- **Flashing the wrong LED set.** The firmware can't tell which LEDs are fitted.

    - VIS-NIR firmware on an original panel lights 365 and 385 nm ultraviolet for
      `1040`, and 395 nm for `WHITE`.
    - Original firmware on a VIS-NIR panel lights the 1040 nm LEDs for `365` and
      `385`, and white for `395`.
    - The driver class refuses a panel whose `ID` name doesn't match it. But if a
      panel's USB name and its firmware are both for the wrong set, nothing catches it.
    - So after flashing, light position 3 and look. VIS-NIR firmware should light white
      for `WHITE`, and original firmware violet for `395`. The other colour means the
      firmware doesn't match the LEDs.

- **Locking the bridge's configuration** in Xpress Configurator is permanent (see
  [Naming a panel](#naming-a-panel)).

## Manual check

`el-devices misha` identifies the panel, steps through every band, and turns everything
off. It checks that the panel reports each level it set, and exits 1 on a mismatch.
`--level` (0.01 to 1, default 0.25) and `--dwell` (default 1 s) set how bright and how
long. With no `--port` or `--serial-number`, it uses the one named panel attached.

- It reads back what the panel was told, not what lit, so it passes with the 9 V supply
  off. Watch the panel to see each band light. Use a camera for 1040 nm, and don't look
  straight at the UV bands ([Hazards](#hazards)).
- It takes the LED set from the serial number: one containing `VISNIR` is VIS-NIR. Add
  `--visnir` for a VIS-NIR panel opened with `--port`, or with a serial number that
  doesn't contain `VISNIR`.
- A wrong guess is refused, not retried. The error says what to do: add or leave out
  `--visnir`, open the panel by port, or reflash it.
- With several named panels attached, it lists them and stops. Run it again with
  `--serial-number`.

The hardware tests run with `pytest -m hardware tests/test_misha_hardware.py`, once per
LED set. For each set they use the attached named panel of that set, or the panel
`MISHA_SERIAL_NUMBER` names. They skip a set with no panel, and fail if it has several.
They light bands at 25%, and one test at 50%. They also check that the panel rejects
the other set's band keys, and that the other set's class refuses to open it.

## Naming a panel

Name each panel so discovery can find it without opening its port. `discover()` and
the driver classes without arguments recognize a panel only if its USB serial number
contains `MISHA`. Any other way of recognizing it means opening its port, which resets
the board ([Hazards](#hazards)).

Naming is optional. An unnamed panel still opens with
`MishaLight(serial_number="<factory serial>")` or `MishaLight("<port>")`.

Names are `MISHA_` plus 8 random hex digits, so nobody has to keep a sequence. A
VIS-NIR panel is named `MISHA_VISNIR_` plus 8 hex digits. That is how discovery tells
the LED sets apart without opening a port: a named panel whose serial number contains
`VISNIR` is VIS-NIR, and every other named panel is original.

```shell
python3 -c "import secrets; print('MISHA_' + secrets.token_hex(4))"
python3 -c "import secrets; print('MISHA_VISNIR_' + secrets.token_hex(4))"
```

**Use only letters, digits, and underscores.** On Windows, pyserial (3.5) reads the
serial number from the device instance ID. It discards the number if it has any other
character, taking it for an ID Windows made up. The port then reports an empty serial
(`hwid` shows `SER= LOCATION=…`), and discovery can't see the panel.

- **Verified** 2026-11-23: a panel named with a hyphen wasn't found on Windows. Renamed
  with an underscore, it was ([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-11-23-windows-and-linux.md)).
- The original panels are named `MISHA_e6a00ad8`, `MISHA_2108d7a8` and
  `MISHA_5d5bbef1`, and the VIS-NIR panel `MISHA_VISNIR_bc4a3981`.

To write the name (**verified** on two panels, 2026-10-13, including rewriting one's
product string after it was first programmed;
[evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-10-13-naming-and-macos-ports.md)):

1. Install **Simplicity Studio 5**. Studio 6 doesn't support CP210x devices or Xpress
   Configurator (Silicon Labs community answer, 2026-10-13).
2. Plug in the panel and open **Xpress Configurator** from Compatible Tools.
3. Set the **Serial String** to the name. Optionally set the Product String to
   `MISHA LED Panels`, or `MISHA LED Panels (VIS-NIR)` for a VIS-NIR panel.
4. Leave the VID and PID as they are. The driver and the operating systems' CP210x
   drivers rely on `10C4:EA60`.
5. **Don't lock the configuration.** The lock is permanent. Unlocked, the name can be
   rewritten (the CP2102N's configuration memory is rated for at least 20,000 writes,
   per its datasheet, Rev 1.3, §3.1.4).
6. Program the chip, unplug and replug the panel, and check that `el-devices discover`
   lists it.

The name lives in the bridge chip, so it stays with the board through power cycles and
firmware reflashes. Write the name on the panel's housing too.

## LED sets

The original and VIS-NIR LED sets use the same PCB (rev 1.1) and the same drive
components, resistors included. Only the LEDs at positions 1–3 differ (**assumed**,
from the VIS-NIR bill of materials and schematic). The lab has one VIS-NIR panel,
`MISHA_VISNIR_bc4a3981`.

| | Original | VIS-NIR |
|---|---|---|
| Driver class | `MishaLight` | `MishaVisNirLight` |
| Channels | `365nm` … `940nm` | `420nm` … `940nm`, `1040nm`, `white` (no wavelength) |
| Band keys | the wavelength, e.g. `450` | the wavelength, or `WHITE` |
| `ID` name | `MISHA LED Panels` | `MISHA LED Panels (VIS-NIR)` |
| USB serial number | `MISHA_<8 hex>` | `MISHA_VISNIR_<8 hex>` |
| USB product string | `MISHA LED Panels` | `MISHA LED Panels (VIS-NIR)` |
| `discover` backend, model | `misha`, `MISHA` | `misha-visnir`, `MISHA VIS-NIR` |
| Firmware | 2.0.0 or newer | 2.1.0 or newer, built with `MISHA_LED_SET_VISNIR` |

| Position | Original | VIS-NIR |
|---|---|---|
| 1, 2 | 365 nm, 385 nm (two bands) | 1040 nm, both lit together as one band |
| 3 | 395 nm | white |
| 4–16 | 420–940 nm | the same |

**Verified** by eye, 2026-12-09 ([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-12-09-visnir-hardware-checks.md)): each band from 420 to
940 nm lit at the same position on both boards, in order. `1040nm`, seen through a
lab camera, lit two positions per board, and `white` lit the white LED on both.

### The VIS-NIR parts

From the VIS-NIR bill of materials and the parts' datasheets, **assumed**:

- **1040 nm**: EPIGAP OSA OCI-460 ID1040-XS
  ([distributor page](https://www.endrich.com/en/product-categories/sensors/optical-sensors/biosensoren-und-multileds/oci-460-id1040-xs-swir-led-1040nm)).
  Peak 1040 nm (1020–1060 nm), 40 nm FWHM, at most 1500 mA, per the preliminary
  datasheet of 2026-02-09. One at position 1 and one at position 2 on each board.
- **White**: Luxeon Star MR-5000-503-20S, a Lumileds LUXEON Rebel PLUS LX18-P150 on a
  20 mm star. 5000 K nominal, CRI 80, unbinned, at most 1000 mA. It's a working light
  for lighting the work area, meant to stay on for long periods.

**1040 nm is much dimmer on a silicon camera than the other near-IR bands.** On 99%
Spectralon at 100%, it needed 4.9 times the exposure of 730 nm, 14.5 times 850 nm and
15 times 940 nm. **Verified** with an IDS U3-36PxXCP-M, 2026-12-10
([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-12-09-visnir-hold-tests.md#band-brightness-on-spectralon)). Scaled to the Nikon Z 7II scans of 2026-11-05 (f/11, ISO 400, an original
panel), a 1040 nm capture would need about 2–5 s (**assumed**: the Nikon's response
at 1040 nm wasn't measured, and the panels differ).

### Current and heat

Every position has its own STCS2A driver with R1 = 0.2 Ω, which sets 500 mA. Each
driver lights a string of LEDs in series on its board: one LED at positions 1–4
(365–420 nm, so also 1040 nm and white), three for 940 nm and two for every other band
(**assumed**, from the schematic and the bill of materials). Each driver burns off the
supply voltage its string doesn't use, so it dissipates about (9 V minus the string's
forward voltage) × 0.5 A:

| Band | Drivers lit (both boards) | Panel current | Each driver dissipates |
|---|---|---|---|
| VIS-NIR 1040 nm | 4 | about 2 A of the 4 A supply | about 3.7 W |
| VIS-NIR white | 2 | about 1 A | about 3.1 W |
| Any other band | 2 | about 1 A | up to about 3.1 W (850 nm, the hottest original band) |

A change to R1 or to the supply voltage changes every figure in this table.

**The drivers as built** (**verified** on the VIS-NIR panel's boards, 2026-12-14,
[evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-12-14-visnir-driver-temperature.md)):

- Each driver is an STCS2ASPR in a PowerSO-10. Its heat slug is soldered to ground
  copper, which shows as tinned pads above and below the package. That copper is the
  driver's only heatsink.
- R1 is marked `R200`: 0.2 Ω.
- The silkscreen names each driver block after the band its position drove on the
  original panels: white's driver is `U3_LEDs_395`.
- R39 (120 Ω) and D2 feed the driver's own supply pin. They carry no LED current, so a
  hot R39 is heated by the driver beside it (from the schematic).

**The supply can't go much below 9 V.** The two-LED strings need most of it. The bill
of materials measured them at 5.3–6.2 V at 173 mA (530 nm highest), and they need more
at 500 mA. The driver needs about 0.35 V on top: its 0.1 V sense voltage and its
dropout (datasheet). So 530 nm needs about 7–7.5 V.

**The board has a place for a fan, left empty.** The bill of materials lists a Delta
BFB04512HHA-DV52 blower (45 mm, 12 V) as FAN1, unpopulated, wired to the 4-way terminal
J3 (black, white, yellow, red) on the 9 V supply.

- The LEDs, drivers and fan all mount on the back of the board. The light shines
  through holes to the front.
- In the Gerbers, FAN1's footprint sits beside the grid of drivers, almost touching the
  first column. Those are the drivers for positions 1–3: 1040 nm and white on a
  VIS-NIR board.
- A blower draws air in through its face, here pointing away from the scene. It blows
  the air sideways along the board from an outlet on one edge. The silkscreen doesn't
  show which way the outlet faces; it should face the drivers.

### Thermal shutdown

**At 100%, the 1040 nm and white LED drivers overheat and switch themselves off.** In
the holds below, 1040 nm first dropped out after 33–48 s, and white after 2–5 minutes.
Neither the firmware nor the driver classes limit brightness. The limits are documented
instead, because single captures at 100% are safe and the fix belongs in the hardware
(decided 2026-12-10).

How to use the panel:

- **The working light**: hold white at 70% or less in an open room. At 70% the drivers
  stop heating within about 10 minutes, and 20 minutes brought no dropouts, so a longer
  hold shouldn't trip (**verified** 2026-12-10 and 14, the second time in a 22 °C room;
  [evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-12-14-visnir-driver-temperature.md)). The margin in degrees isn't known, so in a warm room or an
  enclosure, keep to 60%. Below 100% the light flickers at about 60 Hz, so frame and
  focus under it with exposures of 1/60 s or longer
  ([Brightness and exposure](#brightness-and-exposure)).
- **1040 nm captures**: a single exposure at 100% is safe. Even 5 s is well inside the
  33 s before the first dropout. Don't hold 1040 nm on for framing or focusing, and let
  the panel rest between repeated captures.
- **A lower supply voltage won't fix it.** The supply is shared by every band, and the
  two-LED strings need about 7–7.5 V ([Current and heat](#current-and-heat)). At 7.5 V
  a 1040 nm driver would still dissipate about 2.9 W, more than the 2.7 W that tripped
  at 75% (**assumed**, by the formula under Current and heat).
- **Fitting the fan probably would.** It sits beside the drivers that overheat
  ([Current and heat](#current-and-heat)). Untested.

Why: the STCS2A turns its output off when its junction reaches 155 °C, and back on once
it has cooled by 25 °C (datasheet). Held on, a hot LED blinks off for a moment at a time
and comes back. The firmware doesn't notice, and `STATE` still reports the set level.

**Verified** 2026-12-09 and 10. Most holds started from a
cool panel; the 33 s run started straight after a 2-minute hold at 25%
([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-12-09-visnir-hold-tests.md)):

| Band and level | Each driver dissipates | Hold | First dropout |
|---|---|---|---|
| 1040 nm at 100% | about 3.7 W | 2 min | 33–48 s |
| White at 100% | about 3.1 W | 5 min | 127 s on one board, 297 s on the other |
| 1040 nm at 75% | about 2.7 W | 5 min | 135 s |
| White at 70% | about 2.1 W | 20 min | none |
| White at 60% | about 1.8 W | 20 min | none |

- **One board always tripped first**, for both bands, so the two boards' cooling
  differs. It was probably the main board, the one with the Nano (**assumed**, recalled
  after the panel was remounted). At 70% the two boards' drivers read within about
  1.5 °C of each other ([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-12-14-visnir-driver-temperature.md)).
- **The trips fit a thermal resistance of about 50 °C/W**, from the driver's junction
  to the air (**assumed**, fitted to the trips). That is the datasheet's figure for the
  recommended footprint with no extra copper. By that figure, white's drivers reach
  about 115 °C at 60% and about 130 °C at 70% (**assumed**, not measured). The datasheet
  specifies operation up to 125 °C.
- **At 70% the top of the white driver read a steady 82–84 °C** from 10 to 20 minutes,
  on both boards, in a 22 °C room (**verified** 2026-12-14,
  [evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-12-14-visnir-driver-temperature.md)). That is a floor: the IR thermometer's spot took in some of the
  tinned pads beside the chip, which read low, and the junction is hotter than the
  package. Aimed by its laser, the thermometer read the chip at only 33–52 °C, because
  the laser and the sensor don't point at the same spot up close.

## Brightness and exposure

**Run bands at 100% and set exposure with the camera.** Below 100% the light flickers,
so dimming a band changes its brightness from frame to frame unless the exposure is long
enough. 1040 nm and white can't be held at 100% for long: see
[Thermal shutdown](#thermal-shutdown). 1040 nm needs much longer exposures than the
other near-IR bands: see [The VIS-NIR parts](#the-vis-nir-parts).

To trim exposure against a reference such as Spectralon, keep to these limits:

| Level | Exposure that stays within ~1% frame to frame |
|---|---|
| 95–100% | any tested (1/60 s to 1 s) |
| 90% | 1/15 s or longer |
| 25–80% | 1/4 s or longer |
| 10% | 1 s or longer |
| 5% | avoid: about half as bright as set |

At a looser 3%:

- 90% and up works at any tested speed except 1/40 s.
- 80% works at 1/15 s or longer.
- 50–70% works at 1/8 s or longer.

Exposures shorter than 1/60 s weren't tested. Flicker grows as exposure shortens, so
expect even 95% to vary by a few percent at 1/125 s.

**Verified** 2026-10-14 at 530 nm on one panel running firmware 1.0.0 (the PWM code is
unchanged in 2.0.0 and 2.1.0) ([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-10-14-flicker-and-exposure.md)). A Nikon Z 7II
photographed Spectralon, 10 RAW frames per level and shutter speed. The test compared the frame-to-frame spread of the mean against
the ~1% spread at 100%. With 10 frames, differences under about 1% are within noise.

- **100% is steady.** Its spread was 0.7–1.4% at every shutter speed, with no rise at
  1/40 s, where flicker shows most. Any flicker at 100% is below that.
- **Dimming uses a ~60 Hz software PWM.** The firmware drives D3 with the SoftPWM
  library: Timer 2, a period of about 16.7 ms on a 16 MHz part (`SoftPWM.cpp`).

    - Below 100% the light blinks at that rate. Exposures that aren't a whole number of
      periods then vary in brightness.
    - Flicker was worst at 1/40 s (about 1.5 periods): 18% at 50%, 2.5% at 90%.
    - The results fit ~60 Hz. The frequency wasn't measured directly.

- **No shutter speed reliably avoids it.** 1/60, 1/30, and 1/15 s are close to whole
  periods at their nominal lengths, yet flickered by up to 7% between 50% and 80%. The
  camera's actual exposure times differ from the labels (cameras commonly time 1/60 s
  as 1/64 s). Don't rely on matching the period.
- **Brightness tracks the level from 25% to 100%**, within about 3% (at 1 s: 50% gave
  51.4%, 90% gave 92.1%, 95% gave 97.8%). Below 25% it falls off: 10% gave 8.4% and 5%
  gave 2.1%.
- **The LED drivers ramp over about 1.8 ms**, which explains the fall-off.

    - Each driver's 22 nF slope capacitor sets its rise and fall time: 800 µs at 10 nF,
      linear in the capacitance (STCS2A datasheet, Rev 3).
    - So each pulse of light is a trapezoid. At low levels the pulses are shorter than
      a ramp.
    - A model of a 60 Hz PWM with 1.8 ms ramps predicted 0.47× at 5% (measured 0.42×).
      It roughly bounds the flicker above.
    - A newly lit band reaches full brightness about 2 ms after `OK` (**assumed**).

- **Faster PWM won't fix dimming on these boards.** With 1.8 ms ramps, a period below
  about 4 ms (above about 250 Hz) never lets the current settle. It climbs to full
  above 50% duty and falls to zero below it. Faster dimming would need smaller slope
  capacitors on every driver, a change to the boards.

## State and recovery

- **Power-up and reset**: every band is off (the firmware's `setup()`). Any reconnect
  that resets the board leaves it dark, and most reconnects reset it (see
  [Hazards](#hazards)). **Verified** on firmware 2.0.0, macOS, 2026-10-20: a band lit at
  25%, then the port closed without `OFF` and reopened, read back dark
  ([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-10-20-original-firmware-2-0-0.md)).
- **`STATE`** reports what the firmware last commanded, not what the LEDs are doing. A
  failed LED, a loose cable or a driver in thermal shutdown still reads as lit.
- **`open()`** reads `STATE` and changes nothing. Reconnecting to a board that didn't
  reset leaves its band on.
- **`level()`** asks the panel every time.
- **`close()`** sends `OFF`. If the panel was unplugged, it logs a warning and closes
  anyway.
- **A reply that arrives after its timeout**: the driver discards unread input before
  each command, so a late `OK` can't be taken as the next command's reply.

## Timing

| Constant | Value | Why |
|---|---|---|
| `RESET_SETTLE_S` | 2.0 s | Opening the port resets the board (DTR), and it ignores commands until its bootloader hands over. **Verified**: ready about 1.67 s after the port opens. |
| `HANDSHAKE_TIMEOUT_S` | 2.0 s | Wait for the `ID` reply after the settle. `ID` takes about 36 ms. |
| `REPLY_TIMEOUT_S` | 1.0 s | Wait for `OK`/`ERR`. `STATE` takes about 19 ms, nearly all of it the reply crossing at 9600 baud (about 1 ms per character). |

Opening a panel therefore takes about 2 seconds.

**Verified** 2026-10-14 on one panel, firmware 2.0.0, from macOS
([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-10-14-boot-time.md)). A probe that opened the port and waited in 50 ms steps
before sending `ID` first got an answer at 1.60 s, putting the board ready at about
1.665 s. Most of that is the bootloader: `setup()` itself has only about 20 ms of delays.
Opening the port took 5–115 ms more. The round trips in the table are medians of 20.
Other units may boot at a different speed.

## Transport

- USB serial at 9600 baud, 8N1 (the firmware's `Serial.begin(9600)`).
- Ports are opened exclusively. A second program, or a second device object, can't open
  a port that's in use. On Linux and macOS this is an advisory lock that only stops
  programs that also lock the port ([xlc2.md](xlc2.md#finding-boards)).
- The transport never changes an open port's timeout. On Windows, doing so while a reply
  was arriving cut an XLC2 off ([xlc2.md](xlc2.md#transport)). Untested on a panel.
- Commands are ASCII lines ending in `\n`. The firmware trims surrounding whitespace, so
  `\r\n` also works.
- A command without a newline is still processed after about 1 second, when the
  firmware's `readStringUntil` times out (**assumed**, from Arduino's default stream
  timeout).

## Protocol

Firmware 2.0.0 and 2.1.0 follow [ADR 0004](../adr/0004-lab-firmware-acknowledges-every-command.md).
Every command gets exactly one reply line, and a rejected command changes nothing.

**Verified** on firmware 2.0.0, 2026-10-20, by the hardware tests
([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-10-20-original-firmware-2-0-0.md)). Each of these did what the table
below says, and each `ERR` left the lit band as it was:

- `ID`, `STATE`, lighting each band, switching bands, and changing the lit band's level
- `<nm>,0` on lit and unlit bands, and `OFF`
- all three `ERR` replies

The same tests passed on 2.1.0 for both LED sets: VIS-NIR on 2026-12-09
([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-12-09-visnir-hardware-checks.md)) and original on 2026-12-10
([evidence](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-12-10-original-firmware-2-1-0.md)). Not exercised on hardware: `?`, `0,<percent>`, and
blank lines.

| Command | Effect | Reply |
|---|---|---|
| `ID` or `?` | Identifies the board. | `<name>,<hardware>,<firmware>`, e.g. `MISHA LED Panels,1.1,2.0.0` |
| `STATE` | Reports the lit band's key and its intensity. | `OK <key>,<percent>`, e.g. `OK 450,50` or `OK WHITE,40`, or `OK 0,0` if all are off |
| `<key>,<percent>` | Lights band `<key>` at `<percent>` (0–100) and turns off the others. If it's already lit, only its intensity changes. | `OK` |
| `<key>,0` | Turns off band `<key>` if it's lit; a different lit band stays on. | `OK` |
| `OFF`, or `0,<percent>` | Turns everything off. `0,0` is how 1.0.0 hosts do it. | `OK` |

Errors:

- `ERR unknown wavelength` (a number that isn't one of the LED set's bands)
- `ERR intensity out of range` (above 100)
- `ERR invalid command` (anything else, including trailing characters such as `365,50x`,
  and a word the LED set doesn't have)

Blank lines are ignored and get no reply.

A band key is its wavelength in nm or, for a band without one, a word (matched ignoring
case):

- **Original**: 365, 385, 395, 420, 450, 470, 500, 530, 560, 590, 615, 630, 660, 730,
  850, 940. `1040` is an unknown wavelength and `WHITE` an invalid command, exactly as
  in 2.0.0.
- **VIS-NIR**: 420 to 940 as above, 1040, and `WHITE`. `365`, `385` and `395` are
  unknown wavelengths. `STATE` reports white as `WHITE`.

The driver's channel IDs are the wavelengths with `nm` appended, e.g. `"450nm"`, and
`"white"`.

Firmware 1.0.0 replied only to `ID` and to malformed commands (`Invalid command`). An
unknown wavelength silently turned everything off. The driver refuses it.

## Unknowns

- **How much margin 70% white leaves, in degrees.** The top of the driver read a steady
  83 °C, but that is a floor ([Thermal shutdown](#thermal-shutdown)), so the 70% limit
  holds only for an open room. A thermocouple on the tinned pad beside the white
  driver, which is joined to its heat slug, would give the junction to within a few
  degrees. So would Kapton tape over the pad, read with the IR thermometer lined up by
  its body.
- **Whether a fan stops the dropouts.** A blower beside the first column of drivers,
  blowing across them, then the 100% holds of 1040 nm and white repeated with a camera,
  would settle it ([#82](https://github.com/educelab/educelab-devices/issues/82)).
- **The 1040 nm exposure on the Nikon Z 7II.** The 2–5 s under
  [The VIS-NIR parts](#the-vis-nir-parts) is scaled from another camera. One test shot
  would settle it.
- **Why `MISHA_5d5bbef1` didn't answer with its supply off**, when
  `MISHA_VISNIR_bc4a3981` did ([Hazards](#hazards)). The two tests used different
  machines (Windows and macOS), so the USB port may matter. Repeating both on one
  machine would narrow it down.
- **Why `MISHA_VISNIR_bc4a3981` got a location-named port on macOS**
  ([How a panel shows up](#how-a-panel-shows-up-on-the-host)). Replugging it after
  naming, then plugging it straight into the Mac, would settle it.
- **The 1040 nm LED's spectral width.** The preliminary datasheet gives 40 nm FWHM, but
  a distributor lists 80 nm for the `-XS-T` part. A spectrometer would settle it.
- **Whether units beyond the three checked use the CP2102N**, and what else they might
  use. Check each new unit's USB IDs.
- **Boot time on units other than `MISHA_e6a00ad8`.** `MISHA_2108d7a8` opened every time
  with the 2 s settle (2026-10-20) but wasn't timed. The probe described under
  [Timing](#timing) would settle it.
- **The exact PWM frequency and current ramp time.** An oscilloscope on D3 and on one
  band's LED current would settle both.
- **Whether other bands, panels, and cameras flicker the same way.** Only 530 nm on one
  panel with one camera was measured. Repeating the exposure test would settle it.
- **Where the ~1% frame-to-frame spread at 100% comes from** (camera shutter or
  light).
  Repeating it with a steady DC light source would separate the two.

## Hardware runs

Each run is in its own file in
[`docs/evidence/misha/`](https://github.com/educelab/educelab-devices/tree/main/docs/evidence/misha),
in date order:

- [2026-10-13: naming two panels, and their macOS ports](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-10-13-naming-and-macos-ports.md).
- [2026-10-14: boot time after the port opens](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-10-14-boot-time.md).
- [2026-10-14: flicker and brightness against level and exposure](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-10-14-flicker-and-exposure.md),
  at 530 nm with a Nikon Z 7II.
- [2026-10-20: original panels on firmware 2.0.0](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-10-20-original-firmware-2-0-0.md)
  on `MISHA_2108d7a8` and `MISHA_e6a00ad8`.
- [2026-11-23: panels on Windows and Linux](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-11-23-windows-and-linux.md).
- [2026-12-09: VIS-NIR hardware checks](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-12-09-visnir-hardware-checks.md)
  on `MISHA_VISNIR_bc4a3981`, firmware 2.1.0.
- [2026-12-09 and 10: VIS-NIR hold tests](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-12-09-visnir-hold-tests.md):
  thermal shutdown and band brightness.
- [2026-12-10: original set on firmware 2.1.0](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-12-10-original-firmware-2-1-0.md)
  on `MISHA_5d5bbef1`.
- [2026-12-14: VIS-NIR white driver temperature](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/misha/2026-12-14-visnir-driver-temperature.md)
  at 70%, with an IR thermometer, and the drivers as built.
