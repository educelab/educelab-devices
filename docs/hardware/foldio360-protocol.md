# Foldio360 protocol

The BLE protocol the Foldio360 turntable and halo speak, decoded from the vendor app's
traffic (see [Capture provenance](#capture-provenance)). What the driver does with it,
and what is known about the device, is in [foldio360.md](foldio360.md).

## Command reference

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
([Notes for a client](foldio360.md#notes-for-a-client)).

The full vocabulary is exactly ten commands: the eight the app uses plus these two.
Roughly forty other plausible names (`home`, `get_state`, `get_speed`, `info`, `version`,
`reset`, and so on) all answer `FAIL`.

The driver offers `run`, `ir_shutter`, and `set_signal` as Foldio360-only methods, outside
the `Stage` role (see [Driver behavior](foldio360.md#driver-behavior)). Through the driver, only the
first frames of a `run` and `ir_shutter` without a signal have been run on hardware
(2026-10-16). The official app and the original standalone client verified the rest of
their sections. `Foldio360.set_signal()` has not been run on hardware.

## rotate

`rotate(dir, deg, speed, mode)`

| Arg | Type | Observed values | Meaning |
|---|---|---|---|
| `dir` | literal | `CW`, `CCW` | Direction. `CW` turns the platter clockwise and `CCW` counter-clockwise (verified 2026-10-16, firmware `V1.0.2_1712M02669`, the lab's unit). **The app's *Left* button emits `CW`, *Right* emits `CCW`.** |
| `deg` | int | 1, 5, 10, 25, 30, 45, 60, 90, 380, and 0 (jog only) | Degrees to travel |
| `speed` | int | 1, 2, 3 | See [Timing](foldio360.md#timing) |
| `mode` | int | 0, 1 | `1` = travel a fixed angle and stop. `0` = run until cancelled (`deg` is then also 0) |

The capture and the operator's own session notes from the reverse-engineering runs both
confirm the Left/Right inversion: the notes record *right* as `CCW`. Keep this in mind
when you read traces ([Notes for a client](foldio360.md#notes-for-a-client)).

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
[timing model](foldio360.md#timing) intercept (140 ms spin-up), so `mode = 0` acknowledges once the
motor is running. A client can treat starting a jog as a fast, blocking call.

At t = 211.251, `rotate(CCW,0,3,0)` and `cancel(0)` are sent 98 ms apart and **only one
`OK` comes back**. This is the dropped-ack behavior [set_bright](#set_bright) documents
for brightness, so it isn't unique to brightness. Back-to-back commands under ~100 ms can
cost an acknowledgement.

## cancel

`cancel(mode)` stops motion. The argument mirrors the `mode` of the `rotate` being
cancelled (`cancel(1)` after a fixed-angle move, `cancel(0)` after a jog). It is safe to
send when nothing is moving: the device still replies `OK`. It is idempotent in practice.

**`cancel(1)` stops a fixed-angle `rotate` in progress — verified** (2026-10-16, firmware `V1.0.2_1712M02669`, the lab's unit). A
180° `rotate` at speed 1, cancelled 3.0 s in, stopped at 21°, and the counter still read
the same two seconds later. The captures couldn't show this, because every `cancel` in them
follows a jog or a move that had already reported `OK`. Whether the cancelled `rotate` also sends
its own `OK`, besides the cancel's, is still **unknown**; the driver handles either.

## set_bright

`set_bright(n)` sets the halo LED ring. `n` is an integer **0–100**. Both endpoints are verified
(`set_bright(0)`, `set_bright(100)`, both acked). It takes effect immediately.

Rapid writes overrun the device. A slider drag emitting a write every ~15 ms produced
9 `OK`s for 15 writes, and 4 `OK`s for 12 writes. The values still land; only the acks
are lost. **Pace writes to ~50 ms** if you need per-value confirmation.

## run / continue / ir_shutter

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
    the [timing](foldio360.md#timing) table.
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
- Step timing tracks the same rate model as `rotate` ([Timing](foldio360.md#timing)).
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

## set_signal (partially decoded)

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

## get_position / get_bright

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
[State and recovery](foldio360.md#state-and-recovery).

## Response grammar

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

## Command/response pairing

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

## App quirks — do not replicate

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
