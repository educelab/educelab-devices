# MISHA LED panels

Sixteen-band LED panels used for spectral imaging, controlled over USB serial.
Driver: `educelab.devices.lights.misha.MishaLight`. Manual check: `el-devices misha`.

The board design (Carlos Barrios, RIT, schematic rev 1.1, 2021) and the original firmware
(Reed Terdal, 2021) come from outside the lab. The lab owns its units and maintains
the firmware in [`firmware/misha/`](https://github.com/educelab/educelab-devices/blob/main/firmware/misha/README.md). The design is external, so
units may differ in parts such as the USB-serial bridge. Record what each unit has.

Unless marked **verified** or **measured**, board facts on this page come from the
schematic and bill of materials in the lab's OneDrive
(EduceLab - General › FLEX › Photo Lab Outfitting › MISHA Spectral System), not from
inspecting a board. The marked ones come from at most three units.

## Start here

- **Switch on the panel's 9 V supply first.** A panel with its supply off still shows
  up but never answers ([Hazards](#hazards)).
- **Check the firmware version.** The driver needs a recent release
  ([Identity](#identity)).
- **Set up the machine.** Linux needs your user in the serial group, and Windows needs
  Silicon Labs' CP210x driver
  ([How a panel shows up](#how-a-panel-shows-up-on-the-host)).
- **Name each panel.** Named panels are found by `el-devices discover` and
  `MishaLight()`; unnamed ones need a serial number or port
  ([Naming a panel](#naming-a-panel)).
- **Run bands at 100% and set exposure with the camera.** Dimming makes the light
  flicker ([Brightness and exposure](#brightness-and-exposure)). Opening a panel takes
  a moment and leaves every band off ([Timing](#timing)), and the shortest bands are
  ultraviolet ([Hazards](#hazards)).

## Identity

- **Name**: the first field of the `ID` reply is `MISHA LED Panels`.
- **Hardware revision**: `1.1`, as the `ID` reply reports it. The firmware has this as a
  compiled-in `HW_VERSION` define, and nothing reads it from the board. It's only as
  accurate as whoever last edited the firmware.
- **Firmware versions**: `1.0.0` (from `usb-dslr-capture-demo`) and `2.0.0` (this
  repository). The driver needs 2.0.0 or newer. See the
  [version history](https://github.com/educelab/educelab-devices/blob/main/firmware/misha/README.md#version-history).
  **Verified**: `MISHA_2108d7a8` and `MISHA_e6a00ad8` both report firmware 2.0.0,
  hardware 1.1 (2026-10-20). So does `MISHA_5d5bbef1` (2026-11-23).
- **USB-serial bridge**: Silicon Labs CP2102N, VID:PID `10C4:EA60`, with a factory
  unique 128-bit serial number. **Verified** on three units:

    - `MISHA_e6a00ad8` and `MISHA_2108d7a8`, 2026-10-13. One had factory serial
      `c6f2674f…`.
    - `MISHA_5d5bbef1`, 2026-11-23, factory serial `d840451d…`.

  Units come from an external design, so check each new one.

### What the firmware drives

This section is from the schematic; units may differ.

- **Two boards per panel**: the main board carries an Arduino Nano module (ATmega328P,
  16 MHz). The second board is the same PCB without the Nano. A cable joins them and
  carries I²C and the brightness line.
- **Band enables**: each board has one MCP23017 I/O expander. Each expander output
  enables one band, and the firmware maps wavelengths to pins.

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
  about 1 A from the panel's 9 V, 4 A supply.

    - `MishaLight` declares this as `concurrency = ChannelConcurrency.EXCLUSIVE`.
    - It is expected to stay true for the planned IR1050 variant, which drives several
      LED groups from one channel. That variant isn't built or checked yet.
    - Setting a band to 0% doesn't turn off the lit one. So the driver sends any level
      above 0 as at least 1%.

### How a panel shows up on the host

| | Before naming | After naming |
|---|---|---|
| USB serial number | 32 hex digits, e.g. `c6f2674f1fc0ef1181095c04cce47fdf` | e.g. `MISHA_2108d7a8` |
| USB description | `CP2102N USB to UART Bridge Controller` | the product string, e.g. `MISHA LED Panels` (**verified** on macOS; on Linux **assumed**) |
| macOS port | e.g. `/dev/cu.usbserial-110` (named by USB location) | `/dev/cu.usbserial-MISHA_2108d7a8` (named by serial) |

The macOS port names are **verified**, 2026-10-13. On Linux the port is
`/dev/ttyUSB<n>` (**verified** 2026-11-23). Windows gives a renamed device a new COM
port number (**assumed**, from how Windows names CP210x ports).

**Linux needs your user in the serial group.** The kernel's `cp210x` driver handles the
bridge, so you need no vendor driver. But the port belongs to `root` and the `dialout`
group (`uucp` on Arch), and opening it without that group fails with permission denied.

- Joining the group takes a reboot. Logging out may not be enough, because a running
  systemd user session, tmux server or IDE remote server keeps the old groups.
- `id` shows the groups your session has. `getent group dialout` reads the database
  instead.
- **Verified** 2026-11-23: `id` lacked `dialout` until a reboot.
- On Ubuntu, `brltty` may claim `10C4:EA60` as a braille display. The port then
  disappears right after it appears (**assumed**, from reports about CP210x devices).

Setup steps: [Fedora](../setup/fedora.md#machine-prep),
[Ubuntu](../setup/ubuntu.md#machine-prep).

**Windows needs Silicon Labs' CP210x driver.** Without it, the panel sits under Device
Manager's Other devices and gets no COM port. Simplicity Studio 5 also installs the
driver. Setup steps: [Windows](../setup/windows.md#serial).

With the driver, the port's description is the driver's name (`Silicon Labs CP210x USB
to UART Bridge (COM<n>)`), not the product string. Discovery doesn't use the
description. **Verified** 2026-11-23.

## Hazards

- **The bridge runs on USB power.** With the panel's 9 V supply off, the port still
  appears and discovery still lists the panel. But nothing answers at any baud rate, and
  opening fails with "no MISHA answered". Check the supply first. **Verified** on
  `MISHA_5d5bbef1`, 2026-11-23.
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
- **UV bands.** 365, 385, and 395 nm are ultraviolet. `close()` turns everything off,
  but a crashed program can leave a band lit. The board keeps its state until it's told
  otherwise or reset.
- **Locking the bridge's configuration** in Xpress Configurator is permanent (see
  [Naming a panel](#naming-a-panel)).

## Manual check

`el-devices misha` identifies the panel, steps through every band, and turns everything
off. It checks that the panel reports each level it set, and exits 1 on a mismatch.
`--level` (default 0.25) and `--dwell` (default 1 s) set how bright and how long. With no
`--port` or `--serial-number`, it uses the one named panel attached.

The hardware tests run with `pytest -m hardware tests/test_misha_hardware.py`. They use
the one attached panel, or the one named in `MISHA_SERIAL_NUMBER`, and light bands at
25%.

Dated runs are in [Hardware runs](#hardware-runs).

## Naming a panel

`MishaLight.discover()` and `MishaLight()` without arguments recognize a panel only if
its USB serial number contains `MISHA`. Any other way of recognizing it means opening
its port (see [Hazards](#hazards)).

Naming is optional. An unnamed panel still opens with
`MishaLight(serial_number="<factory serial>")` or `MishaLight("<port>")`.

Names are `MISHA_` plus 8 random hex digits, so nobody has to keep a sequence:

```shell
python3 -c "import secrets; print('MISHA_' + secrets.token_hex(4))"
```

**Use only letters, digits, and underscores.** On Windows, pyserial (3.5) reads the
serial number from the device instance ID. It discards the number if it has any other
character, taking it for an ID Windows made up. The port then reports an empty serial
(`hwid` shows `SER= LOCATION=…`), and discovery can't see the panel.

- **Verified** 2026-11-23: a panel named with a hyphen wasn't found on Windows. Renamed
  with an underscore, it was.
- The first two panels are named `MISHA_e6a00ad8` and `MISHA_2108d7a8`.

To write the name (**verified** on `MISHA_e6a00ad8` and `MISHA_2108d7a8`, 2026-10-13,
including rewriting `MISHA_2108d7a8`'s product string after it was first programmed):

1. Install **Simplicity Studio 5**. Studio 6 doesn't support CP210x devices or Xpress
   Configurator (Silicon Labs community answer, 2026-10-13).
2. Plug in the panel and open **Xpress Configurator** from Compatible Tools.
3. Set the **Serial String** to the name. Optionally set the Product String to
   `MISHA LED Panels`.
4. Leave the VID and PID as they are. The driver and the operating systems' CP210x
   drivers rely on `10C4:EA60`.
5. **Don't lock the configuration.** The lock is permanent. Unlocked, the name can be
   rewritten (the CP2102N's configuration memory is rated for at least 20,000 writes,
   per its datasheet, Rev 1.3, §3.1.4).
6. Program the chip, unplug and replug the panel, and check that `el-devices discover`
   lists it.

The name lives in the bridge chip, so it stays with the board through power cycles and
firmware reflashes. Write the name on the panel's housing too.

## Brightness and exposure

**Run bands at 100% and set exposure with the camera.** Below 100% the light flickers.
Dimming a band then changes brightness from frame to frame, unless the exposure is long
enough. To trim exposure against a reference such as Spectralon, keep to these limits:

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

**Measured** 2026-10-14 at 530 nm on one panel running firmware 1.0.0 (the PWM code is
unchanged in 2.0.0). A Nikon Z 7II photographed Spectralon, 10 RAW frames per level and
shutter speed. The test compared the frame-to-frame spread of the mean against the ~1%
spread at 100%. With 10 frames, differences under about 1% are within noise.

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
  [Hazards](#hazards)). **Verified** on both panels, firmware 2.0.0, macOS, 2026-10-20:
  a band lit at 25%, then the port closed without `OFF` and reopened, read back dark.
- **`STATE`** reports what the firmware last commanded, not what the LEDs are doing. A
  failed LED or a loose cable still reads as lit.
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

**Measured** 2026-10-14 on `MISHA_e6a00ad8`, firmware 2.0.0, from macOS. A probe opened
the port, waited a set delay, and sent `ID` once. It did this three times for each delay,
in 50 ms steps.

- Nothing answered at 1.55 s or less. Everything answered from 1.60 s.
- The slower replies at 1.60 s and 1.65 s put the board ready at about 1.665 s.
- Most of that is the bootloader. `setup()` itself has only about 20 ms of delays.
- Opening the port took 5–115 ms more.
- Round trips over 20 tries: `ID` 36 ms median (max 37 ms), `STATE` 19 ms (max 21 ms).
- Other units may boot at a different speed.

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

Firmware 2.0.0 follows [ADR 0004](../adr/0004-lab-firmware-acknowledges-every-command.md).
Every command gets exactly one reply line, and a rejected command changes nothing.

**Verified** on `MISHA_2108d7a8` and `MISHA_e6a00ad8`, firmware 2.0.0, 2026-10-20, by
the hardware tests (see [Last run](#last-run)). Each of these left the lit band as it
was:

- `ID`, `STATE`, lighting each band, switching bands, and changing the lit band's level
- `<nm>,0` on lit and unlit bands, and `OFF`
- all three `ERR` replies

Not exercised on hardware: `?`, `0,<percent>`, and blank lines.

| Command | Effect | Reply |
|---|---|---|
| `ID` or `?` | Identifies the board. | `<name>,<hardware>,<firmware>`, e.g. `MISHA LED Panels,1.1,2.0.0` |
| `STATE` | Reports the lit wavelength and its intensity. | `OK <nm>,<percent>`, or `OK 0,0` if all are off |
| `<nm>,<percent>` | Lights `<nm>` at `<percent>` (0–100) and turns off the others. If `<nm>` is already lit, only its intensity changes. | `OK` |
| `<nm>,0` | Turns off `<nm>` if it's lit; a different lit band stays on. | `OK` |
| `OFF`, or `0,<percent>` | Turns everything off. `0,0` is how 1.0.0 hosts do it. | `OK` |

Errors:

- `ERR unknown wavelength`
- `ERR intensity out of range` (above 100)
- `ERR invalid command` (anything else, including trailing characters such as `365,50x`)

Blank lines are ignored and get no reply.

Wavelengths (nm): 365, 385, 395, 420, 450, 470, 500, 530, 560, 590, 615, 630, 660, 730,
850, 940. The driver's channel IDs are these with `nm` appended, e.g. `"450nm"`.

Firmware 1.0.0 replied only to `ID` and to malformed commands (`Invalid command`). An
unknown wavelength silently turned everything off. The driver refuses it.

## Unknowns

- Whether units beyond the three checked use the CP2102N, and what else they might use.
  Check each new unit's USB IDs.
- Boot time on units other than `MISHA_e6a00ad8`. `MISHA_2108d7a8` opened every time
  with the 2 s settle (2026-10-20) but wasn't timed. The probe described under
  [Timing](#timing) would settle it.
- The exact PWM frequency and current ramp time. An oscilloscope on D3 and on one
  band's LED current would settle both.
- Whether other bands, panels, and cameras flicker the same way. Only 530 nm on one
  panel with one camera was measured. Repeating the exposure test would settle it.
- Where the ~1% frame-to-frame spread at 100% comes from (camera shutter or light).
  Repeating it with a steady DC light source would separate the two.

## Hardware runs

### Last run

**2026-10-20**, macOS (Apple Silicon), Python 3.14. Two panels, both firmware 2.0.0,
hardware 1.1: `MISHA_2108d7a8` and `MISHA_e6a00ad8`. Raw logs: `misha-1-check.log`,
`misha-2-tests*.log`.

- `el-devices misha` on `MISHA_2108d7a8` (`/dev/cu.usbserial-MISHA_2108d7a8`): nothing
  lit when opened, every band from 365 to 940 nm acknowledged at 25%, nothing lit after
  all off.
- Hardware tests: 25 of 25 passed on each panel, about 23 s per run. They cover:

    - identification on current firmware
    - every band lit alone and turned off
    - lighting a band turning off the lit one
    - changing the lit band's level
    - zeroing an unlit band
    - all off
    - `ERR` for an unknown wavelength, an intensity over 100 and a malformed command,
      each changing nothing
    - a reopened panel resetting dark
