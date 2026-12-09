# Foldio360 turntable and halo

The Orangemonkie Foldio360 is a Bluetooth LE turntable with a built-in LED ring (the
halo). The driver is `educelab.devices.stages.foldio360.Foldio360`. Check a unit by hand
with `el-devices foldio` ([Manual check](#manual-check)). To use it from Python, see
[Stages](../stages.md).

The protocol facts here come from two Android HCI snoop captures of the official app
driving a Foldio360 (firmware `V1.0.2_1712M02669`), plus live probing of the same unit
from a direct client. Each capture holds a **single continuous BLE connection**: t = 53.8 s
to 2230.0 s, one discovery pass, one CCCD write, and disconnect reason `0x16` (terminated
by the local host). See [Capture provenance](#capture-provenance).

**Verified** means observed directly. **Assumed** and **unknown** mean untested. The
driver treats them as hazards (see [How sure we are](README.md#how-sure-we-are)).

## Start here

1. Close the official app and power the turntable. Only one BLE central can hold the
    link, so turn off the app or the phone's Bluetooth. On macOS, give the terminal
    Bluetooth permission ([macOS setup](../setup/macos.md#foldio360)).
2. Run `el-devices foldio scan` to find the address (a UUID on macOS).
3. Run `el-devices foldio --address <address> status` to read the firmware, position and
    halo level.
4. Run `el-devices foldio --address <address> rotate CW 90 -s 3`. The platter should
    turn clockwise. The app's Left button is `CW`, so use the wire values, not the app's labels.
5. After every power-on, align the platter to a fiducial and keep that offset in your own
    code. The position counter can't hold it ([State and recovery](#state-and-recovery)).

Moves block until they finish ([Timing](#timing)). Opening takes seconds
([Connecting](#connecting)). The halo is off at power-on. `run` accepts only some frame
counts ([run / continue / ir_shutter](#run--continue--ir_shutter)). Read
[Hazards](#hazards) before you build on the position.

## Identity

| | |
|---|---|
| Vendor | Orangemonkie |
| Model | Foldio360 |
| Firmware seen | `V1.0.2_1712M02669` (one unit: the captures, the original client, and the driver's hardware run on 2026-10-16). The original client is the standalone Python client from the reverse-engineering runs ([Capture provenance](#capture-provenance)) |
| Reading the version | `get_status` replies with the firmware string ([Command reference](#command-reference)) |

**Advertisement** (verified live against firmware `V1.0.2_1712M02669`, not from the
captures — both captures begin after discovery):

| Field | Value |
|---|---|
| Local name | `Foldio360` |
| Service UUIDs | `6e400001-b5a3-f393-e0a9-e50e24dcca9e` (NUS) |
| Service data | none |
| Manufacturer data | none |
| TX power | −4 dBm |

Either the name or the service UUID is enough to find the turntable.

The BLE address is unchanged across a power cycle (verified), so a cached address survives
even though the device's state does not ([State and recovery](#state-and-recovery)).

**What "address" means depends on the host.** On macOS, CoreBluetooth hides MAC addresses
and gives each peripheral a UUID instead. For example: `E8A05472-C1C6-BF86-D37F-32C827F0F04A` for
the lab's unit (verified 2026-10-16). On macOS, `Foldio360(address=...)` and
`el-devices foldio --address` take that UUID. Only the hardware tests
(`tests/test_foldio360_hardware.py`) read `FOLDIO360_ADDRESS`. The UUID is per host:
another Mac sees a different UUID for the same turntable, so you can't share an address
between machines. On Linux and Windows, bleak uses the MAC address (**assumed**; not tried
with this turntable).

## Hazards

- **Silent position errors.** The counter can't see the platter. A hand-turn, stall or
    obstruction leaves it wrong with no error, and a power cycle re-zeros it undetectably
    ([State and recovery](#state-and-recovery)).
- **The app's Left/Right labels are inverted** relative to the wire values
    ([rotate](#rotate)).
- **`mode` is not validated** by the firmware, so a bad value is silently accepted
    ([Response grammar](#response-grammar)).
- **Untried `run` frame counts wedge** until cancelled
    ([run / continue / ir_shutter](#run--continue--ir_shutter)).
- **A jog outlives the process that started it.** It runs until cancelled. If your app
    can crash or be killed mid-jog, call `stop()` after opening.
- **Acks are dropped** under back-to-back writes, which throws off a client that waits for
    every one ([Command/response pairing](#commandresponse-pairing)).

## Manual check

`el-devices foldio` checks a turntable by hand. Close the official app first.

```bash
el-devices foldio scan                       # list advertisers; find the address (a UUID on macOS)
el-devices foldio --address XX:XX status     # firmware, position, halo level
el-devices foldio --address XX:XX rotate CW 90 -s 3
el-devices foldio --address XX:XX goto 0     # the counter's zero, not a fixed place
el-devices foldio --address XX:XX halo 0.5
el-devices foldio --address XX:XX stop       # cancels both modes, e.g. a stray jog
```

Without `--address`, each command scans first (8 s by default, `--scan-timeout`). The
command doesn't cache the address; that is the caller's job.

- Directions are the wire values `CW` and `CCW`. The command refuses the app's Left/Right
    labels because they are inverted.
- Speeds are the firmware's 1 to 3.
- Ctrl-C during a move stops the turntable before exiting.

`el-devices discover` also scans and lists turntables found by name or service UUID. A
turntable connected to another host doesn't advertise, so it isn't listed.

Dated runs are in [Hardware runs](#hardware-runs).

## Driver behavior

How `Foldio360` maps the protocol onto the `Stage` role:

- **Axis.** One wrapping rotary axis, `"theta"`, in degrees. Its machine coordinate is
    the firmware's position counter, so it inherits everything in
    [State and recovery](#state-and-recovery). `can_home` is false: the counter has no
    hardware reference.
- **Whole degrees.** The counter counts whole degrees. The driver rounds every target
    and offset to the nearest degree, and `position()` always reports whole degrees.
    A move counts as arrived when `get_position` reads within ±1° of the target, the
    counter's resolution ([get_position / get_bright](#get_position--get_bright)). A
    reading further off raises `PositionError`.
- **Moves.** `move_to` reads the counter and turns the shorter way. An exact half-turn
    goes counter-clockwise. `move_by` is literal: `+720` turns twice.

    - Turns longer than one revolution are sent as rotations of at most 360°. Rotations up
        to 380° are verified and longer ones untried.
- **Timeouts.** With `timeout=None`, each rotation's limit is the watchdog from
    [Timing](#timing), not `Stage.move_timeout`. If a rotation outlives its limit, the
    driver cancels it, re-reads the counter, and raises `DeviceTimeout`. `timeout=math.inf`
    waits indefinitely, as the guide promises for every device.
- **Position.** When no other thread is talking to the turntable, `position()` reads the
    counter, so it follows a jog. During a move it returns the last value read, without
    waiting or estimating. The protocol allows one outstanding command, and a move's
    `rotate` stays outstanding until it finishes.
- **Jog.** `jog()` sends a mode-0 `rotate` and returns on its spin-up ack. Closing the
    device cancels a jog it started. Moving or jogging again while a jog runs raises
    `DeviceBusy`, because what the firmware does with a `rotate` during a jog is untested.
- **Stop.** `stop()` never waits for the device lock.

    - When no other thread is talking to the turntable, it sends `cancel(0)` for a jog it
        started. Otherwise it sends `cancel(0)` and `cancel(1)` 150 ms apart, because motion
        started elsewhere has an unknown mode. The driver logs a lost cancel ack and doesn't
        raise.
    - During a move it sends `cancel(1)` without waiting. The move then waits until the
        link has been quiet for 300 ms, discarding the OKs the cancel produced. That is one or
        two OKs: whether a cancelled `rotate` still sends its own OK is **unknown** (see
        [cancel](#cancel)). The move then re-reads the counter and raises `PositionError`.
    - `stop()` only cancels motion. It never sends `set_bright`, so the halo keeps its
        level. The firmware's own `cancel` leaves the halo alone too (**verified**
        2026-10-19 by `test_stop_leaves_the_halo_alone`, firmware `V1.0.2_1712M02669`).
- **Stray replies.** The driver counts acks nobody waits for, such as the ack of a cancel
    sent during another command, or a reply that arrives after its timeout. The next command
    waits for the link to go quiet and discards them. A query that receives an unexpected
    `OK` skips it.
- **Halo.** `Foldio360.halo` is a `Light` with one mono channel, `"halo"`. It shares the
    turntable's connection and lock, so a halo command waits for a move.

    - You can open and close the halo on its own. If the turntable is closed, opening the
        halo opens it and remembers doing so, and closing the halo then closes the turntable
        too. Otherwise closing the halo closes only the halo. Closing the turntable always
        closes the halo.
    - Levels 0.0 to 1.0 are sent as whole percent (rounded), and `level()` reads
        `get_bright`.
    - Writes are at least 50 ms apart, so ramps get their acks.
    - If an ack still doesn't arrive within 0.5 s, the driver reads the level back. If the
        level landed, the write counts as done and the ack is counted as a stray and drained.
        Otherwise the driver raises `DeviceTimeout`.
- **Capture sequence.** `run(frames, on_frame)` holds the device lock for the whole
    sequence and calls `on_frame(index)` at each frame.

    - If `on_frame` returns `False`, the sequence ends early. If it raises, the driver
        cancels the sequence and propagates the exception.
    - The steps run at the stage's speed, and each `continue` gets the watchdog for one step
        (at least 5 s).
    - Like a move, `stop()` from another thread sends `cancel(1)` and the sequence raises
        `PositionError`.
    - Moving or jogging from inside `on_frame` raises `DeviceBusy`.
    - A front end that offers a frame count should offer `KNOWN_GOOD_FRAMES` and let free
        entry reach the rest. The driver passes a count outside 24/36/48 through. The wedge
        surfaces as `DeviceTimeout` after a single `cancel(1)`.
    - On hardware, only the first three frames of `run(24)` have been run through the
        driver (2026-10-16; they stepped clockwise). A full sequence and `set_signal()`
        haven't been run.
- **Errors.** The driver checks arguments before it sends anything, because `FAIL`
    doesn't say which argument was wrong.

    - `CommandRejected` means the device answered `FAIL`.
    - `UnexpectedResponse` (a `DeviceError`) means a reply that makes no sense for the
        command. It almost always means lost command/response sync. Stop, and reconnect if it
        repeats.
    - Connection failures from bleak are wrapped. A timeout is `DeviceTimeout`, anything
        else is `DeviceNotFound`, and a failed write is `NotConnected`.
- **Discovery.** `Foldio360.discover()` scans for the scan window (8 s) and lists
    advertisers that match by name or service UUID, without connecting. A failed scan, such
    as no adapter, raises `DeviceError`.
- **Testing.** `Foldio360(transport=...)` takes anything with `connected`, `address`,
    `connect()`, `close()`, `send(command)`, `read(timeout)`, and `drain()`. Framing lives in
    the transport, so `read()` returns whole replies. `tests/fakes/foldio360.py` emulates the
    firmware for offline tests.
- **Speed.** `speed()` lists the firmware's three speeds as deg/s, the reciprocal of each
    speed's timing slope: about 7.30, 9.71, and 14.68 deg/s. Speed 2 rests on a
    single-angle fit and speed 3 on two angles. The 2026-10-16 run matched both at 90°
    ([Timing](#timing)).

## Notes for a client

Design advice for an asyncio client, most important first. It rests on
[State and recovery](#state-and-recovery), [Timing](#timing) and [Protocol](#protocol).
The driver follows it, except that its public API is blocking (ADR 0001). So `run` takes a
per-frame callback instead of being an async iterator.

- **Stack:** `bleak` + `asyncio`. Scan by name `Foldio360` or by service UUID
    `6e400001-b5a3-f393-e0a9-e50e24dcca9e`. Address characteristics by UUID, not by the
    handles in this document. Handles are stable for this firmware but not guaranteed.
- **Enable notifications before the first write.** Call `start_notify` on the TX
    characteristic, then write commands.
- **Write with `response=False`** (`write_gatt_char(..., response=False)`), as the app does.
- **Chunk at 20 bytes** in the write helper. Only `set_signal` needs it today, but the
    20-byte ceiling is real.
- **Model the response channel as a queue, not a callback.** Keep one outstanding command
    and `await` the next notification. Derive the `rotate`/`run` timeout from
    [Timing](#timing) rather than using a constant.
- **Make `rotate` awaitable to completion.** Return when `OK` arrives, since `OK` means
    "done". Offer a separate fire-and-forget variant.
- **Expose `run` as an async iterator** that yields frame indices. The caller can `await`
    its own capture between steps, and the library sends `continue` on the next iteration.
    Terminate on index `0`.
- **Ask the device where it is.** `get_position` returns a 0–359 angle. It survives
    reconnects and follows jog motion, but a power cycle re-zeros it
    ([get_position / get_bright](#get_position--get_bright)). Don't dead-reckon from
    commanded angles. That is strictly worse.
- **Home with the counter.** Read `get_position` and rotate the shorter signed difference.
    Expect ±1° from the counter's resolution. Don't iterate to close that last degree,
    because you would chase quantization noise.
- **Don't reimplement the app's quirks.** Pass `speed` through for every angle, drop the
    trailing `cancel`, and implement repeat as a loop.
- **Validate arguments in the client.** The firmware does validate (it answers `FAIL`,
    [Response grammar](#response-grammar)), but `FAIL` does not say which argument was
    at fault. Check `dir ∈ {CW, CCW}`, `speed ∈ 1..3`, `brightness ∈ 0..100`, `frames ≥ 1`,
    `deg ≥ 1` for fixed-angle moves.
- **Name directions by the wire value** (`CW`/`CCW`), not the app's labels, and document
    that the app calls `CW` "Left". Anyone reading a trace next to your code would be
    confused by an inherited inversion.

Minimal capture, for reference: enable notifications → `set_bright(60)` →
`run(36,2)` → loop {await index, expose, send `continue`} until index `0`.

## State and recovery

**The position counter does not survive a power cycle (verified).** Parked at 122 with
brightness 42, unplugged, and re-read, both came back **0**. Zero is not a place on the
platter. It is *wherever the platter was sitting when the device was switched on*. Nothing
in the protocol reveals that a power cycle happened. (The BLE address survives, though; see
[Identity](#identity).)

**The counter is an accumulator, not an encoder (verified).** With the device powered and
reading 100, the platter was turned by hand and it still read 100. The counter adds up
*commanded* motion. It cannot see the platter.

So `get_position` is exactly as truthful as client-side dead reckoning, and it fails the
same way: silently. It can't detect a hand-turned platter, a missed step, a stall, a
slipping subject or an obstructed move. After any of those, it reports a position the
platter is not at. Its ±1° residual is rounding inside that accumulation, not sensor
resolution.

The counter still beats client-side tracking for two reasons:

- It survives a reconnect within a power session.
- It integrates **jog** motion, whose duration a client can't time accurately from outside.

A rig that must *know* where the platter is has to verify optically. Nothing in this
protocol can.

Consequences for a client:

- Homing is **repeatable within a power session** and meaningless across one. Even within
    a session, it holds only as far as the motor keeps up with what it is told.
- A rig that needs the same physical zero every session must establish it outside the
    protocol. Align to a fiducial after power-on and keep the offset client-side, or find
    home optically from a reference frame.

    - There is no `set_position` to fold the offset into the device
        ([get_position / get_bright](#get_position--get_bright)).
    - Per ADR 0003 the offset is the consumer's, not the driver's. The driver reports the
        device counter as machine coordinates and does not home.
- Brightness resets to 0 as well, so the halo is off at power-on whatever its last level.
- **Don't iterate to close the last degree.** A move to 90 that reads 89 is the counter's
    quantization, not an error. A correction loop chases noise and never converges. The
    driver accepts ±1°.
- **A position is evidence that a move was commanded**, not that it happened.
- **Don't guess at power cycles.** A position of 0 on connect proves nothing, and a wrong
    guess is worse than re-pinning after every power-on.
- **A consumer that persists an origin takes on this hazard.** It owes its users a warning
    wherever it shows a position relative to that origin.
- **Cache a position only under these conditions.** Hand-turning doesn't change the
    counter and no second central can hold the link, so only your own commands move it.
    Drop a cached position after any move and after any `DeviceError`, since a timed-out move
    may have stopped partway. Don't cache one while a jog is running.

## Timing

22 timed moves from 1° to 380° at speed 1 fit a straight line with a **maximum residual of
78 ms**:

```
duration_s = 0.13696 * degrees + 0.1403      # speed 1: 7.30 °/s + 140 ms spin-up
```

It predicted the 380° move at 52.18 s against 52.158 s measured.

| speed | 90° duration | sustained rate | samples |
|---|---|---|---|
| 1 | 12.486 s | 7.21 °/s | 4 |
| 2 | 9.413 s | 9.56 °/s | 3 |
| 3 | 6.271 s | 14.35 °/s | 4 |

**Only speed 1 has a multi-angle ladder in the captures.** Speeds 2 and 3 were measured at
90° there, so their intercepts are assumed equal to speed 1's. A live run adds a 45° point
for speed 3, below.

```
slope_s_per_deg = {1: 0.13696, 2: 0.10303, 3: 0.06812}   # 2 and 3 are ASSUMED
intercept_s     = 0.1403
```

**Live runs support speed 3's assumed intercept.** A 45° move at speed 3 took 3.229 s and
3.228 s against a 3.205 s prediction (+24 ms), a second angle for speed 3.
Speed 1 was re-confirmed at 90°: 12.466 s and 12.442 s against 12.467 s predicted, inside
25 ms. Speed 2 still rests on a single 90° sample.

`OK` is deferred, so a client is blind for the whole duration of a long move. Use the model
as a **watchdog**, not as a substitute for the notification. Flag an error if
`2 × predicted + 1 s` elapses with no `OK`. The driver does exactly that
(`watchdog_seconds`).

**Through the driver** (2026-10-16, firmware `V1.0.2_1712M02669`, the lab's unit), each
time a whole `move_by` or `move_to` call:

| Move | Measured | Model | Difference |
|---|---|---|---|
| 90° at speed 1 | 12.707 s | 12.467 s | +0.240 s |
| 90° at speed 2 | 9.701 s | 9.413 s | +0.288 s |
| 90° at speed 3 | 6.573 s | 6.271 s | +0.302 s |
| 380° at speed 3, as legs of 360° and 20° | 26.70 s | 26.17 s (two intercepts) | +0.53 s |
| `move_to` 20° the short way, speed 1 | 3.06 s | 2.88 s | +0.18 s |

Every call ran 0.18 to 0.30 s per rotation over the model. A `move_by` call does more than
the rotation. It reads the counter before the move and again to check arrival, each a
round trip plus the 30 ms digits-only settle. Those two reads account for roughly this
overhead (**assumed**: the reads weren't timed on their own).

The model still describes the motion. Speeds 2 and 3 each have a 90° sample through the
driver that matches their assumed fits within that overhead. A 2 s jog at speed 1 covered
15°, as it did with the original client.

The watchdog needs no change. It times only the wait for the rotation's `OK`, not the
counter reads around it. `2 × predicted + 1 s` leaves seconds of margin (13.5 s for 90° at
speed 3, which took 6.6 s in total).

Other timings the driver relies on:

| What | Value | Source |
|---|---|---|
| Reply to any command except a move | ≤ ~200 ms; driver waits 5 s | `get_status` 35–65 ms ([Connect sequence](#connect-sequence-used-by-the-app)); jog ack ~142 ms ([rotate](#rotate)) |
| Gap below which an ack can be lost | ~100 ms | [rotate](#rotate), [set_bright](#set_bright) |
| Spacing between the two cancels of a blind stop | 150 ms | Clears the ~100 ms window above |
| Brightness write pacing for reliable acks | ~50 ms | [set_bright](#set_bright) |
| Scan window when no address is given | 8 s | Opening by scan took ~9.5 s, by address ~1.8 s ([Connecting](#connecting)) |
| `get_position` round trip | ~180 ms | Measured with the original client; why `position()` is cached during a move |
| Default limit for a rotation | `2 × predicted + 1 s`, per leg | The watchdog above; loose because speed 2 rests on a single-angle fit and speed 3 on two angles |
| Quiet time before stray replies count as drained | 300 ms | Replies arrive within ~200 ms |
| Wait for a brightness ack before reading the level back | 500 ms | Well past the ~200 ms reply time |

## Transport

The turntable has no proprietary service. It exposes a plain-text serial console over a
stock **Nordic UART Service (NUS)**, so any NUS-capable client works unmodified.

| Attribute | Handle | UUID | Properties | Role |
|---|---|---|---|---|
| Service | 0x000C–0x0011 | `6e400001-b5a3-f393-e0a9-e50e24dcca9e` | — | NUS |
| TX (device → client) | 0x000E | `6e400003-b5a3-f393-e0a9-e50e24dcca9e` | Notify (0x10) | Responses |
| CCCD | 0x000F | `00002902-…` | Read/Write | Must be enabled first |
| RX (client → device) | 0x0011 | `6e400002-b5a3-f393-e0a9-e50e24dcca9e` | Write, WriteNR (0x0C) | Commands |

A legacy Nordic DFU service occupies handles 0x0012–0x0019 and is never touched during
normal operation. Ignore it.

Only one BLE central may hold the link. Close the official app (or disable the phone's
Bluetooth) before a host connects. A second process, or a stale connection that was never
closed, takes the device away just the same.

### Connecting

Measured with the original standalone client:

- **Scanning** waits out the scan window (8 s by default), so opening by scan takes about
    9.5 s. **Connecting to a known address** skips the scan and takes about 1.8 s.
- The BLE address survives a power cycle ([Identity](#identity)), so caching it
    saves time. Caching is the consumer's job, not the driver's.
- If you cache an address, pass a short `connect_timeout` (the original CLI used 6 s).
    Bleak's default is 30 s, which makes a stale address cost far more than it saves. Fall
    back to a scan when it fails.
- **On macOS an empty scan is ambiguous.** A missing Bluetooth permission (System Settings
    > Privacy & Security > Bluetooth) and a switched-off turntable both return no devices,
    with no error. `scan_lines()` lists every advertiser. `EMPTY_SCAN_NOTE` explains this
    for front ends to show. Setup steps: [macOS](../setup/macos.md#foldio360).

### Framing

- Commands are **bare ASCII**: no terminator, no length prefix, no checksum. The closing
    `)` is the only delimiter. `get_status` and `continue` have no parentheses at all.
- The app writes only with **ATT Write Command (opcode 0x52, unacknowledged)**. The
    characteristic also advertises acknowledged Write, which is untested but should work.
- **No ATT MTU exchange occurs.** The link stays at the 23-byte default, a 20-byte
    payload ceiling.
- One command (`set_signal`) exceeds 20 bytes and is split across two consecutive writes.
    **The firmware reassembles a byte stream, so one write ≠ one command.** A client must
    chunk long commands at 20 bytes, and an emulator must buffer until `)`.

### Connect sequence used by the app

1. Discover services/characteristics.
2. Write `0x0001` to the CCCD at handle 0x000F.
3. Wait ~500 ms.
4. Send `get_status`.

**The ~500 ms settle in step 3 is not required — verified** (2026-10-16 and 2026-10-19,
firmware `V1.0.2_1712M02669`, the lab's unit, macOS). The driver sends `get_status` as
soon as bleak's `start_notify` returns, with no wait, and the firmware answered on every
open in both hardware runs. `get_status` replies in **35–65 ms** (3 samples, live), so the
app's wait is not response latency either.

## Protocol

### Command reference

All commands go to handle 0x0011. All responses arrive as notifications on 0x000E.

| Command | Response | Verified |
|---|---|---|
| `get_status` | firmware string, e.g. `V1.0.2_1712M02669` | yes |
| `rotate(<dir>,<deg>,<speed>,<mode>)` | `OK` on **motion complete** | yes |
| `cancel(<mode>)` | `OK` | yes |
| `set_bright(<n>)` | `OK` | yes |
| `run(<frames>,<speed>)` | current frame index (starts at `1`) | yes |
| `continue` | next frame index, or `0` when the sequence ends | yes |
| `ir_shutter(0)` | current frame index, echoed | yes |
| `set_signal(<blob>)` | `OK` | yes |
| `get_position` | absolute angle, 0–359 | yes (undocumented, [get_position / get_bright](#get_position--get_bright)) |
| `get_bright` | current LED level, 0–100 | yes (undocumented, [get_position / get_bright](#get_position--get_bright)) |

The last two appear in **no capture and no vendor documentation**, because the official app
never sends them. Probing the firmware's vocabulary from a direct client found them.
`get_position` in particular changes how you should build a client
([Notes for a client](#notes-for-a-client)).

The full vocabulary is exactly ten commands: the eight the app uses plus these two.
Roughly forty other plausible names (`home`, `get_state`, `get_speed`, `info`, `version`,
`reset`, and so on) all answer `FAIL`.

The driver offers `run`, `ir_shutter`, and `set_signal` as Foldio360-only methods, outside
the `Stage` role (see [Driver behavior](#driver-behavior)). Through the driver, only the
first frames of a `run` and `ir_shutter` without a signal have been run on hardware
(2026-10-16). The official app and the original standalone client verified the rest of
their sections. `Foldio360.set_signal()` has not been run on hardware.

### rotate

`rotate(dir, deg, speed, mode)`

| Arg | Type | Observed values | Meaning |
|---|---|---|---|
| `dir` | literal | `CW`, `CCW` | Direction. `CW` turns the platter clockwise and `CCW` counter-clockwise (verified 2026-10-16, firmware `V1.0.2_1712M02669`, the lab's unit). **The app's *Left* button emits `CW`, *Right* emits `CCW`.** |
| `deg` | int | 1, 5, 10, 25, 30, 45, 60, 90, 380, and 0 (jog only) | Degrees to travel |
| `speed` | int | 1, 2, 3 | See [Timing](#timing) |
| `mode` | int | 0, 1 | `1` = travel a fixed angle and stop. `0` = run until cancelled (`deg` is then also 0) |

The capture and the operator's own session notes from the reverse-engineering runs both
confirm the Left/Right inversion: the notes record *right* as `CCW`. Keep this in mind
when you read traces ([Notes for a client](#notes-for-a-client)).

- `OK` fires when the motion **finishes**, not on receipt. A 380° move runs 52 s with no
    intermediate traffic.
- Angles **> 360 are executed literally**, not reduced modulo a revolution.
    `rotate(CCW,380,1,1)` ran 52.158 s, which is exactly the 380° prediction of the timing
    model, not the 20° one.
- `deg = 0` with `mode = 1` is **unknown**. The app suppresses it client-side (see
    [App quirks](#app-quirks--do-not-replicate)).
- `mode` values other than 0 and 1 are **unknown**.

**A jog acks on spin-up, not on cancel (verified).** At t = 213.269 the app sends
`rotate(CCW,0,3,0)` and `OK` arrives 142 ms later, while the platter is still turning.
`cancel(0)` 1.6 s afterwards draws its own `OK`. The ~142 ms matches the
[timing model](#timing) intercept (140 ms spin-up), so `mode = 0` acknowledges once the
motor is running. A client can treat starting a jog as a fast, blocking call.

At t = 211.251, `rotate(CCW,0,3,0)` and `cancel(0)` are sent 98 ms apart and **only one
`OK` comes back**. This is the dropped-ack behavior [set_bright](#set_bright) documents
for brightness, so it isn't unique to brightness. Back-to-back commands under ~100 ms can
cost an acknowledgement.

### cancel

`cancel(mode)` stops motion. The argument mirrors the `mode` of the `rotate` being
cancelled (`cancel(1)` after a fixed-angle move, `cancel(0)` after a jog). It is safe to
send when nothing is moving: the device still replies `OK`. It is idempotent in practice.

**`cancel(1)` stops a fixed-angle `rotate` in progress — verified** (2026-10-16, firmware `V1.0.2_1712M02669`, the lab's unit). A
180° `rotate` at speed 1, cancelled 3.0 s in, stopped at 21°, and the counter still read
the same two seconds later. The captures couldn't show this, because every `cancel` in them
follows a jog or a move that had already reported `OK`. Whether the cancelled `rotate` also sends
its own `OK`, besides the cancel's, is still **unknown**; the driver handles either.

### set_bright

`set_bright(n)` sets the halo LED ring. `n` is an integer **0–100**. Both endpoints are verified
(`set_bright(0)`, `set_bright(100)`, both acked). It takes effect immediately.

Rapid writes overrun the device. A slider drag emitting a write every ~15 ms produced
9 `OK`s for 15 writes, and 4 `OK`s for 12 writes. The values still land; only the acks
are lost. **Pace writes to ~50 ms** if you need per-value confirmation.

### run / continue / ir_shutter

**`run` turns clockwise — verified** (2026-10-16, firmware `V1.0.2_1712M02669`, the lab's unit). Through `Foldio360.run()`, the
first frames of `run(24)` at speed 3 stepped the counter +15° each, and the counter counts
up clockwise. The same run checked that `ir_shutter(0)` without a `set_signal` answers
`FAIL`. The rest of this section was observed with the app and the original client.

`run(frames, speed)`, `continue`, and `ir_shutter(0)` make up the 360° capture sequence.
It is the only stateful part of the protocol. `run` does **not** free-run: the turntable
steps, reports its position, and blocks until told to continue. The client owns all
shutter timing.

```
→ run(24,3)
← 1              # ~150 ms; frame 1 is the CURRENT position, no motion yet
   ... client exposes a frame ...
→ continue
← 2              # ~1.27 s; platter advanced 360/24 = 15°
   ... repeat through frame 24 ...
→ continue
← 0              # sequence complete
```

- `frames` divides a full revolution: step angle = `360 / frames`. `speed` follows
    the [timing](#timing) table.
- **`frames` is a whitelist, not an arbitrary integer (verified).** Only **24, 36 and 48**
    complete.

    - Every other value tested (2, 4, 6, 8, 12, 16, 18, 25, 30, 60, 72, 96) accepts the
        command and returns frame `1`, then **never answers `continue`**. The sequence wedges
        silently, with no error, and stays wedged until `cancel(1)`, which recovers it normally.
    - This is not a divisibility rule: 12, 60 and 72 are multiples of 12 and all wedge.
    - **The official app surfaces exactly 24, 36 and 48 and nothing else** (confirmed by
        the operator). The firmware implements only the paths its own app can reach.
    - A client should pass `frames` through rather than reject it. It must treat a stalled
        `continue` as the expected failure for an untried count.
- Frame indices are returned as **bare decimal ASCII**, not `OK`.
- `0` is the terminator, so indices are 1-based and `0` is never a valid frame.
- Step timing tracks the same rate model as `rotate` ([Timing](#timing)).
- Steps turn clockwise (verified 2026-10-16, see above).

With an IR-triggered camera the app inserts a shutter command per frame, which the device
acknowledges by **echoing the same frame index**:

```
← 1
→ ir_shutter(0)
← 1              # same index — this is the shutter ack, not a new frame
→ continue
← 2
```

Frame cadence measured: **1.29 s/frame** without `ir_shutter`, **2.32 s/frame** with it,
at 24 frames / speed 3.

**`ir_shutter` requires a prior `set_signal` (verified).** On a device that has not been
given a waveform, `ir_shutter(0)` answers `FAIL`, inside a `run` sequence as much as
outside one. Replaying the capture's Canon blob makes the very next `ir_shutter(0)` succeed.
The app hides this by sending `set_signal` when you pick a camera model, so the dependency
never shows up as a failure there. A client that wants IR triggering must select a waveform
first. A client that triggers its camera by other means can ignore `set_signal`.

`ir_shutter`'s argument is constrained: `ir_shutter(2)` answers `FAIL`, so `0` is one of a
small valid set, not just the one value ever sent. Its meaning is still **unknown**.

`ir_shutter(0)` also works **outside** a `run`, once a signal is set, and returns `1`.

The full 24-frame sequence completed identically **with no camera connected**. Nothing in
the handshake depends on the camera, so a client can drive `run`/`continue` and capture
images by any means it likes.

### set_signal (partially decoded)

The command itself is verified: replaying the capture's Canon blob with the original
client enabled `ir_shutter` ([run / continue / ir_shutter](#run--continue--ir_shutter)).
`Foldio360.set_signal()` has not been run on hardware, and the lab has no captured blob
for its own cameras.

The app sends it when you choose a camera model. It is the only non-ASCII command and the
only one that exceeds the MTU.

```
write 1 (20 B)  73 65 74 5f 73 69 67 6e 61 6c 28 31 32 21 03 10 27 03 e7 01
write 2 ( 7 B)  32 32 a2 1c e7 01 29

reassembled     "set_signal(" 31 32 21 03 10 27 03 e7 01 32 32 a2 1c e7 01 ")"
                              └─"12"─┘  ← probably the camera-model index
```

Reading the body as little-endian `uint16` after the leading `0x21`:

```
4099   807   487   12850   7330   487
```

`487 … 7330 … 487` matches the **Canon RC-1** remote signature (≈490 µs burst, 7.33 ms gap,
≈490 µs burst), which is good evidence the body is a microsecond timing list. The framing
of the rest (the leading `0x21`, and 4099 / 807 / 12850) is **not established from one
sample**.

A Python client doesn't need to decode this. `ir_shutter` emits the IR, and `set_signal`
only selects which waveform it fires. To get the blobs for other camera brands, step the
app's camera picker and diff the captures.

### get_position / get_bright

These queries are undocumented, and neither appears in any capture. Sending plausible
command names to the firmware and keeping whatever did not answer `FAIL` found both.

```
→ get_position
← 302            # absolute angle, 0-359, counted CLOCKWISE
→ get_bright
← 37             # matches the last set_bright
```

`get_position` is the significant one. Its verified behavior:

| Property | Result |
|---|---|
| Range | 0–359, wraps cleanly through 0 |
| Direction | **Increases clockwise**, decreases counter-clockwise |
| Tracks fixed moves | Yes: `rotate(CW,45,3,1)` moves it +45 |
| Tracks jog | Yes: a 2 s jog at speed 1 moved it +15, against 14.4 predicted |
| Survives reconnect | Yes: it is firmware state, not session state |
| Resolution | ±1° (quantization, not drift: errors scatter and do not accumulate) |

There is **no `set_position`**. It answers `FAIL`, as do `home`, `zero`, `goto` and every
other name tried. The counter is read-only, so to reach an angle you turn until it reads
that angle. That is enough for repeatable homing.

For why the counter re-zeros at power-on and doesn't sense the platter, see
[State and recovery](#state-and-recovery).

### Response grammar

The notify characteristic carries exactly four things:

| Pattern | Meaning |
|---|---|
| `OK` | The last command completed. For `rotate`, means **motion finished**. |
| `FAIL` | The device rejected the command. **No detail** — it does not say why. |
| `V<major>.<minor>.<patch>_<serial>` | Reply to `get_status` |
| decimal integer | Frame index during `run`, or the reply to `get_position` / `get_bright` |

**`FAIL` is a real error response, and the firmware does validate its arguments.** No
capture contains a `FAIL`, because the official app never sends anything invalid. The
rejections below come from probing with a direct client. Verified rejections:

| Command | Reply | Reading |
|---|---|---|
| `set_bright(101)`, `set_bright(-1)` | `FAIL` | brightness range is enforced |
| `run(24,4)`, `rotate(CW,1,4,1)` | `FAIL` | speed is enforced |
| `ir_shutter(2)` | `FAIL` | the argument is a small valid set, not free |
| `ir_shutter(0)` with no `set_signal` | `FAIL` | a missing precondition, not a bad argument |
| `garbage`, `help`, `home`, `rotate(` | `FAIL` | unknown commands are rejected, not ignored |
| `rotate(CW,1,1,2)`, `…,9)` | `OK` | **`mode` is *not* validated** — see [rotate](#rotate) |

A client still needs its own validation, because `FAIL` says nothing about *which*
argument was wrong. The one gap is `mode`: it accepts anything, so a typo there fails
silently.

An unterminated command such as `rotate(` answers `FAIL` immediately. It does not buffer
and swallow the next command, so the parser does not delimit on `)` alone.

All observed notifications are ≤ 17 bytes and arrive whole. A robust client should still
buffer rather than assume one notification = one response.

Responses have no terminator, so a digits-only notification is ambiguous. A complete `3`
and the head of a fragmented `302` are the same bytes. The driver waits 30 ms after a
digits-only reply, and up to 250 ms after any reply that doesn't match the grammar, before
believing it.

### Command/response pairing

The protocol has no sequence numbers or command echoes, so responses are matched purely by
order. Consequences for a client:

- **Keep one command outstanding at a time.** Otherwise you can't correlate an `OK` with a
    specific command.
- `rotate` and `run` block for seconds to a minute. Don't apply a short uniform timeout.
- `set_bright` acks are unreliable under load ([set_bright](#set_bright)), so a strict
    "wait for `OK` before the next command" loop stalls on brightness ramps. Either pace
    brightness writes or treat them as fire-and-forget.
- During a `run` sequence, `ir_shutter` and `continue` both reply with an index. Only the
    command you sent tells them apart: `ir_shutter` echoes the current index, `continue`
    returns the next.

### App quirks — do not replicate

These look like protocol rules until you compare captures. They are all client-side, and a
direct client can ignore every one.

**Manual angle entry always sends speed 1.** Two identical angle ladders were run, one with
the app's speed selector on 3×, one on 1×. Every command was byte-identical
(`rotate(CCW,N,1,1)`), and every duration matched within 40 ms:

| deg | selector 3× | selector 1× |
|---|---|---|
| 1 | 0.242 s | 0.275 s |
| 5 | 0.783 s | 0.903 s |
| 10 | 1.554 s | 1.548 s |
| 25 | 3.534 s | 3.569 s |
| 30 | 4.235 s | 4.193 s |
| 45 | 6.257 s | 6.248 s |
| 60 | 8.301 s | 8.374 s |
| 90 | 12.473 s | 12.485 s |

Only the 90° preset button, the jog control and `run` honor the speed setting. A direct
client can do what the app cannot: `rotate(CCW,25,3,1)`.

**The Repeat setting never reaches the wire.** `mode` stays `1` whether Repeat is Once or
Infinite. On Infinite, the app stops sending its automatic `cancel` and never clears its
"moving" UI state. In the capture the device finished normally and reported `OK`, but the
app sat waiting until cancelled by hand 14.4 s, 28.7 s and 10.9 s later on three separate
moves. **Infinite repeat is not implemented on the device.** To repeat, re-issue `rotate`.

**The trailing `cancel` is bookkeeping.** After a typed-angle move with Repeat = Once, the
app emits `cancel(1)` 3–17 ms after the completion `OK`. The notification handler fires
it, not a button release. The 90° preset never does this. The `cancel` has no effect on the
motor and is not required.

**0° is suppressed client-side.** Three attempts to enter 0 in the manual field produced
29 s of complete radio silence. The firmware's behavior on `rotate(dir,0,s,1)` is therefore
untested. Note that `deg=0, mode=0` is the jog command, so a fixed-angle zero may or may
not be handled.

## Unknowns

| Question | How to settle it |
|---|---|
| Does a cancelled `rotate` send its own `OK` as well as the cancel's? | `cancel(1)` does stop it ([cancel](#cancel)); log the notifications around a cancel at `DEBUG` |
| `set_signal` framing beyond the Canon match | Step the app's camera picker, diff the blobs |
| `rotate(dir,0,speed,1)` behavior | Send it — the app never will |
| `ir_shutter` arguments other than 0 | `2` is rejected; 1 and 3 untried |
| What `mode` ≥ 2 actually does | Accepted with `OK` ([Response grammar](#response-grammar)) but its effect is unobserved |
| `speed > 3`, `deg > 380` | `speed` 4 is rejected ([Response grammar](#response-grammar)); higher speeds and `deg > 380` untried |
| Does any `frames` outside 24/36/48 work? | Twelve values tried, all wedge ([run / continue / ir_shutter](#run--continue--ir_shutter)). The set matches the app's presets exactly, so probably not |
| Acknowledged writes (0x12) on RX | Untested; the characteristic advertises support |
| Does bleak on Linux or Windows address the turntable by MAC? | Run `el-devices foldio scan` on each |

## Hardware runs

**Last run: 2026-10-16**, on the lab's unit (firmware `V1.0.2_1712M02669`, macOS address
`E8A05472-C1C6-BF86-D37F-32C827F0F04A`), macOS, Python 3.13.15:

- `pytest -m hardware tests/test_foldio360_hardware.py -s`: all 18 tests passed in
    101.7 s. Measurements are under [Timing](#timing), [cancel](#cancel), and
    [run / continue / ir_shutter](#run--continue--ir_shutter).
- The halo read back 1.0, 0.5, 0.25, and 0.0 exactly, and a 21-step ramp paced at 50 ms
    landed its last level.
- `CW` turned the platter clockwise.
- Nothing surprising beyond the ~0.27 s per-move overhead under [Timing](#timing).

On 2026-10-19, same unit and firmware, `test_stop_leaves_the_halo_alone` passed on its own.

## Capture provenance

| | |
|---|---|
| Source | Android bug report → `FS/data/misc/bluetooth/logs/btsnoop_hci.log` |
| Captures | `bugreport.txt.1.txt` (first session), `bugreport.txt.2` (superset, both sessions) |
| Connection | one link, t = 53.8 s – 2230.0 s, ATT MTU 23 |
| Firmware | `V1.0.2_1712M02669` |
| Method | Timings measured between each ATT write and its notification; rotation rates are least-squares fits over the capture, not vendor figures. |

The reverse-engineering tools (`tools/parse_btsnoop.py`, `probe.py`) and the original
standalone client are in the `foldio360` repository.
