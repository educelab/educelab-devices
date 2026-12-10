# Exposure on GenICam cameras

This page says what a [GenICam camera](genicam.md) (`SpinnakerCamera`, `AravisCamera`, `GenTLCamera`) promises about
its exposure, and what an app does when a promise can't be kept. Read it if you set long exposures, run auto exposure or time captures against exposure changes. The measurements behind it
are in the [Spinnaker cameras](../hardware/spinnaker.md) and [IDS U3-36P0XCP](../hardware/ids-u3-36p0xcp.md) hardware notes. [ADR 0008](../adr/0008-timing-settings-are-held-not-just-written.md) records the design.

## The guarantees

- **The exposure you set is the exposure integrated, or the write raises.** This holds
  free-running, on the software trigger and in preview, and after any history of
  switching between them.
- **`exposure_time`'s range is current.** Its `maximum` is the longest exposure the
  camera allows in its current state: the pixel format, image size, throughput limit,
  trigger and `frame_rate` all move it.
- **Frames carry the exposure the camera kept**, read back after every change, in
  `metadata["exposure_time"]`. Under auto exposure it's the camera's own choice
  ([Auto exposure](#auto-exposure)).
- **The `throughput_limit` you set is a ceiling.** The driver may run the link below
  it, never above, in captures and in preview. A CM3 moves its limit by itself when
  the image is resized with the rate off, and the driver puts it back. `open()` can only
  hold the limit it finds, so set `throughput_limit` after opening a camera another
  process may have left raised.
- **A frame's signal depends only on its exposure and gain**, not on the modes the
  camera went through to get there (checked within 3 % on the CM3-U3-50S5M and the IDS).

Cameras can cut an exposure on their own when anything that sets their frame period
changes. The CM3 does it silently: a 40 ms exposure read 27.87 ms after a switch to
Mono8. So after every write that can move the frame period, the driver fits the frame
rate to the exposure and reads the exposure back. A camera that cut it gets it written
again if it now allows it; otherwise the write that caused the cut is undone and raises.

## `frame_rate`

Offered on the models whose rate behavior was verified on hardware: the
CM3-U3-50S5M, the CM3-U3-31S4C and the IDS U3-36PxXCP-M. On other cameras the rate is
the camera's, and the read-back above still applies.

- **`AUTO`, as it opens:** the fastest rate the exposure allows, chosen by the driver
  (not the camera's own `AcquisitionFrameRateAuto`). A shorter exposure speeds frames
  back up. On a CM3, an exposure longer than its slowest rate (1 Hz) switches the rate
  off, which allows up to 32 s, and once off the rate stays off for any exposure
  longer than its fastest rate allows. Under auto exposure a CM3's rate is off.
- **A number, in Hz:** held, and the exposure is capped at one period (less the IDS's
  1 ms between frames), auto exposure's choice included. A rate too fast for the
  exposure set raises `CommandRejected` and leaves the rate as it was.
- **Under the software trigger** the rate limits nothing. A held rate comes back when the
  trigger goes back to `"Off"`, and the switch raises if the exposure no longer fits it.

## Auto exposure

With `ExposureAuto` on, the camera picks the exposure. On the CM3s, under
`frame_rate = AUTO`:

- **The rate is off**, so the period follows the exposure the camera picks. The
  camera's own automatic rate would cap it at one period, which a smaller preview image
  shortens: a decimated preview held it to 14.11 ms in a dim room, where free-running
  reached 124.03 ms (pgs-scan, 2026-12-04).
- **`throughput_limit` sets how long it can go.** With the rate off, the camera's
  ceiling goes as 1/limit: on a 50S5M in Mono16, 3.90 s at 10 MB/s, 487.76 ms at
  80 MB/s, 216.89 ms at 181 MB/s. A lower limit lets auto exposure go longer and sends
  frames slower; for the longest auto exposures, lower it
  ([Spinnaker cameras, Settings](../hardware/spinnaker.md#settings)).
- **Preview reaches what a capture does.** The ceiling also goes with the line width,
  so a decimated or narrower image lowers it at the same limit. Preview lowers its
  limit by the same factor, about half at 2×2, and bright scenes then preview at about
  half the frame rate the limit would allow, still faster than whole frames. A short,
  full-width region can fall up to 5 % short.
- **At the limit's minimum** preview can't go lower, and reaches about half a capture's
  ceiling. A preview with no `max_size` or `min_size` sends whole frames and always
  matches.
- **A held `frame_rate`** chooses speed instead: auto exposure is capped at one period,
  and preview keeps the limit set.
- **Switching auto exposure off** keeps the exposure it chose, with the rate left off.

Other cameras keep their own automatic rate under auto exposure.

## What moves the limits

Re-read `camera.setting("exposure_time")` after any of these writes; its `maximum` is the
new limit. Each write keeps the exposure or raises.

| Write | CM3-U3-50S5M | IDS U3-36PxXCP-M |
| --- | --- | --- |
| `pixel_format` | Changes the camera's own rate, which would cut 40 ms to 27.87 ms in Mono8; the fitted rate keeps it. Resets `throughput_limit` to the format's maximum | Not measured: Mono8 is its only plain format |
| `throughput_limit` | Sets the automatic rate: 52 ms at 190.9 MB/s, 124 ms at 80 MB/s. Lowering it silences the camera for many frames ([Hazards](../hardware/spinnaker.md#hazards)) | Free-running ceiling: 2.0 s at 162 MB/s or below, 1.40 s at 240 MB/s |
| `trigger` | `"Software"` lifts the ceiling to 32 s | `"Software"` lowers it to 0.60–0.70 s, depending on the limit. Over that, the IDS must free-run |
| `frame_rate` | A held rate caps the exposure at one period | The same, less 1 ms |
| Preview regions | Fitted, so the exposure is kept in every region. Under auto exposure the limit is fitted instead ([Auto exposure](#auto-exposure)) | Kept |

The CM3-U3-31S4C behaves as the 50S5M, with its own numbers (32.01 ms in Mono16 at its
maximum limit).

## When a write raises `CommandRejected`

A write that would shorten the exposure raises `CommandRejected`, with a message like this:

```text
<AravisCamera 4110091493>: trigger = 'Software' would cut the exposure from 1.5 s to
0.659 s; left at 'Off'
```

The write named would have made the camera keep a shorter exposure than the one set. The
driver undid it, so the camera is exactly as it was: same setting, same exposure. To make
the change, shorten the exposure first or pick a value that fits. For example, set a
slower `frame_rate` or `AUTO`, or leave an IDS free-running for exposures over about
0.6 s. An `exposure_time` write the camera would cut raises the same way and leaves the
exposure as it was.

## After shortening the exposure

A free-running camera is usually already exposing a frame when the exposure changes, and
that frame integrates the old exposure. Pass `not_before` to `capture_frame` to skip it:
frames that may have started before the change are dated by the old exposure, so they
count as stale.

The driver can't see which exposure a frame used, so it infers it from when the frame
ended:

- **After the window.** A frame that ends more than the old exposure (plus 10 ms) after
  the write began after it, and is dated by the new exposure.
- **Within the window.** The first frame to end inside the window is taken to be the
  one in flight and is dated by the old exposure. It may instead be a short frame that
  began after the write. Going from 2 s to 1 ms, its start can come out nearly 2 s
  early. With `not_before` that only costs a frame; without it, `Frame.timestamp` is
  wrong.
- **A late camera.** The window assumes the camera applies a new exposure from the
  first frame that starts after the write lands. A camera that applies it a frame later
  can deliver a frame that integrated the old exposure but ends after the window. That
  frame is dated by the new exposure, so `not_before` lets it through. A CM3 did this
  (below); the IDS hasn't been checked.

When timestamp accuracy matters after a large cut, wait one old exposure plus a frame
period before taking `not_before`. Preview and other uses that only need frames can
pull them at once.

Cameras that send chunk data (the CM3s) don't need the guess: each frame's
`ExposureTime` chunk says what it integrated, and dates it ([#56](https://github.com/educelab/educelab-devices/issues/56)). That also settles the
late camera: a CM3 at 1 Hz did begin a frame after a write and integrate the old
exposure, so under `not_before` a frame whose chunk differs from the exposure set is
dropped as stale. The window above applies only to cameras without chunks, such as the
IDS, and to a frame whose chunk is missing.
