# X-Carve gantry (GRBL)

The Inventables X-Carve gantry on the `pgs-scan` rigs. Its X-Controller runs GRBL 1.1
behind an FTDI USB-serial bridge. It has three linear axes, `x`, `y` and `z`, which home
against limit switches.

Driver: `educelab.devices.stages.xcarve.XCarve`. Manual check: `el-devices xcarve`
([Manual check](#manual-check)). To use it from Python, see [Stages](../stages.md).

Unless marked otherwise, facts below are **assumed**. They come from `pgs-scan`'s
`XController` (`pgs_scan/components/motion_stages.py`, `dev`) and from GRBL 1.1's
interface docs (`doc/markdown/interface.md`, `jogging.md` in `gnea/grbl`), not from
observing the machine.

## Start here

What to expect:

- **Call `home()` first.** Every connection starts locked in `Alarm` until you home; the
    driver never homes on its own ([State and recovery](#state-and-recovery)).
- **Homing takes time.** Allow for it when you script a start-up ([Timing](#timing)).
- **Z is slower than X and Y.** See [Hazards](#hazards).
- **Moves outside the limits are refused** before anything is sent
    ([Coordinates and limits](#coordinates-and-limits)).

First steps:

1. Connect the X-Controller by USB. On Linux, check that your user is in the serial group
    ([Identity](#identity)).
2. Run `el-devices xcarve status` to read the banner, settings and position. Nothing moves.
3. Run `el-devices xcarve home`, then `el-devices xcarve check` for six short moves.
4. Keep a second program off the port while the first uses it, and never home with a limit
    switch unplugged ([Hazards](#hazards)).

## Identity

### How the X-Controller shows up on the host

**Verified** on one X-Controller on macOS, 2026-10-29, with `pyserial-ports -v`:

| | |
|---|---|
| Port | `/dev/cu.usbserial-21320` |
| USB VID:PID | `0403:6001` (FTDI FT232R) |
| USB serial number | `XCONTROLLER3HPX2Z` |
| USB description | `X-Controller` |

The FTDI chip's memory holds that serial number and description, so the host can
recognize the controller without opening its port. `XCarve.discover()` matches VID `0403`,
PID `6001` and a serial number containing `XCONTROLLER` anywhere, ignoring case, as
`pgs-scan` does. That every X-Controller's serial number contains it is **assumed** from
`pgs-scan`. Check each new unit.

- **Firmware**: `Grbl 1.1g`, from the banner (verified on one unit, 2026-10-29; `pgs-scan` expects the same). The driver reports the
    version the banner gives.

**On Linux, add your user to the serial group.** The kernel's `ftdi_sio` driver handles
the FT232R. The port (`/dev/ttyUSB<n>`) belongs to `root` and the `dialout` group
(`uucp` on Arch). Joining the group takes a reboot; logging out may not be enough.

On Ubuntu, `brltty` may claim `0403:6001` as a braille display. The port then disappears
right after it appears.

The `ftdi_sio` group setup and the `brltty` problem are **assumed** for the
X-Controller. The same group setup is **verified** for the MISHA panels
([MISHA](misha.md#how-a-panel-shows-up-on-the-host)), 2026-11-23. Setup steps: [Fedora](../setup/fedora.md#machine-prep),
[Ubuntu](../setup/ubuntu.md#machine-prep).

## Hazards

- **Opening the port resets the controller** and loses homing. Don't open it to probe
    while another program is using it.
- **`stop()` during homing soft-resets the controller**, because homing ignores
    jog-cancel. The machine stops at once, without decelerating.
- **`jog()` runs to the axis limit you gave** unless stopped.
- **Soft limits (`$20=1`) are a second guard.** GRBL rejects a jog past its travel with
    `error:15`, behind the driver's limits.
- **With soft limits off**, driver limits wider than the travel run the gantry into a
    hard limit switch, which alarms.
- **Z is slow**: 750 mm/min, against 10000 for X and Y. A combined move takes as long
    as its Z part needs.
- **Listeners run on the driver's reader thread.** While one runs, the driver reads no
    replies or status reports, so keep listeners short. Closing the stage from one is safe.
- **Never home with a limit switch unplugged.** Homing seeks each axis until its switch
    triggers. An axis without a switch drives into its end stop before GRBL gives up with
    `ALARM:9`. Z homes first, upward.

## Manual check

Run `el-devices xcarve ACTION`, where `ACTION` is one of:

- `status`: prints the firmware version, the speed (`speed X mm/s, at most Y mm/s`) and
    the position. Nothing moves.
- `home`: homes every axis.
- `move --x MM --y MM --z MM`: homes, then moves to a machine position. Axes you leave
    out stay where homing left them.
- `check`: homes, then moves each axis 10 mm toward the middle of its range and back.

Opening the port resets the controller, so every action that moves homes first. Press
Ctrl-C to stop the machine.

Use `--port` or `--serial-number` to pick a controller; with neither, the tool uses the
one attached. `--speed` sets the move speed in mm/s (default 10), and `--x-limits`,
`--y-limits` and `--z-limits` override the limits. These options go before the action.
`--distance` sets the `check` distance in mm and goes after `check`. For example:

```shell
el-devices xcarve --port /dev/cu.usbserial-21320 check --distance 5
```

To read `check`, look at the line printed for each move, such as `x to -689: ok`. Each
move should say `ok`, meaning the axis arrived within 0.05 mm of its target.
A line that says `reached N` gives the position the axis stopped at instead, and the command exits with status 1.

Dated runs are in [Hardware runs](#hardware-runs).

## Coordinates and limits

Positions are GRBL machine coordinates in mm. `pgs-scan` bounds them to X −699 to 0,
Y −699 to 0 and Z −45 to −1.

GRBL 1.1 (`limits.c`, without `HOMING_FORCE_SET_ORIGIN`) sets an axis that homes toward
positive to minus the pull-off. It sets an axis that homes toward negative to minus its
travel plus the pull-off.

With `$23=3`, `$27=1` and `$130`–`$132` as in [Settings](#settings), homing should leave
the gantry at X −699, Y −699, Z −1, the corner of `pgs-scan`'s bounds. **Verified**:
homing left it there, 2026-10-29. So home is the minimum of X and Y and the top of Z, and
every reachable X and Y position is above home.

The driver takes its limits from the consumer. For any target outside them, it raises
`PositionError` before sending anything. (`pgs-scan` #71 clamped instead, then waited
forever for the stage to reach the unclamped target.)

## State and recovery

- **Homing** is lost on every reset: opening the port, a soft reset or a power cycle.
    The driver requires `home()` on every connection and never homes on its own.
- **Alarms** stop the machine and lock it. Examples are `ALARM:1` (hard limit) and
    `ALARM:9` (homing couldn't find a switch). The driver loses homing and tells listeners
    with a `GrblAlarm`. It also raises in any move in progress. `home()` recovers.
- **A lost connection** reaches listeners as `Disconnected`. Later calls raise
    `NotConnected` until you close and reopen the stage.
- **`$H` is answered `ok` even when homing ends in an alarm** (**verified**: after
    `ALARM:8`, 2026-10-29). The driver treats an alarm during a line as that line
    failing, whatever the reply.
- **Replies are matched by counting.** GRBL answers each line once, in order.

    - When the driver gives up waiting for a line (a timeout, an alarm or `stop()`), it
        drops that line's reply when it comes. The reply isn't taken for the next line's.
        Otherwise the late `ok` to a failed `$H` would make the next `home()` return at
        once, as if homed.
    - A reset cancels replies still owed, and so does reopening.
- **Jog-cancel only cancels a jog GRBL has already read.** GRBL acts on real-time bytes
    as they arrive but reads lines later. A cancel right behind a `$J=` line can arrive
    first and do nothing.

    - The driver doesn't send a motion line once `stop()` has been called. If `stop()`
        came while the driver waited for a jog's `ok`, it repeats the cancel after that
        `ok`.
    - A soft reset has no such gap: GRBL discards unread lines when it resets.
- **A cancelled jog decelerates, and GRBL drops jogs sent meanwhile.** It answers them
    `ok`, then flushes its planner when the cancel completes.

    - Before a move, jog or homing, the driver waits for the state to leave `Jog`. During
        a `jog()` it raises `DeviceBusy` instead, until `stop()`.
    - **Verified** that the state stays `Jog` after a cancel (2026-10-29). The dropped
        jog itself comes from GRBL's jogging docs and planner code.

A stuck switch shows as its letter in the status report's `Pn:` field while nothing is
moving (for example `Pn:Z`). With hard limits on, every jog then raises `ALARM:1` as soon
as it starts, and homing fails with `ALARM:8`.

To move the axis off the switch without changing settings:

1. Unplug the switch. Ours are wired normally open, so the pin reads clear unplugged.
2. Reset the controller.
3. Unlock with `$X`.
4. Jog the axis.

## Timing

- **Status polling**: every 0.2 s during a move, GRBL's recommended maximum of 5 Hz.
- **Arrival**: a move is done when the state is `Idle` within 0.05 mm of the target on
    every axis. Steps are coarser than GRBL's 0.001 mm reports: 0.025 mm on X and Y
    (`$100`, `$101`) and about 0.005 mm on Z.
- **Move timeout**: twice the predicted time, plus 5 s, unless `move_timeout` is set. The
    prediction uses the stage's speed, holds each axis to its own maximum rate and ignores
    acceleration.
- **Early end**: on a timeout, or anything else that ends the wait early, the driver sends
    jog-cancel. (`pgs-scan` #67 had no timeout.)
- **Speed**: at least 0.1 mm/s. GRBL takes feeds in whole mm/min and rejects `F0`.
- **Homing timeout**: 120 s by default. Homing seeks at `$25` (750 mm/min), so crossing
    the full 700 mm of X or Y takes about 56 s. A slower `$25` needs a longer timeout.

## Transport

- 115200 baud, 8N1.
- Ports open exclusively, so a second program or a second device object can't open a port
    that's in use. On Linux and macOS this is an advisory lock that only stops programs
    that also lock the port ([xlc2.md](xlc2.md#finding-boards)).
- The transport never changes an open port's timeout. On Windows, doing so while a reply
    was arriving cut an XLC2 off ([xlc2.md](xlc2.md#transport)). Library 0.3.0 changed it
    once, when the reader thread started. Whether that disturbed GRBL on Windows is unknown.
- Opening the port resets the controller (DTR). Once booted, it sends its banner:
    `Grbl 1.1g ['$' for help]`, then `[MSG:'$H'|'$X' to unlock]`. Until homed it is in
    `Alarm` at machine position 0, 0, 0 and refuses motion. **Verified** on macOS,
    2026-10-29.
- The driver waits up to 5 s for the banner. If none comes, it sends a soft reset (`0x18`)
    and waits again.

## Protocol

The driver uses these parts of GRBL 1.1's own protocol:

| Sent | Effect | Reply |
|---|---|---|
| `$$` | Lists the `$`-settings, one `$n=value` line each | `ok` |
| `$H` | Homes every axis | `ok` once homing has finished |
| `$J=G53 G21 X… Y… Z… F…` | Jogs to a machine position, in mm, at feed `F` mm/min | `ok` once queued; motion follows |
| `?` (real-time) | Asks for a status report | `<State\|MPos:x,y,z\|…>` |
| `0x85` (real-time) | Cancels jogs: decelerates and drops queued ones | none |
| `0x18` (real-time) | Soft reset: stops at once, loses homing, sends the banner | banner |

GRBL answers line commands `ok` or `error:N`. Real-time commands are single bytes with no
line ending. GRBL acts on them as soon as they arrive, even mid-move. `ALARM:N` lines
arrive unprompted, and the driver translates the codes using GRBL's docs.

Every move is a jog (`$J=`), as in `pgs-scan`. Jog-cancel stops a jog cleanly, without the
feed-hold and reset that a `G1` move would need. GRBL caps each axis at its own maximum
rate (`$110`–`$112`) and slows the whole move to match.

### Settings

The driver reads `$$` on every open and never writes settings. These values are
**verified** on the `XCONTROLLER3HPX2Z` unit, 2026-10-29:

| Setting | Meaning | Value |
|---|---|---|
| `$10` | Status report mask | 115: includes `MPos`, which the driver needs |
| `$20`, `$21` | Soft limits, hard limits | both on |
| `$22` | Homing | on |
| `$23` | Homing direction invert mask | 3: X and Y home toward negative |
| `$24`, `$25` | Homing feed, seek rate, mm/min | 25, 750 |
| `$27` | Homing pull-off, mm | 1 |
| `$100`, `$101`, `$102` | Steps/mm, X, Y, Z | 40, 40, 188.947 |
| `$110`, `$111`, `$112` | Maximum rate, mm/min | 10000, 10000, 750 |
| `$120`, `$121`, `$122` | Acceleration, mm/s² | 500, 500, 50 |
| `$130`, `$131`, `$132` | Maximum travel, mm | 700, 700, 70 |

The driver uses `$110`–`$112`. Its speed is limited to the fastest axis's rate, 166.7 mm/s
on these values. `XCarve.max_rates()` reports all three in mm/s for consumers that record
them (`pgs-scan` writes them into each scan's metadata).

Status reports must include `MPos` (bit 0 of `$10`). The driver doesn't convert `WPos`, so
a controller set to report it would make every move time out. The reports also carry `Bf`,
`WCO` and `Ov` fields, which the driver ignores.

## Unknowns

- Whether opening the port resets the controller on Linux and Windows too.
- Whether other X-Controllers have the same settings.

## Hardware runs

### Last run

2026-10-29, macOS, X-Controller `XCONTROLLER3HPX2Z`, GRBL 1.1g.

- `el-devices xcarve status`: banner and alarm lock on open, settings as in [Settings](#settings), position
    0, 0, 0 in `Alarm`. No motion.
- `el-devices xcarve home`: homed Z, then X and Y, ending at X −699, Y −699, Z −1, as
    predicted. No alarms.
- `el-devices xcarve check`: all six 10 mm moves at 10 mm/s arrived within 0.05 mm.
- `pytest -m hardware` with motion allowed: the first `$H` ended in `ALARM:8` (pull-off
    failed to clear the limit switch).

    - The **Z limit switch had broken** and read as triggered (`Pn:Z`) from then on.
    - The test fixture homed again for each test, and the driver took the late `ok` to the
        failed `$H` as the next one's reply. The driver now drops that late reply.
    - The other motion tests failed with `error:8` (not idle) and moved nothing.
- Recovery: with hard limits on, an unlocked jog alarmed at once (`ALARM:1`).

    - With the switch unplugged, `Pn:Z` cleared. Z was unlocked with `$X` and jogged down
        10 mm, to −9.998.
    - The maintainer then reported the switch fixed.
- Repaired switch: with nothing moving, the Z pin read clear. It showed `Pn:Z` each time
    the switch was pressed by hand. `el-devices xcarve home` then homed to X −699,
    Y −699, Z −1.
- `pytest -m hardware` with motion allowed, after the repair: 11 passed.

    - Homing from near home: 6.6 s.
    - 10 mm at 10 mm/s: X 1.16 s, Y 1.15 s, Z 1.37 s; the extra over 1 s is
        acceleration, slower on Z (`$122` 50 mm/s² against 500).
    - `stop()` 1 s into a 40 mm X move: stopped 10.3 mm in, at −688.725.
    - A 0.5 s Y jog then `stop()`: moved 5.48 mm, deceleration included.
    - A 40 mm X move with a 1 s timeout: cancelled 11.8 mm in, at −687.225.
    - A target past the limit (X +1): refused, nothing moved.
- After the PR #21 review fixes, the same day:

    - `pytest -m hardware` with motion allowed: 11 passed in 22 s.
    - A 0.5 s X jog at 10 mm/s, then `stop()`: stopped 5.0 mm in. The state right after was
        still `Jog`.
    - A move to home + 20 mm sent at once waited for the cancel, then arrived at −679 in
        1.7 s.
    - A move during a running jog: refused with `DeviceBusy`, nothing queued.
    - Ctrl-C 2 s into `el-devices xcarve home`: the driver sent a soft reset, GRBL
        answered `ALARM:6` (reset during homing), and the axis stopped at once.
