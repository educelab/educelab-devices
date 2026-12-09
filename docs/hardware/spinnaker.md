# Spinnaker cameras (FLIR / Teledyne)

These notes cover Teledyne FLIR's machine-vision cameras. The lab drives them through the
Spinnaker SDK and its Python bindings, PySpin. The `pgs-scan` rigs use them, with several
cameras capturing together. The driver is `SpinnakerCamera` in
`educelab.devices.cameras.spinnaker`.

Its acquisition, settings, trigger and timestamp behaviour lives in the GenICam core
(`educelab.devices.cameras._genicam`,
[ADR 0006](../adr/0006-genicam-cameras-share-a-core.md)). The
[USB3 Vision drivers](usb3-vision.md) share that core, so what this page records about
that behaviour applies to them too, until their own hardware runs say otherwise. The
same cameras also run through `AravisCamera` and `GenTLCamera`, without PySpin. Those
runs are in [usb3-vision.md](usb3-vision.md#hardware-runs).

> Checked on one rig of five Chameleon3 CM3-U3-50S5M cameras and on one color
> Chameleon3 CM3-U3-31S4C. The runs span 2026-10-16 to 2026-12-08, through Spinnaker,
> Aravis and GenTL; each fact carries its own date and backend (see
> [Hardware runs](#hardware-runs)). Facts marked **assumed**, **unknown**,
> **unverified** or **unexplained** are still open. The
> [rig check steps](#rig-check-steps) settle most of them.

## Start here

If you own one of these cameras, do these first.

1. Install the SDK and a matching PySpin wheel ([Installing PySpin](#installing-pyspin)).
2. Run `el-devices spinnaker --frames 0` to list the cameras. Close SpinView first.
    Another program streaming from a camera doesn't block `open()`, but your first
    capture then times out ([Timing](#timing)).
3. Work through the [rig check steps](#rig-check-steps) before a rig relies on a model.

What to expect:

- **The camera streams from `open()` to `close()`.** A capture takes about two frame
    periods ([Capturing a frame](#capturing-a-frame)).
- **The camera keeps its settings between sessions.** Pin `pixel_format`, `gain` and
    `throughput_limit` at the start of every run ([Behaviour](#behaviour)).
- **Several cameras on one USB 3 link can saturate it.** Cap each camera with
    `throughput_limit`, set right after `open()` (after any `pixel_format` change), or use
    the software `trigger`
    ([Timing](#timing), [Hazards](#hazards), [Software trigger](#software-trigger-opt-in)).
- **`Mono16` is not a full 16-bit image.** Read [Pixel formats](#pixel-formats) before
    you rely on its values.

## Identity

- **Models.** The rig checked has five Chameleon3 CM3-U3-50S5M (mono, USB3), firmware
    1.12.3.00, serials 20305113, 20298452, 20305122, 20305114, 20298479 (verified
    2026-10-16).

    - It also has one Chameleon3 CM3-U3-31S4C (color, Sony IMX265, 2048 × 1536, `BayerRG`
        mosaic), firmware 1.12.3.00, serial 19299005. Aravis lists it by its USB serial
        `01267ABD`, as it does the 50S5M (verified 2026-11-19).
    - Other `pgs-scan` rigs may have Blackfly S bodies (assumed).
- **On the host,** the SDK enumerates the cameras, not a serial port or path. The serial
    number is how the driver addresses a camera.

    - Each camera reports `DeviceSerialNumber`, `DeviceModelName` and `DeviceVendorName` on
        its transport-layer node map (`cam.TLDevice`).
    - You can read these **without** initializing the camera. Verified on the CM3-U3-50S5M,
        SDK 4.4.0.246, 2026-10-16: `discover()` listed all five with serial and model without
        calling `Init()`.
- **Vendor and model strings.** `discover()` reports `vendor` and `model` from the
    `TLDevice` nodes. An open camera reports them from its own node map instead, through the
    shared GenICam core, as on every backend.

    - On the CM3-U3-50S5M both give vendor `Point Grey Research` and model
        `Chameleon3 CM3-U3-50S5M`. These are the strings `pgs-scan` 1.x wrote into EXIF and
        its saved config. GenTL and Aravis give the same strings (verified on all five units,
        SDK 4.4.0.246, macOS, 2026-10-29).
    - See [usb3-vision.md](usb3-vision.md#how-the-drivers-differ-from-aravis-and-gentl).

## Hazards

- **Changing a throughput limit and changing it back brightens the next frame on a
    triggered camera** (firmware 1.12.3.00, verified 2026-11-23 through Aravis and
    Spinnaker on a CM3-U3-50S5M, and on the CM3-U3-31S4C in Mono16).

    - It happens on a camera on its software trigger. After a frame at one limit, you write
        a lower limit and then the first one back, with no frame between.
    - The next frame then integrates the exposure × (the limit it returned to ÷ the last
        one written): 2.38-2.39× for 190.9, then 80, then 190.9 MB/s.
    - The nodes and frame metadata still read the exposure you set.
    - One more frame, a restart, or writing the limits with acquisition paused clears it.
        Rewriting the exposure doesn't.
    - pgs-scan met it as a 2.3× brighter capture after raising an idle camera's limit for
        a shot.
- **Lowering a throughput limit silences the camera for many frame periods.** Set limits
    up front or at short exposures, and don't lower one on a camera about to capture
    (firmware 1.12.3.00, verified 2026-12-03 through Aravis on five CM3-U3-50S5Ms).

    - After any `DeviceLinkThroughputLimit` write, the camera restarts its frame count and
        sends nothing for a number of frame periods. The silence grows as the limit falls.
    - At a 0.5 s exposure, it was about 37 periods at the 5.0 MB/s minimum (18.6 s). At 2 s
        it was 71-73 s.
    - It was about 7 periods at 50 MB/s, and about one when raised to the maximum.
    - At a 5 ms exposure it was about 3 periods at both 50 and 5 MB/s (325 ms and 3 s;
        verified 2026-12-04 on `0135D4E2`).
    - Writing the limit with acquisition paused doesn't shorten the silence. Frames then
        come normally.
- **The frame already begun still arrives first when you lower a limit.** Free-running,
    the frame the camera had begun arrives at once. It ended 2-4 ms before the write
    returned, every time. The silence follows it (verified 2026-12-04).

    - Captures deliver it like any other frame. Whether to keep it is the caller's choice
        (`not_before`).
    - It doesn't end the silence. Until a frame that began after the write arrives, a
        capture that times out raises `DeviceTimeout` naming the write, not `StreamStalled`.
    - Zoomed preview only raises the limit back, so it costs about one period.
- **Clearing a camera list while iterating it** (`pgs-scan` #90). `_remove_cameras` called
    `Clear()` inside the loop over the list.

    - Only the first camera was de-initialized. The rest stayed initialized, which makes
        `ReleaseInstance()` fail. This is a likely cause of "camera busy" on the next launch.
    - The driver clears lists only after the loop.
- **Hidden camera references.** Anything that keeps a camera pointer alive blocks
    `ReleaseInstance()`.

    - A leftover loop variable does. So does an exception whose traceback passes through a
        frame holding a camera, kept alive by a log record or a chained `raise ... from`.
    - PySpin's Python wrappers are ordinary methods, so a `SpinnakerException` raised by a
        camera method has that camera in its traceback (assumed).
    - The driver indexes camera lists instead of iterating them. It logs SDK errors as text
        and converts them to `DeviceError`s raised outside the `except` block, so they carry
        no `__cause__` or `__context__`.
    - The problem has been seen with the fake PySpin in the test suite, not on a rig.
- **Opening a camera twice in one process** (verified 2026-11-05 on CM3 20305122).
    Pointers from separate `GetCameras()` lists share one camera.

    - The second `Init()` succeeds, and only `BeginAcquisition()` fails, with `-1004`
        ("Camera is already streaming").
    - Cleaning up after that failure ended acquisition and de-initialized the camera under
        the first open, whose next read failed with `-2006`.
    - The driver checks `IsInitialized()` first and raises `DeviceBusy` without touching
        the camera.
- **Unreleased image buffers** (`pgs-scan` #83). `pgs-scan` released only the last frame
    of its stale-frame loop.

    - With `NewestOnly` buffering the pool is small, so leaked buffers pile up until
        `GetNextImage()` blocks. That shows up as intermittent capture timeouts partway
        through a long scan.
    - Its loop was also unbounded and skipped the incomplete check on the first frame.
    - The driver releases every buffer in a `finally`, bounds its retries by the capture
        timeout, and checks every frame.
- **Using pixels after `Release()`.** `GetNDArray()` is a view of the SDK's buffer, so the
    driver copies it before releasing (assumed, from `pgs-scan`'s `.copy()`).
- **`GetNDArray()` refuses packed and 4:2:x formats** with `-1003` (verified on the
    CM3-U3-31S4C, SDK 4.4.0.246). The driver reads `GetData()` for them
    ([Pixel formats](#pixel-formats)).
- **A numpy reference-count message at exit.** One `el-devices spinnaker` run ended with
    `*** Reference count error detected: an attempt was made to deallocate the dtype 4 (H)
    ***`.

    - It happened on 2026-10-20, after 100 Mono16 software-triggered captures from five
        cameras. It printed after the report. It was one of the eight step 10 runs that day.
    - numpy prints this when something releases a reference to a built-in dtype that it
        doesn't own, and keeps going.
    - Capture doesn't leak one. `GetNDArray()` and `GetData()` on images made with
        `Image.Create()` don't over 1000 calls (checked 2026-10-20). The dtype's reference
        count didn't change over 300 captures on 20305113 (hardware test, 2026-10-20).
    - The likeliest source is PySpin tearing down at interpreter exit (assumed).

## Manual check

`el-devices spinnaker` lists the cameras and the SDK version. Then it opens every camera
at once, so they all stream as on a rig. It captures from all of them together, each
capture with `not_before` set to the moment it was requested.

Per camera, it reports:

- Capture latency (request to frame returned).
- When exposure started relative to the request (`Frame.timestamp` minus request).
- Stale and incomplete frames dropped.
- Frames accepted with a missing trailer.
- The frame rate and MB/s the camera streams.

The command reports an exception in a capture thread as that camera's failure. It exits
1 if any capture failed. It reports a setting out of range as one line naming the camera
and the valid range. `--frames 0` only lists the cameras.

- `--exposure min` sets each camera's shortest exposure for the chosen pixel format.
- `--trigger software` switches every camera to software triggering. Each round fires
    every camera's trigger before collecting the frames.
- `--save-missing-trailer DIR` writes each frame accepted with a missing trailer to
    `DIR/<serial>-missing-trailer-<capture>.png`. It also writes one complete frame per
    camera, `DIR/<serial>-complete.png`, to compare against.

    - PNGs are 8- or 16-bit grayscale (or RGB), written without extra dependencies.
    - Bayer frames are saved raw, as grayscale. So are YCbCr frames, each row the pixels'
        bytes in the camera's order.
    - 12-bit frames are shifted up to fill a 16-bit PNG, with their depth in an `sBIT`
        chunk.

```bash
el-devices spinnaker                       # every camera, 20 captures each
el-devices spinnaker --serial 20000001 --frames 50 --exposure 0.01 --pixel-format Mono8
el-devices -v spinnaker --frames 0         # list only, with SDK debug logging
```

The hardware tests are `pytest -m hardware tests/test_spinnaker_hardware.py`. They use the
camera in `SPINNAKER_SERIAL`, or the first one attached. The multi-camera test uses every
camera. The tests put back any setting they change.

Dated runs are in [Hardware runs](#hardware-runs).

### Rig check steps

Run these on a multi-camera `pgs-scan` rig with Python 3.12, with `pgs-scan` closed,
because it would hold the cameras. Record the results in [Hardware runs](#hardware-runs), which
also explains the step numbers used there. Include the date, host OS, SDK version, and each camera's model, serial and firmware.

On every run:

- Pin `--pixel-format` and `--gain`. The cameras keep whatever the last program left.
- Pass `--throughput-limit` (the maximum, if you want none). The cameras keep that too.
- Send each run to its own log file, so a rerun doesn't overwrite an earlier one. For
    example: `... 2>&1 | tee spin-4-min-80.log`.

1. **Install.** In a checkout of this repo, run `python3.12 -m venv .venv`, then
    `.venv/bin/pip install -e . --group dev`. Then install the PySpin wheel matching the
    installed SDK ([Installing PySpin](#installing-pyspin)). Note which USB controller or
    hub each camera is on.
2. **Find the cameras.** `el-devices discover` and `el-devices spinnaker --frames 0`
    should list every camera with its serial and model. Run the second twice in a row. If
    the second run reports a camera as busy, the first didn't release the SDK.
3. **One camera at a time.** For each camera, run
    `el-devices spinnaker --serial <serial> --frames 50 --exposure 0.01`. On color models,
    add `--pixel-format RGB8`. Record firmware, the timestamp node, the latency and
    exposure-start medians, the dropped counts, and the streaming frame rate and MB/s.
4. **All cameras together, free-running** (see [USB topology](#timing)).

    1. Unthrottled: run `el-devices spinnaker --frames 100 --pixel-format Mono16 --gain 10
        --exposure min` (the settings of `pgs-scan`'s `utils/system_check.py`). Then run it
        again at the rig's usual exposure. Record each camera's latency median and its
        incomplete and failed counts, plus the "all cameras per capture" median.
    2. Throttled: repeat both runs with `--throughput-limit 80` added, which caps every
        camera at 80 MB/s. Record the same numbers, each camera's streaming frames/s, and
        the "throughput limit" and "resulting frames/s" each camera reports.

        - If the command says a camera has no `DeviceLinkThroughputLimit`, set its frame
            rate to about 16 in SpinView instead. Close SpinView, rerun without the option,
            and note that.

    Rising latency, incomplete frames, or failed captures with every camera streaming mean
    the USB link is saturated.

5. **USB bandwidth.** Add up the per-camera MB/s from step 4 per USB controller. Compare
    the total with what the controller can carry.

    - For one camera, open SpinView's stream statistics while
        `el-devices spinnaker --serial <serial> --frames 200` runs. Compare its frame rate
        and throughput with the command's estimate. That settles the frame-ID assumption
        under [Timing](#timing).
    - If the throttled run in step 4 still dropped frames, lower `--throughput-limit`
        (for example 70, then 60) and rerun it. Record what worked.
6. **Which moment the timestamp marks.** For one camera of each model, run
    `el-devices spinnaker --serial <serial> --frames 50 --pixel-format Mono16 --gain 0
    --throughput-limit 190` with `--exposure 0.001`, then with `--exposure 0.045`.

    - The frame rate caps the maximum exposure (52 ms at 19 frames/s on the
        CM3-U3-50S5M), so a longer exposure, such as 0.5 s, is refused.
    - The full throughput limit keeps the frame rate and readout the same in both runs.
        Gain 0 keeps the 45 ms frames from saturating.
    - The driver treats the timestamp as the end of exposure and subtracts the exposure.
        So latency minus the exposure-start median is exposure plus readout and transfer. It
        should rise by about 44 ms between the runs.
    - About 88 ms means the camera stamps the start, and the driver is wrong for that
        model.
7. **Hardware tests.** For one camera of each model, run
    `SPINNAKER_SERIAL=<serial> pytest -m hardware -s -v tests/test_spinnaker_hardware.py`.
    `-s` shows:

    - the timestamp node, offset spread and exposure start;
    - the stale and incomplete counts, and dtype reference drift over 300 captures;
    - the throughput limit's range;
    - the software-trigger switch time and per-capture exposure start.

    Where `AcquisitionResultingFrameRate` is readable, the throughput test also checks
    that the limit is in bytes.

8. **Another program holding a camera.** Open the camera in SpinView, run
    `el-devices spinnaker --serial <serial> --frames 1`, and record the error. On macOS the
    camera opens and the capture times out (`-1011`) after the 5 s timeout. Close
    SpinView.
9. **Missing trailers.** Rerun the uncapped 20 ms run from step 4, saving them:
    `el-devices spinnaker --serial <s1> --serial <s2> ... --frames 100 --pixel-format
    Mono16 --gain 10 --exposure 0.02 --throughput-limit 190.912 --save-missing-trailer
    missing-trailer 2>&1 | tee spin-9-missing-trailer.log`.

    - Open the PNGs next to each camera's `-complete.png`. Look for torn, shifted, or
        partly blank rows, especially at the bottom of the frame.
    - Record how many were saved and whether they looked right. That settles whether
        accepting them is safe.
    - The PNGs hold the raw 16-bit values. If they look nearly black, the data is
        right-aligned (see [the alignment note](#capturing-a-frame)).
10. **Software trigger versus free-running.** Use the same cameras on USB 3, Mono16, gain
    10 and 100 captures. Run step 4's four runs again with `--trigger software` added,
    each with its own log (for example `spin-10-trig-min-80.log`). Rerun the free-running
    ones in the same session for a fair comparison.

    - Record per camera the latency and exposure-start medians, and the incomplete,
        missing trailer and failed counts.
    - Record the "all cameras per capture" median, against the N × frame size /
        400 MB/s + exposure estimate.
    - Exposure start in trigger mode should be a few milliseconds at most (trigger
        latency).

Settled for the CM3-U3-50S5M:

- The throughput limit is in bytes, and the model has it.
- The timestamp node is `Timestamp`, and the timestamp marks the end of exposure.
- Mono16 data is left-aligned.
- Another program streaming shows up as `-1011` rather than `-1005`.
- Software triggering beats free-running on a shared link.
- Frames with missing trailers are intact.

Still open: the same facts for other models (on the CM3-U3-31S4C, `Mono16` is also
left-aligned; see [Pixel formats](#pixel-formats)), and the frame-ID assumption (step 5, not
yet run on any model).

## Installing PySpin

PySpin is not on PyPI, so `educelab-devices` has no extra for it. You need three things
from the same Spinnaker release: the SDK, its system dependencies, and its PySpin wheel.
This section records what is needed and why. For the steps, see the setup page for your
system: [macOS](../setup/macos.md#spinnaker), [Ubuntu](../setup/ubuntu.md#spinnaker) or
[Windows](../setup/windows.md#spinnaker). Teledyne packages the SDK for Ubuntu only, so
on Fedora you use Aravis for FLIR cameras ([Fedora](../setup/fedora.md#spinnaker)).

Without PySpin, `educelab.devices.cameras.spinnaker` still imports. The first call that
needs the SDK raises an `ImportError` that points to the [setup pages](../setup/index.md)
and to `el-devices setup check`.

### Versions

- **Spinnaker SDK 4.4.0 or newer.** If the SDK is older, `SpinnakerSystem.open()` raises
    `ImportError` naming the installed and required versions. That covers every camera and
    `discover()`. The driver reads the version from `System.GetLibraryVersion()` and
    compares it with `MIN_SPINNAKER_VERSION`.

    - 4.4.0 is the only release the driver's PySpin names were checked against (4.4.0.246,
        verified 2026-10-16).
    - It is also the first release with Python 3.12 wheels for macOS and Windows. The
        4.4.0.246 release notes say "Added PySpin 3.12 support for macOS and Windows".
- **Python 3.12.** PySpin ships cp310 and cp312 wheels. This package needs 3.11 or
    newer, so 3.12 is the only overlap.
- **numpy 2.** The 4.4.0.246 cp312 wheel declares `Requires-Dist: numpy >=2.0`.

    - Verified in the macOS arm64 wheel's metadata, 2026-10-16. Assumed the same for the
        Linux and Windows cp312 wheels.
    - PySpin gained numpy 2 support in 4.2.0.46. Release 4.3.0.189 moved the cp310 wheel
        back to numpy 1.x, which doesn't affect 3.12.
    - `educelab-devices` itself requires numpy 2 or newer.
- **The wheel's version must match the SDK's exactly.** Teledyne's PySpin install guide
    says that on Linux, "the wheel version must match the installed Debian package
    version".

The driver has no fallbacks for older SDKs. Here is what would break:

| SDK | What would break |
|---|---|
| before 4.4.0 on macOS or Windows | No Python 3.12 wheel |
| before 4.2.0.46 | No numpy 2 support |
| before 3.0.0.118 | Enums lacked the `SPINNAKER_` prefix ("Updated Spinnaker C++ enums with SPINNAKER prefix", 3.0.0.118), so the image status was `IMAGE_MISSING_TRAILER` (as `pgs-scan` `dev` still uses). This is assumed to be when the status names changed; the notes don't name the image status enum |
| unknown | `Image_GetImageStatusDescription()` (used by `pgs-scan` `dev`) is gone; 4.4.0 has `Image.GetImageStatusDescription()` and no SWIG-flattened `Class_method` functions at all. Which release changed this isn't in the release notes |

### macOS (Apple Silicon)

Spinnaker 4.x supports Apple Silicon only. Intel Macs need 3.2 (release notes,
4.1.0.172). 4.4.0 deprecates macOS 13.2 and older. The SDK needs four Homebrew
packages: `ffmpeg@6`, `libomp`, `libusb` and `pkgconf`
([setup steps](../setup/macos.md#spinnaker)).

- **ffmpeg must be 6.x.** The SDK links to Homebrew libraries by absolute path:

    - `libSpinVideo` links `/opt/homebrew/opt/ffmpeg@6/lib/libavcodec.60.dylib` and its
        siblings.
    - `libSpinnaker` links `/opt/homebrew/opt/libomp/lib/libomp.dylib` and
        `/opt/homebrew/lib/libusb-1.0.0.dylib`.
    - Verified with `otool -L`, SDK 4.4.0.246, 2026-10-16.
- **What the absolute paths mean for you.** `ffmpeg@6` needs no `brew link` and can sit
    alongside a newer `ffmpeg`. Homebrew must be at its default `/opt/homebrew` prefix.
- **pkgconf** (Homebrew's `pkg-config`) is reported as needed by the maintainer. PySpin
    4.4.0.246 imported on a Mac without it. It may only be needed by the SDK installer or
    for building the C++ examples (assumed). Installing the SDK on a Mac without it would
    settle this.

To check which SDK PySpin loaded:
`python -c "import PySpin; v = PySpin.System.GetInstance().GetLibraryVersion(); print(v.major, v.minor, v.type, v.build)"`.

### Linux (Ubuntu), unverified on lab hardware

This comes from Teledyne's guides (see [Sources](#sources)). 4.4.0 deprecates Ubuntu
18.04 and older. For the steps, see the [setup page](../setup/ubuntu.md#spinnaker).

- **Dependencies.** The Bumblebee X guide (SDK 4.1+) lists them for Ubuntu 22.04. Its
    ffmpeg library versions (`libavcodec58` and so on) are 22.04's. Other releases ship
    different numbers.
- **The installer,** `install_spinnaker.sh`, installs the Debian packages. It also
    offers two system changes:

    - A udev rule (`/etc/udev/rules.d/40-flir-spinnaker.rules`). It puts FLIR USB devices
        in the `flirimaging` group and adds your user to that group, effective at your next
        login. Without a rule, only root can open the cameras.
    - A USB-FS memory limit of 1000 MB. Teledyne says the default "is set to only allow
        streaming up to a total of 2MB over USB3", far below one camera. Since 2.0.0.109
        the installer can set this persistently.
- **The package's own rules** (`el-devices setup install-rules`) also cover FLIR
    (`1e10`).
- **The wheel** is the cp312 Linux wheel from the same release.

Kernel 6.8.0-40 and later broke large USB3 Vision transfers until a fix in 4.2.0.21
(release notes). This is another reason to stay on 4.4.0 or newer.

### Windows

Spinnaker runs on the lab's Windows rig (Windows 11, Python 3.12.10; see the 2026-11-09
runs in [usb3-vision.md](usb3-vision.md#2026-11-09-windows-gentl-five-cameras-stall-runs)).
The steps used to install it there weren't recorded. For setup, see the
[setup page](../setup/windows.md#spinnaker).

- Run the SDK installer as administrator, with the USB3 camera drivers chosen. Release
    3.1.0.79 fixed a failure when it wasn't run as administrator.
- Use 64-bit Windows 11. 4.4.0 deprecates 32-bit Windows and Windows 10 and older.
- Teledyne's PySpin install guide predates the 3.12 wheel. Its example uses Python 3.10.
- Other camera vendors recommend turning off USB selective suspend in Power Options when
    USB3 cameras stop streaming after a while. That advice is not from Teledyne.

### Sources

- Spinnaker SDK release notes: https://www.teledynevisionsolutions.com/support/support-center/technical-guidance/iis/spinnaker-sdk-release-notes/
- Installing PySpin: https://www.teledynevisionsolutions.com/support/support-center/technical-guidance/iis/installing-pyspin-for-the-spinnaker-sdk/
- Getting Started with the Bumblebee X (Ubuntu 22.04 dependencies): https://www.teledynevisionsolutions.com/support/support-center/application-note/iis/getting-started-with-the-bumblebee-x/
- Using Spinnaker on ARM and Embedded Systems (flirimaging group, USB-FS memory): https://www.teledynevisionsolutions.com/support/support-center/application-note/iis/using-spinnaker-on-arm-and-embedded-systems/
- FLIR Chameleon3 USB3 Vision Technical Reference, version 5.0, revised 2017-01-26 (FLIR's PDF, `CM3-U3-Technical-Reference.pdf`): specifications per model (the CM3-U3-31S4C's sensor, 12-bit ADC and image processing on p. 4), the ADC (p. 6), Pixel Formats (8.1, p. 47), and White Balance (8.17, p. 71).

## Differences from PySpin and SpinView

The driver is not a thin wrapper. This section lists where it differs from driving the
camera through PySpin or SpinView. If you need raw node access, or something listed under
[Not exposed](#not-exposed), use PySpin directly. Once the driver closes a camera, other
programs can use it.

### Setting names and units

| Driver setting | Node | Driver unit → node unit | Differences |
|---|---|---|---|
| `exposure_time` | `ExposureTime` | s → µs (× 10^6) | Read-only while `ExposureAuto` isn't `Off`; range depends on pixel format and frame rate ([Settings](#settings)) |
| `gain` | `Gain` | dB → dB | Read-only while `GainAuto` isn't `Off` |
| `ExposureAuto`, `GainAuto` | same | symbol → symbol | Choices are `Off` and `Continuous`; `Once` is left out |
| `SharpnessEnabled` | same | bool → bool | Offered while readable: in `Mono16` only on the CM3-U3-50S5M, and in every format but Bayer on the CM3-U3-31S4C; both open with it on ([Color](#color)) |
| `BalanceWhiteAuto` | same | symbol → symbol | Choices are `Off` and `Continuous`; `Once` is left out. Recorded in frame metadata ([Color](#color)) |
| `balance_ratio_red`, `balance_ratio_blue` | `BalanceRatio` with `BalanceRatioSelector` `Red`, `Blue` | ratio → ratio, unitless | Read-only unless `BalanceWhiteAuto` is `Off`; the selector is put back after each access. Recorded in frame metadata |
| `pixel_format` | `PixelFormat` | symbol → symbol | Mono8, Mono12Packed, Mono12p, Mono16, RGB8, 8/16-bit and 12-bit packed Bayer, `YCbCr8_CbYCr`, `YCbCr422_8_CbYCrY` ([Pixel formats](#pixel-formats)); changing it pauses acquisition |
| `width`, `height` | `Width`, `Height` | px → px | Read-only: the size of the frames a capture returns. Only preview sets a region of interest, and puts the capture's back ([usb3-vision.md](usb3-vision.md#preview)). 2448 × 2048 on the CM3-U3-50S5M, matching captured frames (all five, 2026-10-29) |
| `sensor_width`, `sensor_height` | `SensorWidth`, `SensorHeight` | px → px | Read-only; left out on a camera without them. 2448 × 2048 on the CM3-U3-50S5M: as found, no crop (`OffsetX` = `OffsetY` = 0) |
| `throughput_limit` | `DeviceLinkThroughputLimit` | MB/s → bytes/s (× 10^6) | Reads `None` while `DeviceLinkThroughputLimitMode` is Off; writing sets the mode On first ([Settings](#settings)) |
| `current_throughput` | `DeviceLinkCurrentThroughput` | MB/s ← bytes/s (÷ 10^6) | Read-only |
| `resulting_frame_rate` | `AcquisitionResultingFrameRate` | Hz → Hz | Read-only; not on the CM3-U3-50S5M |
| `frame_rate` | `AcquisitionFrameRateAuto`, `AcquisitionFrameRateEnabled`, `AcquisitionFrameRate` | Hz → Hz, or `AUTO` | CM3s only. Opens as `AUTO`, whatever rate the camera was left at |
| `link_speed` | `DeviceLinkSpeed`, else `U3VCurrentSpeed` | MB/s ← bytes/s (÷ 10^6), or the speed's nominal rate (SuperSpeed 625, HighSpeed 60, FullSpeed 1.5, LowSpeed 0.1875) | Read-only. The CM3-U3-50S5M has only `U3VCurrentSpeed` (through GenTL, 2026-11-09; untried through PySpin) |
| `trigger` | `TriggerMode`, `TriggerSource`, `TriggerSelector` | `Off` → `TriggerMode=Off`; `Software` → `TriggerSelector=FrameStart`, `TriggerSource=Software`, `TriggerMode=On` | Reads `None` for any other trigger setup (e.g. a hardware line); changing it pauses acquisition ([Software trigger](#software-trigger-opt-in)) |

`exposure_time`, `gain`, `pixel_format` and the four sizes are canonical names shared
by every camera. The others are Spinnaker-only names. Their units are chosen so they
read alike, rather than following the native node names.

On the CM3-U3-50S5M:

- `ExposureTime` is read-only under `ExposureAuto=Continuous` and writable again under
    `Off`.
- Its pixel formats captured in the hardware tests of 2026-10-19 and 2026-10-20. Which
    formats those tests covered isn't recorded.

On the CM3-U3-31S4C, every pixel format it offers captures (2026-11-19).

White balance and sharpening come and go with the pixel format, and so do their
settings.

### Behaviour

- **`open()` changes the camera.** It sets `StreamBufferHandlingMode=NewestOnly`,
    `AcquisitionMode=Continuous` and `TriggerMode=Off`.

    - It changes `PixelFormat` only if the current format isn't one the driver shapes.
        Then it picks RGB8 if offered, else the first format it shapes.
    - Everything else keeps what the camera last had: exposure, gain, the throughput
        limit, white balance and the camera's processing.
- **The camera is always acquiring.** `open()` calls `BeginAcquisition()` and `close()`
    calls `EndAcquisition()`. The camera free-runs with newest-only buffering
    ([Acquisition](#acquisition)).

    - With `trigger` set to `Software`, each capture fires `TriggerSoftware` instead.
        `trigger()` fires it ahead of the capture.
- **Some writes pause acquisition.** `pixel_format` and `trigger` do. So does
    `throughput_limit`, when its node isn't writable while acquiring. The driver ends
    acquisition, writes, and begins again.
- **Values are validated, snapped and clamped.**

    - The driver checks values against the setting's range before sending anything
        (`ValueError`, `TypeError`).
    - Inside the range, `throughput_limit` snaps to the node's increment.
    - Floats are clamped to the node's limits after unit conversion. GenICam would reject
        an off-increment or out-of-range value.
- **Timestamps are host time, at the start of exposure.** `Frame.timestamp` is the
    device timestamp plus a measured offset, minus the exposure time.

    - The driver reads the offset from `Timestamp`, or else `TimestampLatchValue`.
    - The raw counter marks the end of exposure. It is in metadata as
        `device_timestamp_ns` ([Timestamps](#timestamps)).
- **`not_before` drops stale frames.** The driver takes the next frame instead,
    re-measuring the offset every 5 stale frames, until the timeout
    ([Capturing a frame](#capturing-a-frame)).
- **Incomplete frames are dropped.** The exception is
    `SPINNAKER_IMAGE_STATUS_MISSING_TRAILER`, which the driver accepts and flags as
    `missing_trailer`.
- **Frame metadata** adds `color_filter` (in Bayer formats; `None` otherwise). Where the
    camera has them in its format, it also adds `BalanceWhiteAuto` and the two ratios
    ([Color](#color)).
- **Pixels are copied,** and every image buffer is released, before a frame is
    returned. `preview_frame()` keeps the pixel format. It is cropped and subsampled on
    request.
- **Errors.** Every `SpinnakerException` becomes a `DeviceError` with no `__cause__` or
    `__context__` ([Hazards](#hazards)):

    | PySpin | Driver |
    |---|---|
    | `SPINNAKER_ERR_TIMEOUT` (-1011) | `DeviceTimeout`; before the camera's first frame, the message adds that another program (e.g. SpinView) may be streaming from it |
    | `SPINNAKER_ERR_ACCESS_DENIED` (-1005) from `Init()` | `DeviceBusy` |
    | a camera already initialized in this process | `DeviceBusy`, before `Init()` ([Hazards](#hazards)) |
    | any error writing a setting | `CommandRejected` |
    | no camera with the serial | `DeviceNotFound`, listing the attached serials |
    | anything else | `DeviceError` |

- **One `System` per process.** Every handle and camera shares it, and the last one to
    close releases it ([Transport](#transport-the-pyspin-system)).
- **Minimum SDK is 4.4.0.** `open()` checks it and raises `ImportError` on an older SDK
    ([Versions](#versions)).

### Not exposed

- Frame rate on FLIR models other than the CM3s. The camera sets its own rate, and the
    driver only reads the exposure back.
- Turning `DeviceLinkThroughputLimitMode` off. To remove the cap, set the maximum limit.
- `Once` for `ExposureAuto`, `GainAuto` and `BalanceWhiteAuto`; auto-exposure and
    auto-gain limits; and auto white balance regions.
- Any trigger other than software triggering of single frames. That rules out hardware
    lines, `TriggerActivation`, `TriggerOverlap`, `TriggerDelay` and other selectors.
    `open()` sets `TriggerMode=Off`.
- Image geometry: setting `Width` and `Height`, offsets, and binning.
- On-camera processing:

    - Writing `BlackLevel` and `BlackLevelClampingEnable`, the LUT's table, and
        `pgrDefectPixelCorrectionTestMode`.
    - `HueAuto` and `SaturationAuto`, which offer only `Off`.
    - PySpin's `ImageProcessor` conversions.
    - `YCbCr411_8_CbYYCrYY` ([#43](https://github.com/educelab/educelab-devices/issues/43)).
- Buffer handling other than newest-only, and single-frame or multi-frame acquisition.
- Chunks other than `ExposureTime`, `Gain`, `BlackLevel` and `Timestamp`.
- User sets, events and callbacks, and GigE settings.
- Raw timestamps on demand (`TimestampLatch`). Only the offset is exposed, as
    `timestamp_offset` and `measure_timestamp_offset()`.

## State and recovery

- If `ReleaseInstance()` fails, the driver still forgets the instance and raises
    `DeviceError`, so the next open starts clean.
- Whether the SDK still holds the system until the process exits is **unknown**. It
    would take a release failure on real hardware to see.

## Timing

- **Capture timeout.** The default is the role's `FrameCamera.capture_timeout` (30 s),
    unless the caller passes one. `pgs-scan` `dev` allowed a rig capture 2 s.

    - Each `GetNextImage()` waits for whatever time is left (`EVENT_TIMEOUT_INFINITE` for
        `math.inf`).
    - Measured latencies are in [Hardware runs](#hardware-runs).
- **Streaming bandwidth.** Every free-running camera sends its full frame rate over USB
    whether or not anyone captures.

    - `el-devices spinnaker` estimates the rate from frame IDs and device timestamps
        (frames per second times frame size). This assumes `GetFrameID()` counts every frame
        the camera sent, including the ones newest-only buffering discarded (assumed).
    - The rig runs agree with the estimate. One CM3-U3-50S5M reported ~35.7 frames/s and
        ~179 MB/s at Mono8 2448×2048 (5.0 MB per frame). That matches the model's ~35 fps
        maximum.
    - The estimates also matched the throughput limit: 190.8 MB/s uncapped against 190.912,
        and 80.4 capped against 80.384.
    - Comparing the estimate with SpinView's stream statistics (rig step 5) would settle
        the assumption.
- **USB topology on the rig checked** (verified 2026-10-16). All five cameras go through
    one Acroname USBHub3p, so they share one upstream USB 3 link of 5 Gbit/s. The link
    carried about 380-390 MB/s at most (verified 2026-10-19 and 2026-10-20). Five
    triggered cameras streamed 77.4 MB/s each.

    - **Four cameras uncapped saturate the link** (2026-10-19, Mono16). Each streamed
        9.5 frames/s, 95.4 MB/s, and two cameras had frames with missing trailers. A camera
        alone streams 190.8 MB/s.
    - **Capping each camera at 80 MB/s** (`throughput_limit` = 80, for example
        `el-devices spinnaker --throughput-limit 80`) removed the missing trailers. It also
        slowed each camera to 8.0 frames/s, adding about 90 ms per capture. The "all cameras
        per capture" median went from 158.5-166.9 ms to 249.3-249.4 ms.
    - **A camera that negotiates USB 2** (bad cable or port) streams far less: about
        40 MB/s and 4 frames/s in Mono16. It caps at 50.24 MB/s, and every all-camera
        capture waits for it (~499 ms). Forcing a hub port to USB 2 is no substitute for a
        throughput limit, for the same reason.
    - **Software trigger** (`trigger = "Software"`) moves data only on request. A capture
        should take about N × frame size / 400 MB/s plus the exposure. Measured with five
        cameras at Mono16 (2026-10-20): 129.4 ms at minimum exposure, against ~125 ms
        estimated and about 250 ms free-running.
- **Reading and writing one setting** (CM3-U3-50S5M, median of 20 for `exposure_time`,
    2026-11-05; `GenICamHardwareTests.test_time_to_read_and_write_one_setting`). `setting()`
    and `set_setting()` read only that setting's nodes. "Before" is the cost when they
    built every setting first:

    | Backend | `settings()` | `setting()` before → after | `set_setting()` before → after |
    |---|---|---|---|
    | Spinnaker (20305122) | 1.1 ms | 1.0 → 0.5 ms | 1.7 → 1.1 ms |
    | GenTL, Spinnaker's producer (20305122) | 0.9 ms | 0.9 → 0.4 ms | 1.6 → 1.1 ms |
    | Aravis (0135BAD4) | 33 ms | 31.8 → 3.9 ms | 36.4 → 7.2 ms |

    Spinnaker answers node reads without asking the camera each time (assumed, from these
    times). Aravis reads the camera.

- **Error codes.** The driver maps `SPINNAKER_ERR_TIMEOUT` (`-1011`) to `DeviceTimeout`.
    It maps `SPINNAKER_ERR_ACCESS_DENIED` (`-1005`) from `Init()` to `DeviceBusy`. The names
    and values are verified in PySpin 4.4.0.246.
- **Another program streaming from the camera** (macOS, SpinView, verified 2026-10-19 on
    20305113). `Init()` does **not** fail. The camera opens, and the first capture times
    out with `-1011` ("Failed waiting for EventData on NEW_BUFFER_DATA event").

    - The driver raises `DeviceTimeout`. If the camera hasn't sent a frame since it was
        opened, the message hints at another program.
    - When `-1005` occurs is **unknown**. Opening a camera that another process already has
        open with this driver would show it.

## Transport: the PySpin `System`

- **One `System` per process.** `PySpin.System.GetInstance()` returns a process-wide
    singleton, and `ReleaseInstance()` gives it back.

    - Whether PySpin reference-counts repeated `GetInstance()` calls is **unknown**.
        Calling `GetInstance()` twice, releasing once, then enumerating would settle it.
    - The driver never relies on it. `SpinnakerSystem` handles share one instance per
        PySpin module. The first handle to open takes it, and the last one to close releases
        it.
    - Each open camera holds its own handle.
- **Release needs everything else let go first** (assumed, from the PySpin examples and
    `pgs-scan`). Before `ReleaseInstance()`:

    - Call `Clear()` on every `CameraList` from `GetCameras()`.
    - Call `DeInit()` on every camera.
    - Drop every Python reference to a camera (`del cam`, including a leftover `for` loop
        variable).

    Otherwise `ReleaseInstance()` raises `SpinnakerException` (`-1004`, resource in use).
    The driver releases in that order, and it works on the CM3-U3-50S5M. The hardware test
    that opens, captures from and closes a camera three times, then enumerates again,
    passed (2026-10-19 and 2026-10-20).

- **Enumeration doesn't initialize cameras.** `SpinnakerSystem.discover()` reads the
    transport-layer identity nodes. It clears the list once, after visiting every camera.

## Protocol

### Acquisition

A camera acquires continuously from `open()` to `close()`, as in `pgs-scan` `dev`. This
is the fastest way to capture (verified on the CM3-U3-50S5M, 2026-10-16 to 2026-10-20).

1. `open()` runs `Init()`. It then sets:

    - `StreamBufferHandlingMode=NewestOnly` (on the stream node map)
    - `AcquisitionMode=Continuous`
    - `TriggerMode=Off`. A camera left in trigger mode, for example by SpinView, would
        never send a frame.

    Last, it calls `BeginAcquisition()`.

2. Each capture calls `GetNextImage()`. It rejects frames older than the request (see
    [Timestamps](#timestamps)) and incomplete frames, and it releases every buffer.
3. `close()` calls `EndAcquisition()`, then `DeInit()`.

With `NewestOnly`, the first frame a capture gets is often one exposed before the
request. Rejecting stale frames is the main mechanism, not a safeguard.

The cost of free-running is USB bandwidth while several cameras stream at once (see
[USB topology](#timing)).

`PixelFormat` is read-only while acquiring (assumed, standard GenICam behavior). Setting
`pixel_format` therefore ends acquisition, changes the format, and begins again.

#### Software trigger (opt-in)

The `trigger` setting switches a camera to software triggering, so nothing streams
between captures. Free-running stays the default.

With five CM3-U3-50S5M on one link (2026-10-20, Mono16):

- Each capture of all five took a median 129 ms at minimum exposure.
- It took 147 ms when capped at 80 MB/s.
- Free-running took about 250 ms.
- There were no stale frames and no missing trailers.
- Exposure began 2-10 ms after the request.

Which mode to use depends on why a rig pulls frames:

- **Capture on a multi-camera rig:** use software triggering.
- **Preview or video:** keep free-running, because you want a stream of frames.
- **A camera alone on its link:** triggering gains little.

These measurements were all in Mono16 (10 MB frames). At Mono8, frames are half the
size. Five cameras may then fit on the link free-running, and the gap may narrow.
Measure again before choosing a mode for another pixel format.

- **Switching.** `trigger = "Software"` ends acquisition and sets `TriggerMode=Off`. It
    then sets `TriggerSelector=FrameStart` (if it isn't already) and
    `TriggerSource=Software`, then `TriggerMode=On`, and begins acquisition again.

    - This follows Spinnaker's Trigger example. `TriggerSource` is only writable while the
        mode is Off.
    - `"Off"` sets `TriggerMode=Off`. `open()` always starts free-running.
    - Node names and enum entries were checked against PySpin 4.4.0.246 by introspection
        (2026-10-19), and on the CM3-U3-50S5M (2026-10-20).
- **Each capture** follows these steps:

    1. It releases any frames already waiting in the buffer, with
        `GetNextImage(EVENT_TIMEOUT_NONE)` until it times out.
    2. It executes `TriggerSoftware`.
    3. It takes the next frame.

    An empty buffer raises `-1011` at once. Verified on the CM3-U3-50S5M 20305122,
    2026-10-20: discarding, firing and the start of exposure together took 2.2-3.2 ms per
    capture.

- **Stale frames.** A frame whose exposure began more than 1 ms before the trigger counts
    as stale (`_TRIGGER_TOLERANCE_S`, room for offset error). An example is a frame from an
    earlier capture that timed out. So no frame that began more than 1 ms before the
    trigger is returned. After
    a stale or incomplete frame, the driver fires again.
- **`not_before` is still honoured.** The trigger fires after any wait for it. A trigger
    already fired counts if it was no more than the same 1 ms before `not_before`.
- **Why the tolerance exists.** On Windows, Python 3.12's `time.time()` and
    `datetime.now()` tick every 15.6 ms.

    - A `not_before` taken just before a trigger often reads the same tick. The rounding
        of `datetime` to the microsecond can put it after the trigger.
    - Without the tolerance, every such capture fired a second trigger (seen in CI,
        2026-10-21).
    - The driver itself now reads host time from `perf_counter`, lined up with the wall
        clock at one of its ticks (`host_time()` in the GenICam core). The coarse clock had
        also thrown the latched timestamp offset off by up to 8 ms (usb3-vision.md, Hardware
        runs, Windows).
    - A caller's `not_before` from `datetime.now()` is still up to 15.6 ms early there.
- **Priming.** On the CM3-U3-50S5M (20305113 and 20305122, 2026-10-20), the first
    capture after switching to `"Software"` got no frame in three hardware-test runs in a
    row. Meanwhile 500 captures per camera from `el-devices spinnaker` missed none.

    - Whenever acquisition starts in trigger mode, the driver fires until the camera
        answers and throws that frame away. That happens on the switch itself, and on a
        pause for `pixel_format` or `throughput_limit`. Each time, it waits the exposure plus
        1 s (`_PRIME_WAIT_S`).
    - If no trigger is answered within `capture_timeout`, the setting write raises
        `DeviceTimeout`.
    - With priming, the hardware test passed (20305122, 2026-10-20). The switch took
        0.181 s with a 57 ms turnaround. All 20 captures began 2.2-3.2 ms after the request,
        with no re-fire. A missed priming trigger would have added a second, so the camera
        answered the first.
    - Why the first capture missed without priming is **unknown**. "Not ready right after
        acquisition starts" doesn't fit, since the priming trigger fires just as soon. It
        matters only if priming stops working.
- **Missed triggers.** The driver times the answered trigger's turnaround (fire to
    frame).

    - A capture waits the exposure plus three turnarounds (`_RETRIGGER_TURNAROUNDS`) for
        its frame. Then it fires again, until its timeout runs out. The metadata counts these
        as `retriggers`.
    - If the first trigger's frame arrives late after all, the next capture discards it.
    - The wait isn't taken from `AcquisitionResultingFrameRate`. The CM3-U3-50S5M doesn't
        have it readable, free-running or triggered (2026-10-20).
- **Several cameras.** `camera.trigger()` fires now, and the next capture collects that
    frame. A caller can fire every camera before collecting, as `el-devices spinnaker
    --trigger software` does. If that trigger is older than the capture's `not_before`, the
    capture fires again.
- **Trigger options.** `TriggerActivation` only applies to hardware lines. `TriggerOverlap`
    is left as the camera has it. With overlap Off, a trigger during readout is ignored. A
    capture waits for its frame before the next one fires, so this only matters after a
    retry.
- **Timestamps.** With the start-of-exposure timestamp ([Timestamps](#timestamps)), a
    triggered frame's `timestamp` is after the trigger by the camera's trigger latency.

### Settings

The table under [Differences from PySpin and SpinView](#differences-from-pyspin-and-spinview)
lists every setting, its node and its unit. A setting is listed only if the camera has a
readable node.

#### Throughput limit

`throughput_limit` caps the bandwidth the camera streams over USB, so several cameras
can share one link (see [USB topology](#timing)). In SDK 4.4.0 the node is a
`GenApi::IInteger`. Spinnaker's `Camera.h` describes it as "Limits the maximum
bandwidth(in bps) of the data that will be streamed out by the device".

- **Units.** The setting is in MB/s, where MB is 10^6 bytes, as in the reports from
    `el-devices spinnaker`.

    - The node counts **bytes** per second, although the header says "bps".
    - Verified on the CM3-U3-50S5M, 2026-10-19: capped at 80.384 MB/s, each camera
        streamed 8.0 frames/s of 10 MB Mono16 frames, 80.4 MB/s. Bits would give an eighth.
- **Range and rounding.** `minimum`, `maximum` and `step` come from the node's
    `GetMin()`, `GetMax()` and `GetInc()`.

    - A written value goes to the nearest `minimum + k * step`, clamped to the range. Half
        a step rounds to the even `k`, as Python's `round()` does.
    - GenICam integer nodes refuse values off their increment, so the driver rounds them
        itself.
    - `setting.nearest()` gives the value that will be kept.
- **The camera keeps it.** A limit set in one session is still set when the camera is
    next opened.

    - Verified on the CM3-U3-50S5M, 2026-10-20: runs without `--throughput-limit` after
        one with it reported 80.384 MB/s.
    - That a power cycle clears it is assumed.
    - `open()` doesn't reset it, unless it has to change the pixel format (see the next
        point). Set the limit explicitly whenever it matters.
- **A pixel format change resets it** to the new format's maximum. Verified on the
    CM3-U3-50S5M through Aravis, 2026-10-29: 80.384 became 180.864 on Mono16 to Mono8.

    - Writing the current format, exposure or gain leaves it alone.
    - Set the limit after `pixel_format`.
    - For what share to give each camera on a shared link, see
        [usb3-vision.md](usb3-vision.md#sharing-a-usb-link).
- **Limit mode.** SDK 4.4.0 also has `DeviceLinkThroughputLimitMode` (Off/On), which
    "Controls if the DeviceLinkThroughputLimit is active".

    - On a camera that has it, the setting reads `None` while the mode is Off. Writing a
        value turns the mode On first.
    - Whether the CM3-U3-50S5M has the mode node, and whether the limit node is read-only
        while it is Off, is **unknown**. SpinView's node tree would show both.
    - Turning the mode back off isn't exposed. To remove the cap, set the maximum.
- **While acquiring.** The driver writes the limit straight away if the node is
    writable. Otherwise it pauses acquisition around the write, as for `pixel_format`.

    - On the CM3-U3-50S5M the write succeeds while acquiring (hardware test, 2026-10-19
        and 2026-10-20). Which path it took wasn't logged.
- **Ranges on the CM3-U3-50S5M** (firmware 1.12.3.00, verified 2026-10-19): 10.048 to
    190.912 MB/s in steps of 10.048 on a USB 3 link. On a USB 2 link the maximum drops to
    50.24 MB/s.

    - Other models are unknown.
    - If a camera lacks the node, the setting isn't listed, and `el-devices spinnaker
        --throughput-limit` fails naming the camera.

The `frame_rate` setting exists on the CM3s only (see the
[settings table](#setting-names-and-units)); other FLIR models set their own rate
([Not exposed](#not-exposed)). The CM3-U3-50S5M has `AcquisitionFrameRateAuto` (`Off`, `Continuous`) and
`AcquisitionFrameRate`, writable while that is `Off`. Preview holds the rate with them
([usb3-vision.md](usb3-vision.md#preview)).

#### Exposure limits

Measured on the CM3-U3-50S5M (verified 2026-10-19 and, through Aravis with the exposure
checked by signal, 2026-11-23). The CM3-U3-31S4C agrees except where noted.

- **The frame rate limits the maximum exposure** when free-running. The format, the
    geometry and `throughput_limit` set the rate. The camera keeps whatever
    `ExposureTime`'s range allows, and the signal agrees with the node within 0.5 %:

    | State | 50S5M, Mono16 | 31S4C, Mono16 | 31S4C, RGB8 |
    |---|---|---|---|
    | Free, rate automatic, max limit | 52.27 ms at 19.0 Hz | 32.01 ms at 31.0 Hz | 47.27 ms at 21.0 Hz |
    | Free, rate automatic, 80 MB/s | 124.03 ms at 8.0 Hz | 76.28 ms at 13.0 Hz | 124.13 ms at 8.0 Hz |
    | Free, `AcquisitionFrameRateAuto` `Off`, 10 Hz | 99.72 ms | 99.73 ms | 99.67 ms |
    | Free, `Off` and `AcquisitionFrameRateEnabled` false | 32 s, frames as long as the exposure | 32 s | 32 s |
    | Software trigger, any rate mode or limit | 32 s | 32 s | 32 s |

- **The 31S4C flattens near the top.** In `Mono16` at 0 dB, from 12.5 to 500 ms:

    - Four times the exposure read 4.02-4.09 times the signal up to about 80 % of full
        scale.
    - It read 3.28-3.80 times between 80 and 90 %.
    - Compare levels below 75 % (2026-12-08, `01267ABD`).
- **Under trigger, the rate nodes go away.**

    - `AcquisitionFrameRate` and `AcquisitionFrameRateEnabled` become unavailable.
    - `AcquisitionFrameRateAuto` reads `Off`.
    - `SensorShutterMode` goes from `Rolling` to `Global`.
    - Back at `"Off"`, the camera brings back the rate mode it had.
- **Writes that shrink the frame silently cut a longer exposure** when the rate is
    automatic. On the 50S5M:

    - Mono8 cut 40 ms to 27.87 ms (35.66 Hz).
    - Half the height cut it to 25.36 ms.
    - Vertical decimation cut it to 14.11 ms.

    The node reads the cut value, so the camera doesn't restore it when the frame grows
    back. With the rate held or disabled, 40 ms was kept through every geometry.

- **No range is stale.** Each write moved every dependent range at once. A restart
    after it moved nothing.
- **The driver holds the exposure and `frame_rate`** on the CM3s (cm3-exposure_20261120;
    [exposure.md](../cameras/exposure.md)).

    - Verified through Aravis on five CM3-U3-50S5Ms by the timing contract and a hands-on
        preview check (2026-11-24 to 2026-12-03).
    - Verified on the 31S4C by the timing contract in `Mono16` and `RGB8` (2026-12-08,
        [#53](https://github.com/educelab/educelab-devices/issues/53)).
- **How the driver sets the rate.** It turns `AcquisitionFrameRateAuto` `Off` and sets
    `AcquisitionFrameRate` itself.

    - For `frame_rate = AUTO`, it sets the fastest rate the exposure allows. It measures
        the gap between the period and the longest exposure. It never writes a faster rate
        first, because that would cut the exposure.
    - For an exposure longer than the slowest rate (1 Hz) allows, it sets
        `AcquisitionFrameRateEnabled` false.
    - Switched off from `Continuous`, `Enabled` false lifts the ceiling to 32 s. From
        `Off`, the held rate's ceiling stays until a pixel format write (2026-11-24). So the
        driver always switches it off from `Continuous`.
    - Auto is read-only while `Enabled` is false.
- **Writes that can move the period** are pixel format, throughput limit and trigger.
    After each, the driver reads the exposure back. If the camera would cut it, the driver
    undoes the write and raises `CommandRejected`.

    - A lower `throughput_limit` still lowers the fastest rate. Re-read `exposure_time`
        and `frame_rate` after changing it.
- **The camera's auto exposure stops at its `ExposureTime` maximum.** Reported from
    pgs-scan (2026-12-04): five 50S5Ms on one USB 3 link through Aravis on Linux (arm64),
    Mono16, gain 0 dB with `GainAuto` `Off`, `ExposureAuto` `Continuous`, a dim room, 30
    frames a run.

    - With the rate automatic, as the driver then left it under auto exposure, auto
        exposure settled at 124.03 ms free-running at 80 MB/s, one period. In a decimated
        preview (`min_size=512`) it settled at 14.11 ms. It did so from 2 ms and from 30 ms
        alike.
    - The signal followed the exposure (about 7x from 2 ms to 14.11 ms), so the camera
        integrates what it reports.
- **With the rate off, auto exposure's ceiling goes as line width over the limit**
    (0135BAD4, same rig and scene). `AutoExposureTimeUpperLimit` always equals
    `ExposureTime`'s maximum and moves with it. Free-running at 80 MB/s, auto exposure
    went straight to 487.76 ms and held there for 40 frames, about 2.05 frames/s:

    | Image | Limit | Maximum, rate off | Maximum, rate on |
    |---|---|---|---|
    | 2448 × 2048 | 10.05 MB/s | 3904.1 ms | |
    | 2448 × 2048 | 40.19 MB/s | 975.86 ms | 248.14 ms |
    | 2448 × 2048 | 80.38 MB/s | 487.76 ms | 124.03 ms |
    | 2448 × 2048 | 180.86 MB/s | 216.89 ms | 55.15 ms |
    | 2×2 decimation | 40.45 MB/s | 475.10 ms | |
    | 2×2 decimation | 80.90 MB/s | 237.55 ms | 30.67 ms |
    | 2×2 decimation | 176.96 MB/s | 109.28 ms | |

    Maximum × limit, in MB/s × s:

    - 39.2 at 2448 wide, at every limit.
    - 38.5 at 2448 × 1024 and 37.1 at 2448 × 512.
    - 20.2 at 1224 × 2048 and 19.5 at 1224 × 1024.
    - 19.2-19.3 at 2×2.

    So it follows the line width, not the rows or decimation as such. It runs up to 5 %
    lower in short images. It fits a ceiling of about 8,000 line times, with the limit
    setting the time per line (unverified). With a manual exposure the limit caps nothing:
    the maximum with the rate off was 31.97-31.99 s at 40, 80 and 181 MB/s.

- **Writes to the image size move the limit by themselves, unpredictably.**

    - With the rate off, `DecimationVertical=2` took `DeviceLinkThroughputLimit` from
        80.38 to its maximum, 176.96 MB/s, one day. The next day it went to 37.92 from both
        80.38 and 180.86 (in one raw process it left 80.38 alone). With the rate on, it went
        to 40.45.
    - Raw `Width`/`Height` writes took it to between 116.29 and 199.71 MB/s.
    - Going back to the whole image brought back 80.38.
    - The limit's range and step follow the image: 10.048-190.912 MB/s in steps of 10.048
        for the whole image; 2.528-176.96 in 2.528 at 2×2; 5.056-121.344 in 5.056 at
        1232 × 2048; and 2.56-117.76 in 2.56 at 1232 × 1026.
- **A limit written off its step leaves the exposure ceiling where it was.**

    - A raw write of 180,860,000 B/s was stored as 180,856,000. `ExposureTime`'s maximum,
        and auto exposure with it, stayed at 487.76 ms for 10 frames, paused or streaming,
        with Aravis's register cache off.
    - Written on the step (180,864,000), the ceiling moved at once, as read through the
        driver and raw (2026-12-04).
    - The driver always writes on the step of the current image.
- **What the driver does under auto exposure** (`frame_rate = AUTO`):

    - The rate is off, switched off from `Continuous`, so the period follows the camera's
        choice.
    - After every write to the image size (open, preview, stop), it lowers the limit back
        to the one set if the camera raised it. `open()` can only hold what it found, so a
        limit another process left raised stays raised.
    - In preview under auto exposure, it sets the limit to the one set × the preview's
        width ÷ the capture's, on the step below. It raises the limit if the camera chose
        lower. Auto exposure then reaches as far as in a capture: about half at 2×2.
    - Turning auto exposure off leaves the rate off for an exposure longer than the fastest
        rate's period. Switching it on would run that rate for a moment and cut the exposure.
- **The minimum exposure depends on the pixel format.** One run read 13.35 µs in the
    format the camera was left in. In Mono16 it was reported from about 25 µs to 0.126 ms
    (minimum-exposure runs set 0.126 ms, 0.119 ms, and 0.0595 ms). `el-devices spinnaker
    --exposure min` sets each camera's minimum for the chosen pixel format.

### Pixel formats

These are the formats the driver shapes, as the CM3-U3-31S4C offers them. Verified
2026-11-19 on all three backends, which agreed to the digit (60 frames at 2 ms
exposure). Each format has its own `throughput_limit` maximum (the "Max MB/s" column), and the
"frames/s" column is the whole image's frame rate at that maximum.

| Format | Frame array | `bit_depth`, `full_scale` | Max MB/s | frames/s |
|---|---|---|---|---|
| `Mono8` | `(H, W)` `uint8` | 8, 255 | 117.216 | 36.6 |
| `Mono12Packed`, `Mono12p` | `(H, W)` `uint16`, unpacked | 12, 4094 | 175.232 | 36.6 |
| `Mono16` | `(H, W)` `uint16` | 16, 65504 | 195.424 | 31.0 |
| `BayerRG8` | `(H, W)` `uint8` | 8, 255 | 177.408 | 55.6 |
| `BayerRG16` | `(H, W)` `uint16` | 16, 65535 | 195.424 | 31.0 |
| `YCbCr422_8_CbYCrY` | `(H, W, 2)` `uint8` | 8, 255 | 195.424 | 31.0 |
| `YCbCr8_CbYCr` | `(H, W, 3)` `uint8` | 8, 255 | 198.24 | 21.0 |
| `RGB8` | `(H, W, 3)` `uint8` | 8, 255 | 198.24 | 21.0 |

- **Open keeps the camera's format** if the driver shapes it. The 31S4C opens in
    `BayerRG8`. The driver replaces only a format it can't shape: `RGB8` if offered, else
    the first it shapes.
- **The processed mono formats stop at 36.6 frames/s,** below what their link maximum
    would carry. `BayerRG8` runs at 55.6. The reference explains why:

    - A raw (Bayer) format bypasses the camera's FPGA color core, "but allows for faster
        frame rates".
    - Mono on a color camera goes through the core ([Chameleon3 Technical
        Reference](#sources), Pixel Formats).
    - The sensor's 55 frames/s is the spec.
- **12-bit packed formats** unpack to `uint16` with the bits in the low end. Two pixels
    share three bytes, laid out two ways:

    - `Mono12Packed` (GigE Vision's): each pixel's high 8 bits in bytes 0 and 2, both low
        nibbles in byte 1, pixel 0's in its low half.
    - `Mono12p` (the PFNC's): LSB first, pixel 0 in byte 0 and byte 1's low nibble.

    Both layouts were checked against `Mono16 >> 4` of the same static scene. Correlation
    was 0.997-0.999 on every backend, differing by about the frame-to-frame noise. The other
    layout correlates about 0.55. Saturated pixels read 4094.

    The 12-bit packed Bayer formats (`Bayer{RG,GB,GR,BG}12Packed` and `...12p`) go through
    the same unpackers. No camera checked offers them.

- **`Mono16` is the 12-bit image times 16.** Every Chameleon3 but the 13Y3 has a 12-bit
    ADC. A deeper format gets its value left-aligned with the low bits padded
    ([Chameleon3 Technical Reference](#sources), ADC and Pixel Formats). Measured to match:

    - The low 4 bits are always 0.
    - Saturated pixels read 65504 (4094 × 16), one step below the 65520 the reference
        gives as the top.
    - `Mono16 >> 4` matches `Mono12p` and `Mono12Packed` of the same scene to within
        frame-to-frame noise.

    So `Mono16` carries nothing more, yet costs more: 31.0 frames/s at 195.3 MB/s against
    36.6 at 172.9. Prefer a 12-bit format unless something downstream needs 16-bit words.
    The same holds on the 50S5M.

- **`BayerRG16` isn't padded as the reference says.** It reaches 65535 with odd values,
    so it keeps `full_scale` 65535. Why is **unknown**. The white balance gain applies to
    Bayer output (see [Color](#color)), so it may be applied after the ADC.
- **YCbCr frames keep the camera's bytes.**

    - `YCbCr8_CbYCr` is Cb, Y, Cr per pixel (like GStreamer's `IYU2`).
    - `YCbCr422_8_CbYCrY` is Cb Y Cr Y over each pixel pair (FFmpeg's `uyvy422`, OpenCV's
        `UYVY`). Channel 1 is Y, and channel 0 alternates Cb and Cr.
    - Both are BT.601 with Y from 16 to 235 (limited range). Converted that way they match
        `RGB8` (slope 1.00, offset under 1 count). Full-range equations are 1.165 times off.
    - OpenCV's `COLOR_YUV2RGB_UYVY` converts `YCbCr422_8_CbYCrY` correctly.
- **`YCbCr411_8_CbYYCrYY`** (6 bytes per 4 pixels) isn't offered, because it has no
    per-pixel shape ([#43](https://github.com/educelab/educelab-devices/issues/43)).
- **Buffers carry older codes for YCbCr.**

    - PySpin's `GetPixelFormatName()` gives `YUV411_8`, `YUV422Packed` and `YUV444Packed`.
    - Every backend reports the PFNC codes of `YUV411_8_UYYVYY` (0x020C001E),
        `YUV422_8_UYVY` (0x0210001F) and `YUV8_UYV` (0x02180020), not the `YCbCr` ones
        (0x020C003C, 0x02100043, 0x0218003A).
    - The layouts are the same, so the driver maps both families to the SFNC names. The
        Spinnaker backend reads a buffer's format from `GetTLPixelFormat()`.
- **`GetNDArray()` refuses** `Mono12Packed`, `Mono12p` and both YCbCr 4:2:x formats with
    `-1003` ("The current pixel format is not supported"). The driver shapes those from
    `GetData()`, the bytes as sent. It keeps `GetNDArray()` for the rest.
- **Changing format** takes 0.13 s. The first fresh frame comes 0.18-0.24 s after asking,
    on every backend. It resets `throughput_limit` to the new format's maximum, as on the
    50S5M ([Settings](#settings)).

### Color

On the CM3-U3-31S4C (firmware 1.12.3.00), 2026-11-19, unless noted.

**The mosaic.** `PixelColorFilter` reads `BayerRG` in every pixel format, Mono included.

- The driver reports it as `GenICamCamera.color_filter`, whatever the format.

    - If the camera has no such node, or its node names no mosaic in the format it opens
        in, the value comes from the name of a Bayer format the camera offers.
    - It is `None` on a mono sensor.
- A frame's `color_filter` is a hint for demosaicing, like `full_scale` for levels. It
    holds the mosaic in a Bayer format and `None` in every other format, including Mono,
    RGB and YCbCr.
- `OffsetX` and `OffsetY` step by 2, so a region of interest keeps the mosaic. A preview
    that decimates, or crops and strides on the host, may not keep it. The driver doesn't
    align those to the mosaic.
- For color, preview in `RGB8` or a YCbCr format
    ([preview.md](../cameras/preview.md#color-cameras-preview-in-rgb8-or-ycbcr)).

**White balance.**

- **Nodes:** `BalanceWhiteAuto` and `BalanceRatio`.

    - `BalanceWhiteAuto` offers `Off`, `Once` and `Continuous`, and opens at `Continuous`.
    - `BalanceRatio` sits behind `BalanceRatioSelector`. The selector lists `Red`, `Green`
        and `Blue`, but `Green` is unavailable.
    - `BalanceRatio` runs from 0.25 to 4, with no increment or unit. It is writable only
        while `BalanceWhiteAuto` is `Off`.
    - `Once` also holds it read-only. After 10 frames of a dark scene, `Once` hadn't gone
        back to `Off`. The reference says it runs a finite number of iterations and stops
        ([Chameleon3 Technical Reference](#sources), White Balance).
    - Writes work while acquiring.
    - Every white balance node is unavailable in the Mono formats.
- **Settings:** `BalanceWhiteAuto` (`Off` or `Continuous`; `Once` is left out),
    `balance_ratio_red` and `balance_ratio_blue`.

    - Each ratio read or write sets the selector and puts it back, even if the access
        fails.
    - The settings appear and disappear with `pixel_format`.
- **The ratios are relative to green,** and the camera keeps its smallest channel gain at

    1. A ratio above 1 raises its channel. A ratio below 1 raises the other two instead.
    - With exposure and gain fixed in `BayerRG16`, red at 2 and 4 gave ×2.01 and ×4.09 of
        red's signal. Blue gave ×2.02 and ×4.07.
    - Red at 0.5 left red alone and doubled green (×2.04) and blue. Red at 0.25 gave green
        ×4.08.
    - The ratios apply to Bayer and processed formats alike.
- **They scale the signal above the black level.** Raw frames carry a pedestal from
    `BlackLevel`, 5.859 % of full scale: 3840 in 16 bits, 15 in 8. A near-dark frame reads
    it.

    - The processed formats keep it (`RGB8`'s darkest pixel read 22).
    - The black level isn't exposed
        ([#42](https://github.com/educelab/educelab-devices/issues/42)).
- **Frame metadata** records `BalanceWhiteAuto` and both ratios. Captures record them;
    preview frames skip them.

    - Reading a ratio takes about 1.2 ms. Recording took 4.9 ms per capture through
        Spinnaker and GenTL, and 6.8 ms through Aravis.
    - While auto is `Off`, only the driver's own writes move the ratios. It keeps them and
        records in 0.8 and 1.2 ms. Under `Continuous` it reads them for every frame.

**On-camera processing.** The processed formats (`RGB8`, YCbCr and the Mono formats) can
be sharpened, saturated, gamma-corrected, hue-shifted and passed through a LUT. Bayer
output never is. The reference lists these for the 31S4C and says raw formats are "untouched by any on
board processing" ([Chameleon3 Technical Reference](#sources)). The camera has no color matrix.

As found, everything was at identity except sharpening:

- `SaturationEnabled` on at 100.
- `GammaEnabled` and `HueEnabled` off.
- `LUTEnable` off, and defect correction off.
- `SharpnessEnabled` on with `SharpnessAuto=Continuous`, which chose 880-1109.

The findings:

- **At identity, `RGB8` is a bilinear demosaic of the raw frame.** It matches OpenCV's
    `cv2.cvtColor(bayer, cv2.COLOR_BayerBG2RGB)` of the `BayerRG8` frame per channel, with
    slope 1.001, offset about 0, and a residual of 1-2 counts, about the noise. The scene
    was static, with fixed exposure, gain and white balance, and 8 frames averaged.

    - OpenCV names a pattern by its second row, so the camera's `BayerRG` is OpenCV's
        `BayerBG`. The other three codes fit worse.
- **Away from identity it isn't.** Each control was taken from identity in turn, and
    `RGB8` compared against the same demosaic (mean difference 1.47 counts at identity):

    - `Saturation` 200 doubled chroma (camera ÷ host 1.94), and 0 gave grey (0.004).
        `SaturationEnabled` off is the same as 100.
    - `Gamma` 0.5: mean difference 39.8 counts. `Gamma` is writable only while
        `GammaEnabled` is on, and 1.0 changes nothing.
    - `Hue` 30: colors rotated (2.06). `Hue` is writable only while `HueEnabled` is on.
    - `Sharpness` 4095 with `SharpnessAuto=Off` doubled the residual (2.83). `Sharpness` 0
        or `SharpnessEnabled` off was within the noise of auto, so auto sharpening is mild.
    - Turning `SaturationEnabled` off and back on once left `Saturation` at 85.94 (raw 880
        of 1024), not the 100 it had.

        - A repeat on 2026-12-08 changed it once in 27 toggles: through GenTL, the third
            toggle at the as-found `Sharpness` left 125.
        - Through Aravis and Spinnaker, every toggle left 100.
    - `Mono8` isn't sharpened like `Mono16`. Against a `Mono8` frame, `Mono16` with
        sharpening off came closer than with it on (sharpness index 0.0324 against 0.0365 on
        the 50S5M, Mono8 0.0328).
- **The driver opens a camera as found.** It offers these as settings under their node
    names: the switches, `Gamma`, `SharpnessAuto`, `Sharpness`, `Hue`, `Saturation`,
    `LUTEnable` and `pgrDefectPixelCorrectionEnable`.

    - Frames record each switch, and each value while its switch is on.
    - The driver reads the processing on the first capture after a setting write. It reads
        `Sharpness` on every capture while `SharpnessAuto` is choosing it.
    - A camera left processed by another program (for example SpinView) sends processed
        `RGB8` and YCbCr. Raw Bayer is the only output it can't change.
- **Which format offers which node** (31S4C and 50S5M, firmware 1.12.3.00, through
    Aravis, 2026-12-08):

    - Bayer formats offer only defect correction.
    - `Hue` and `Saturation` exist only in `RGB8` and YCbCr.
    - The 50S5M's `Mono8` has no gamma or sharpening nodes, and it has no LUT in any
        format. The 31S4C's `LUTEnable` is in `Mono8`, `RGB8` and YCbCr.
- **Each value is writable only while its switch allows it:**

    - `Gamma` needs `GammaEnabled` on, `Hue` needs `HueEnabled`, and `Saturation` needs
        `SaturationEnabled`.
    - `Sharpness` needs `SharpnessEnabled` on and `SharpnessAuto` `Off`.
    - `pgrDefectPixelCorrectionTestMode` exists only while
        `pgrDefectPixelCorrectionEnable` is on. `pgrDefectPixelCorrectionType` is read-only
        and set by the camera.
    - `SaturationAuto` and `HueAuto` offer only `Off`.
- **A pixel format change usually resets none of them.** With `SharpnessAuto`
    `Continuous`, the camera picks `Sharpness` again after each change.

    - One exception wasn't isolated. With every processing node written away from its
        value, a trip `RGB8` → `Mono8` → `RGB8` on the 31S4C turned `GammaEnabled` off
        through Spinnaker and GenTL.
    - Through Aravis, and with gamma alone written, it stayed on.
    - Reading a processing node takes about 0.5 ms through Aravis (79 reads took 36-40 ms in total).
- **Don't write their raw registers** (`SharpnessCtrl_Reg`, `HueCtrl_Reg`,
    `PixelDefectCtrl_Reg` and the like).

    - In Bayer formats the camera reports the sharpening enable bit as off. Writing that
        value back turned sharpening off in every format, along with `SharpnessAuto`.
    - A value write while a feature is off is accepted and ignored.
    - Writing `PixelDefectCtrl_Reg` switched the correction type from `FPGACorrection` to
        `SensorCorrection`, with a 126-entry defect table instead of 13.
    - `UserSetLoad` of `Default` put sharpening, hue and saturation back, but not defect
        correction. Writing its register back with acquisition stopped did.
    - Each camera powers on from `Default`.

### Black level

The CM3s add a pedestal set by `BlackLevel`, whose XML unit is `%`. The percentage is of
the output format's own full range. With the lens capped, the dark median was
BlackLevel / 100 × 2^bits on the 31S4C and the 50S5M, in every format. At the opening
5.859 % that is 15 in 8-bit, 240 in 12-bit and 3840 in 16-bit (the 16-bit formats carry
12-bit codes × 16).

- **Range:** 0 to 12.48 % (0-511 12-bit codes), in steps of one code (1/4096). 8-bit
    formats truncate: 9.35 % (383 codes) reads 23.
- **Processed formats:** `RGB8` and Bayer read the same as `Mono8`. YCbCr luma reads
    16 + BlackLevel / 100 × 219 (29 at 5.859 %).
- **Up to about 16 dB it doesn't follow gain. Above that it rises.** At the shortest
    exposure in `Mono16`, the dark median was:

    - 3840 from 0 to 16 dB.
    - 3856-3904 at 24 dB.
    - 3920-4112 at 40 dB.
    - 3984-4544 at 48 dB.

    These values vary between runs and units. `Mono12p` moved the same way in 12-bit codes
    (240 to 281 at 48 dB). `Mono8` stayed at 14-16.

- **At 0 dB it doesn't follow exposure:** 3808-3872 from 100 ms to 3 s.
- **At high gain and long exposure, the clamp makes it unpredictable.**
    `BlackLevelClampingEnable` is on as found.

    - With it on, the dark level climbs with exposure. Then it drops by 5,700-8,000
        `Mono16` counts between consecutive frames at the same settings, and climbs again.
    - The 31S4C dropped after 1.5-2 s at 48 dB and 2-3 s at 24 dB. The 50S5M dropped
        after 1-1.5 s at both.
    - With the clamp off, the dark level rose steadily with exposure, about 4,800 counts a
        second at 48 dB.
- **At the shortest exposure the clamp matters only at high gain.**

    - At 48 dB, clamp off gave 3184 and 2864 against 4096 and 4544 on (at 5.859 %). It gave
        432 and 272 against 976 and 784 (at 0 %).
    - At 0 dB clamp on and off read the same.
    - Aravis writes `BlackLevelClampingEnable` while acquiring. Through Spinnaker the
        probe found no writable node.
- **Binning doesn't sum it.** 2 × 2 binned, the dark median was 8128-8144 against 8176
    unbinned, at 12.48 %.
- **`BlackLevelAuto` offers only `Off`.**
- **At 0 % frames clip at 0,** apart from about one 12-bit code of the sensor's own
    offset (Mono16 median 16 on the 50S5M, 0 on the 31S4C).
- **Nothing else reports it.** Chunk `BlackLevel` equals the node on every frame, and the
    raw `BlackLevelCtrl_Reg` holds the same codes. Room-light frames at the shortest
    exposure show no masked rows or columns.

**The driver** reports the pedestal as frame metadata `black_level`, for the 50S5M and
the 31S4C only. It applies the percentage rule above to the frame's `BlackLevel` chunk
(source `"chunk"`). Where the frame has no chunk, it uses the `BlackLevel` node
(`"node"`). It reports `None` while gamma or a LUT is on. It doesn't model the rise with
gain or the clamp.

Verified 2026-12-08 (`19299005`, `20298452`, with lens caps, at 44-46 °C; probe
`camera-processing_20261207`). At 12.48 % the dark median was 8176 on both.

### Chunk data

The CM3s send chunks for `CRC`, `FrameCounter`, `OffsetX`/`OffsetY`, `Width`/`Height`,
`ExposureTime`, `Gain`, `BlackLevel`, `PixelFormat`, `DynamicPixelRangeMin`/`Max` and
`Timestamp`.

- **Through PySpin,** `image.GetChunkData()` reads them.
- **Writing `ChunkModeActive`** needs acquisition stopped, because the node is read-only
    while acquiring. Through Aravis it writes while acquiring (see
    [usb3-vision.md](usb3-vision.md#chunk-data)).
- **It outlives a close.** Turned on, closed and reopened, `ChunkModeActive` was still on.
- **Cost:** `ExposureTime`, `Gain`, `BlackLevel` and `Timestamp` add 60 bytes to a frame,
    with no measurable change in frame rate.
- **The chunk `Timestamp`** equals `image.GetTimeStamp()`.
- **[#56](https://github.com/educelab/educelab-devices/issues/56):** after an exposure increase from 2 to 200 ms, the first frame's metadata gave
    the new exposure and its chunk the old one, in 4-5 of 12 trials. Those frames had been
    exposed 0.23-0.28 s before the write. A frame that began after the write was never
    misdated, and decreases never were.
- **What the driver does:** opening turns chunk mode on with those four chunks, before
    acquisition starts, and leaves the other chunks as found. It doesn't turn chunk mode
    off at close. Frames take their exposure, gain and black level from the chunks, and
    fall back to the nodes for a chunk that's missing.
- **A frame can begin after a write and integrate the old exposure.** Through Aravis on
    `0135BAD4` at 1 Hz, the exposure went from the minimum to 0.25 s. The next frame's
    chunk said the minimum, it began after the write, and it read black.

    - Dating that frame by the new exposure would put it before `not_before` only by
        luck.
    - Under `not_before` with a held exposure, the driver drops any frame whose chunk
        exposure differs from it by more than 1 % (2026-12-08).

Verified 2026-12-08.

### Timestamps

- **The camera's counter is not host time.** `image.GetTimeStamp()` counts nanoseconds
    on the camera's own counter, which starts at power-on (assumed, from `pgs-scan` and
    the multi_pyspin project). The rig is consistent with this: on 2026-10-20 the five cameras'
    counters had started within 13 s of each other, as if the hub powered them together.
- **Comparing a frame with host time** needs an offset, which the driver measures:

    1. Execute `TimestampLatch`.
    2. Read the latched value.
    3. Take host time minus the latched value.

    The driver uses the median of 20 samples (`TIMESTAMP_SAMPLES`). The count comes from
    `pgs-scan` `dev`, which took it from the multi_pyspin project. Host time is the midpoint of the
    latch call.

    - The offset is measured at `open()`, again after every 5 stale frames in a capture,
        and on `measure_timestamp_offset()`.
    - On the CM3-U3-50S5M, five measurements spread by 37-46 µs (hardware test, 2026-10-19
        and 2026-10-20).
- **The latched value's node name varies.** It is `Timestamp` on newer cameras and
    `TimestampLatchValue` on older ones.

    - The driver reads `Timestamp` and falls back to `TimestampLatchValue`.
        `el-devices spinnaker` prints which (`timestamp_node`).
    - The Chameleon3 CM3-U3-50S5M has `Timestamp` (verified on all five units, firmware
        1.12.3.00, 2026-10-16 to 2026-10-20). Other models are unknown.
- **The camera's image timestamp marks the end of exposure** (verified on the
    CM3-U3-50S5M 20305113, firmware 1.12.3.00, 2026-10-19; other models unknown). One
    camera, Mono16, uncapped at 19 frames/s: latency minus the raw timestamp's age was
    56.7 ms at 1 ms exposure and 57.4 ms at 45 ms. A timestamp at the start would have
    added the ~44 ms difference.
- **`Frame.timestamp` is the start of exposure.** It is the device timestamp plus the
    offset, minus the `ExposureTime` read at the start of the capture.

    - So `not_before` rejects any frame whose exposure began before it. That is what a rig
        wants after moving a stage or changing a light.
    - The raw end-of-exposure counter stays in the metadata as `device_timestamp_ns`.
    - Under auto exposure, the exposure read may differ slightly from the one the frame
        used.
    - Without a timestamp offset, the start is estimated as host time on arrival minus the
        exposure.

### Capturing a frame

`capture_frame(not_before=…, timeout=…)` is the `FrameCamera` role's call. `not_before`
is an aware `datetime`.

1. If `not_before` is in the future, the call waits until then. If it is further away
    than the timeout, the call raises `DeviceTimeout` at once.
2. It takes the next frame and checks it, as described below.

The checks:

1. **Incomplete** (`IsIncomplete()`): dropped, except status
    `SPINNAKER_IMAGE_STATUS_MISSING_TRAILER` (`IMAGE_MISSING_TRAILER` before 3.0). The
    driver accepts that status as complete and flags it as `missing_trailer` in the
    frame's metadata, as `pgs-scan` `dev` does.

    - Missing trailers appear when the USB link is saturated (up to 59 of 100 captures on
        one camera, 2026-10-19). They don't appear when every camera is capped at 80 MB/s.
    - **These frames are intact** (CM3-U3-50S5M, 2026-10-20: 192 frames from five
        cameras). They have no blank or torn rows, and the image matches a complete frame
        from the same camera.
    - Brightness tracked the scene. Four cameras dimmed together by up to 25% at captures
        92-96, a smooth gradient that went away by capture 97. The light changed, not the
        data.
2. **Stale** (offset-corrected timestamp before `not_before`): dropped.
3. Otherwise the driver copies the pixels out of the buffer.

Every buffer is released whatever the outcome.

The driver keeps taking frames until one passes or the timeout runs out
(`DeviceTimeout`), so the timeout bounds retries. After every 5 stale frames
(`RETRIES_BEFORE_REMEASURE`, `pgs-scan`'s limit) it re-measures the offset. The metadata
reports `retries`, `stale_frames`, `incomplete_frames`, `retriggers` (software trigger
only) and `timestamp_remeasured`.

**Expect one stale frame per capture** when free-running. With newest-only buffering, the
frame being exposed or read out when `not_before` is set carries an earlier timestamp. The
driver drops it and takes the next one, so a capture costs about two frame periods.

- On the CM3-U3-50S5M at ~35.7 frames/s (28 ms per frame), back-to-back captures took a
    median 55.9 ms. 49 of 50 dropped exactly one stale frame. The one that didn't was the
    first (verified 2026-10-16).
- Fewer frames per second, for example to share USB bandwidth, makes each capture
    proportionally slower.
- 300 back-to-back captures dropped 300 stale frames and never re-measured the offset
    (hardware test, 2026-10-19 and 2026-10-20), so buffers aren't leaked.

`preview_frame()` takes a frame the same way. In software-trigger mode it fires a
trigger. It returns the frame in the camera's pixel format. The frame is cropped to the
preview region, and subsampled only when `start_preview()` was given a `max_size`.

A consumer that shifts 16-bit pixels down for display should know whether the data is
left-aligned.

- The CM3-U3-50S5M's is left-aligned. Verified 2026-10-20: in Mono16 frames saved from
    20305113 and 20298452, the low 4 bits of every pixel were zero. Its 12-bit samples fill
    the top of the 16-bit range.
- On the CM3-U3-31S4C, `Mono16` is also left-aligned, as the 12-bit image times 16
    ([Pixel formats](#pixel-formats), 2026-11-19).
- Other models are unknown (Blackfly S sensors are 10-12 bit). Step 9's saved frames
    would show it.

### Saturation and sharpening on the CM3-U3-50S5M

**Saturation.** The CM3-U3-50S5M saturates at 12-bit code 4094: 65504 in `Mono16`, never
65535, through Aravis and Spinnaker alike (`20305122`, 2026-11-16). **verified**

- With the camera's sharpening off, every saturated pixel read exactly 65504 at 0, 6 and
    24 dB, for 10-74% of the frame.
- With sharpening on, as it opens in `Mono16`, its overshoot lifts some pixels to 65520
    at low gain. That is about one in 5 to 15 at 0-6 dB, and none from 12 dB.
- So the driver lists the model's `Mono16` `full_scale` as 65504, and clipping is
    `pixels >= full_scale`. Other models are taken to reach 65535 (assumed).
- The top doesn't follow `BlackLevel` either. Across its range (0 to 12.48 %; it opens at
    5.86) the black end rose from 16 counts while saturated pixels stayed at 65504 (see
    [Black level](#black-level)).
- Mono8 clips at 255.
- The datasheet gives a 12-bit ADC but no saturation level. `PixelDynamicRangeMin` and
    `PixelDynamicRangeMax` both read 0 with no `AdcBitDepth`, so no node says it.
- Why the top code is 4094 rather than 4095 is **unknown**. `VideoMode` other than Mode0
    wasn't tried.

**On-camera processing.** In `Mono16` the camera opens with `SharpnessEnabled` true,
`SharpnessAuto` `Continuous` and `GammaEnabled` false. In `Mono8` all three are
unavailable (`NA`). `LUTEnable` and the LUT nodes are unavailable in both formats.
**verified**

- The driver leaves these as the camera has them, so `Mono16` frames are sharpened.
- It offers `SharpnessEnabled` as a setting under its own name while the camera has it
    readable. To turn sharpening off, choose `Mono16` first, then call
    `camera.set_setting("SharpnessEnabled", False)`.
- The write works while acquiring, through Spinnaker and Aravis.
- With sharpening off, the saturated pixels that it lifted to 65520 stay at 65504 (0.85%
    of a frame at 3 dB on, none off).
- The access modes were read through PySpin. Aravis reports only that the nodes aren't
    readable.

All five of the lab's CM3-U3-50S5M agree (firmware 1.12.3.00, read 2026-11-16).
**verified**

- In `Mono16`: `SharpnessEnabled` true, `SharpnessAuto` `Continuous`, `GammaEnabled`
    false, `Gamma` 1.0, LUT unavailable.
- In `Mono8`: sharpening, gamma and LUT unavailable, with `Sharpness` reading 1024.
- `BlackLevel` is 5.86 on each.
- With `SharpnessAuto` on, each camera picks its own strength for its scene. `Sharpness`
    read 1536 (`20305122`), 613 (`20305113`), 1002 (`20305114`), 821 (`20298452`) and 550
    (`20298479`). So `Mono16` from different cameras is sharpened by different amounts.
- Whether `Mono8` frames are sharpened, with the switch unavailable, is **unknown**.

## Hardware runs

Dated runs of the manual check, newest first. "Step N" means step N of the
[rig check steps](#rig-check-steps).

### Auto exposure checks on the rig (#59)

Three rounds of checks on one camera (issue
[#59](https://github.com/educelab/educelab-devices/issues/59)) back the auto exposure
notes in [Exposure limits](#exposure-limits). Same camera and scene throughout: 0135BAD4
through Aravis, Fedora Asahi aarch64, Mono16, dim room, 2026-12-04. Newest round first.

- **Third round.** Preview sets its limit under auto exposure:

    - **The contract case passed** at 180.86 MB/s: the limit 88.48 in preview (35 steps of
        2.528), preview 217.23 ms against 216.89 free-running. At 80.38: 37.92 in preview,
        506.75 ms against 487.76, since the step below 40.19 is 37.92.
    - **A region (0.25, 0.25, 0.5, 0.5):** the limit 38.40, the step at or below
        40.45 for 1232 × 1026; 503.42 ms against 487.76.
    - **`pytest -m hardware` through Aravis:** 41 passed, 0 failed, 5 skipped, both
        region tests among the skips on the dim scene.
    - Not yet run through Spinnaker or GenTL, nor on a CM3-U3-31S4C.
- **Second round.** The limit was scaled by width but only lowered:

    - **The contract case passed** at 80.38 and 180.86 MB/s: free-running 487.76 and
        216.89 ms, preview 506.75 ms both times, each settled after 9 frames (3.6-7.7 s).
        The limit read 37.92 in preview both times, the camera's own choice, and was back
        after stopping.
    - **Auto exposure switched on mid-preview:** 0.02 s, first frame 0.04 s later,
        settled at 506.75 ms.
    - **A region (0.25, 0.25, 0.5, 0.5) without decimation:** Width 1232, the limit at
        38.40 (the camera's again; the driver's would be 40.45), maximum 503.42 ms against
        a capture's 487.76.
    - **`open()`** brought back 80.38 after a decimation write left it, and couldn't
        after a `Width`/`Height` write had raised it to 195.94 before the process died: it
        held 190.91, what it found.
    - **`pytest -m hardware` through Aravis:** 42 passed, 1 failed, 3 skipped. The
        region-move test failed at correlation 0.77 on a nearly flat dim frame. The region
        tests skip a region a second capture doesn't match.
- **First round.** The limit was fitted from maximum × limit read at the capture
    geometry and in preview:

    - **Preview reached a capture's auto exposure:** 506.75 ms in a 2×2 preview at
        37.92 MB/s against 487.76 ms free-running at 80.38. The limit was back at 80.38
        after stopping.
    - **The fit ignored the limit set:** from 180.86 MB/s it also landed at 37.92 instead
        of about 88, reaching 506.75 ms against a capture's 216.89 ms. The decimation write
        set 37.92 itself, and the fit only lowered the limit.
    - **Auto exposure switched on mid-preview:** settled at 506.75 ms, with frames gone
        for 1.45 s after the switch, because the preview was rebuilt.
    - **Auto exposure switched off:** kept 487.76 ms with the rate off; ten frames' signal
        matched the frame before within 0.1 %.
    - **A manual 2 s exposure in a 2×2 preview:** kept at 1999.7 ms, the limit at
        37.92 MB/s in preview and 80.38 after.
    - **First preview frame** after a 2×2 preview starts under auto exposure: 1.2-4.1 s.
        A lowered limit silences the camera for a few frame periods ([Hazards](#hazards)).

### CM3-U3-31S4C, 2026-11-19

Setup: macOS 27 (Apple Silicon), Spinnaker SDK 4.4.0.246, Python 3.12.15, serial
19299005, firmware 1.12.3.00. The camera was alone on the lab Mac, aimed at the room. The
scene moved during the first runs. Only the runs on a static scene count.

- **`pytest -m hardware`:** Spinnaker 39 passed, 1 skipped. The same suite through Aravis
    and GenTL, 38 passed, 1 skipped each
    ([usb3-vision.md](usb3-vision.md#cm3-u3-31s4c-three-backends)).

    - The white balance check failed once in four Spinnaker runs, at red's step ratio at
        the edge of its 1 ± 0.15.
    - Bayer previews correlate about 0.85 with the region they show (Mono8 0.95), close to
        the move test's 0.8.
- **Every format** captured 60 of 60 frames through `el-devices spinnaker` and
    `el-devices genicam --backend aravis|gentl` ([Pixel formats](#pixel-formats)).
- **Mono8** frames differ by 2.2 counts from one to the next. `Mono16` read as 8 bits
    differs from `Mono8` by 2.0.
- **White balance, color and processing:** see [Color](#color).
- **`link_recoveries`** (`USB3LinkRecoveryCount`):

    - It rises by about one with each open and close through Spinnaker or its GenTL
        producer. It rarely rises through Aravis, and it doesn't rise while streaming (300
        captures over three format changes added none). It read 138 at the end.
    - It stayed at 0 on the 50S5M rig, and no frames were lost
        ([#44](https://github.com/educelab/educelab-devices/issues/44)).
- The camera was left in `BayerRG8`, with `ExposureAuto`, `GainAuto` and
    `BalanceWhiteAuto` on `Continuous`, and its processing as found.

### Last run

**2026-10-22**, after the driver moved onto the shared GenICam core (ADR 0006). Same host
and cameras as 2026-10-20, Python 3.12.15, on 20298452 (`spinnaker-tests-refactor-1.log`). All 16
hardware tests passed.

- Timestamp node `Timestamp`, offset spread 35 µs over 5 measurements.
- 300 captures with 600 stale, 0 incomplete, 0 re-measured, and dtype reference drift 0.
- Throughput limit 180.864 MB/s (range 5.024-180.864, step 5.024).
- Switching to software trigger took 0.193 s, with a 58 ms turnaround. All 20 triggered
    captures began 1.8-3.3 ms after the request with no re-fires.

These match the runs before the move, so the move changed nothing callers can see.

### Run of 2026-10-20

**2026-10-20**, same host, SDK and cameras as 2026-10-19. 20305114 negotiated USB 3 this
time (95 MB/s uncapped), so all five cameras shared the hub's one upstream link. The
runs used Mono16, gain 10 and 100 captures per camera. No step 10 run had incomplete
frames or failed captures.

- **Step 10, software trigger against free-running** (`spin-10-*.log`). The cameras kept
    the throughput limit from the run before (see [Settings](#settings)). So the two
    trigger runs meant to be uncapped were capped at 80.384 MB/s. The free-running runs
    came first and are as labelled.

    | Run | All cameras per capture | Latency medians | Exposure start medians | Stale | Missing trailers |
    |---|---|---|---|---|---|
    | Free, min exposure, uncapped | 249.8 ms (158.4–360.2) | 141.0–189.3 ms | 34.8–55.3 ms | 48–134 | 26–66 per camera |
    | Free, 20 ms, uncapped | 291.6 ms (185.4–383.0) | 155.2–233.9 ms | 48.6–74.6 ms | 66–162 | 11–60 per camera |
    | Free, min exposure, 80 MB/s | 249.6 ms (232.9–419.2) | 177.1–244.2 ms | 35.2–113.8 ms | 2–104 | 0 |
    | Free, 20 ms, 80 MB/s | 249.4 ms (244.5–307.9) | 177.0–248.9 ms | 15.2–102.1 ms | 1–102 | 0 |
    | Trigger, min exposure, 80 MB/s (two runs) | 146.6 and 147.9 ms (143.5–150.3) | 119.4–136.3 ms | 2.3–10.4 ms | 0 | 0 |
    | Trigger, 20 ms, 80 MB/s (two runs) | 170.9 and 172.2 ms (165.4–175.8) | 139.7–160.4 ms | 1.8–10.3 ms | 0 | 0 |
    | Trigger, min exposure, 190.912 MB/s (`spin-10b-trig-min-uncapped.log`) | 129.4 ms (127.6–131.7) | | | 0 | 0 |

    Triggering is about 100 ms faster per capture than free-running. It varies by a few
    milliseconds instead of a hundred or more, and drops no frames, in line with the
    estimate.

    - Uncapped, each triggered camera streamed about 7.7 frames/s, 77.4 MB/s.
    - Exposure start climbs about 2 ms per camera in the order the CLI fires them (2.4, 4.6,
        6.7, 8.5, 10.4 ms), so each `TriggerSoftware` call takes about 2 ms.
    - One trigger run ended with numpy's reference-count message ([Hazards](#hazards)).
- **Step 9** (`spin-9b-missing-trailer.log`). A first attempt, `spin-9-missing-trailer.log`,
    inherited the 80 MB/s limit and saved only the five reference frames.

    - Free-running, 20 ms, 190.912 MB/s: 24, 15, 32, 61 and 60 missing trailers on
        20305113, 20305114, 20305122, 20298452 and 20298479.
    - All 192 saved frames are intact ([Capturing a frame](#capturing-a-frame)).
    - The all-camera median of 1322.4 ms reflects writing 10 MB PNGs in the capture
        threads, not capture speed.
- **Step 6** (`spin-6c-*.log`), 20305113 alone, 190.912 MB/s (19.0 frames/s), 50
    captures. The exposure start median was 48.1 ms after the request at 1 ms exposure and
    3.9 ms at 45 ms, with latency 104.8 ms in both. So the start-of-exposure timestamp
    behaves as intended.
- **Step 7,** 20305113 (`spin-7b-tests.log`, `spin-7c-tests.log`). 15 of 16 hardware
    tests passed in each run.

    - Offset spread 37 and 42 µs. 300 captures: 300 stale, 0 incomplete, 0 re-measured,
        dtype reference drift 0.
    - The software-trigger test failed both times, before the driver primed the trigger
        ([Priming](#software-trigger-opt-in)). The first run got no frame in 5 s (`-1011`).
        The second got a frame 1.054 s after the request, over the test's 1 s limit, after a
        re-fire.
- **Step 7, software-trigger test only,** 20305122.

    - Without priming (`spin-7d-trigger.log`) it failed. The first capture re-fired once
        and began 1026.9 ms after the request. The other 19 began 1.2-14.4 ms after it,
        except three at 98.2, 108.4 and 110.4 ms (captures 2, 3 and 6) with no re-fire. Those
        three are **unexplained**.
    - With priming (`spin-7e-trigger.log`) it passed: switch 0.181 s, turnaround 57 ms,
        exposure start 2.2-3.2 ms for all 20 captures, no re-fires, and no ~100 ms outliers.

### Run of 2026-10-19

macOS (Apple Silicon), Spinnaker SDK 4.4.0.246, PySpin 4.4.0.246 on Python 3.12. Five
Chameleon3 CM3-U3-50S5M, firmware 1.12.3.00, all on one Acroname USBHub3p (serial
0x1A43352C, one upstream link). Raw logs: `spin-4-*.log`, `spin-6b-*.log`,
`spin-7-tests.log`, `spin-8-busy.log`. These logs print "frame age", the raw
(end-of-exposure) timestamp minus the request. Later logs print exposure start.

- **USB 2 camera:** 20305114, on hub port 3, negotiated USB 2 only.

    - A power cycle (`el-devices hub cycle 3`) didn't bring it back to USB 3. A bad cable
        is suspected.
    - Its throughput limit maximum was 50.24 MB/s against 190.912 on USB 3.
    - It was left out of the later runs.
- **Step 4, five cameras** (logs overwritten; numbers from the session), Mono16, gain 10:

    - minimum exposure: 20305114 streamed 4.0 frames/s, 40.2 MB/s, latency median
        498.6 ms; the other four ~9.5 frames/s, 95.4 MB/s each. All cameras per capture:
        median 498.9 ms, set by the USB 2 camera. Missing trailers: 61 on 20298479, 4 on
        20305122;
    - 20 ms: all cameras per capture median 499.0 ms; 11 missing trailers on 20298479;
    - `--throughput-limit 80` was refused: "20305114: throughput_limit=80.0 is above
        50.24".
- **Step 4, four cameras on USB 3** (20305113, 20305122, 20298452, 20298479), Mono16,
    gain 10, 100 captures each. No incomplete frames and no failures in any run.

    | Run | Per camera | Latency medians | All cameras per capture | Missing trailers |
    |---|---|---|---|---|
    | Minimum exposure (0.126 ms), uncapped | 9.5 frames/s, 95.4 MB/s | 108.1–134.9 ms | median 158.5 ms | 1 on 20298479 |
    | 20 ms, uncapped | 9.5 frames/s, 95.4 MB/s | 106.8–166.6 ms | median 166.9 ms | 58 on 20298452, 59 on 20298479 |
    | Minimum exposure (0.119 ms), capped at 80 (80.384 MB/s) | 8.0 frames/s, 80.4 MB/s | 135.1–248.7 ms | median 249.4 ms | 0 |
    | 20 ms, capped at 80 | 8.0 frames/s, 80.4 MB/s | 184.3–248.7 ms | median 249.3 ms | 0 |

    Stale frames: about 51 per 100 captures uncapped, about 101 capped.

- **Exposure limits:** see [Settings](#settings).
- **Step 6,** 20305113 alone, Mono16, gain 0, uncapped (19.0 frames/s, 190.8 MB/s),
    50 captures: at 1 ms, latency median 104.9 ms, frame age 48.2 ms, difference 56.7 ms;
    at 45 ms, 104.8 ms, 47.4 ms, 57.4 ms. No ~44 ms jump, so the timestamp marks the end
    of exposure.
- **Step 7,** one camera (serial not logged): 15 of 15 hardware tests passed in 51.1 s.
    Timestamp node `Timestamp`; offset spread 46 µs over 5 measurements; 300 captures:
    300 stale, 0 incomplete, 0 re-measured; throughput limit 10.048–190.912 MB/s, step
    10.048.
- **Step 8,** 20305113 open in SpinView. The driver opened the camera (`Init()` didn't
    fail with `-1005`). Then the capture failed after the 5 s timeout with
    `DeviceTimeout: ... Failed waiting for EventData on NEW_BUFFER_DATA event. (GenTL error
    code: -1011) [-1011]`.
- **Step 5** not run.

### Run of 2026-10-16

macOS (Apple Silicon), Spinnaker SDK 4.4.0.246, PySpin 4.4.0.246 on Python 3.12. Five
Chameleon3 CM3-U3-50S5M, firmware 1.12.3.00, all on one Acroname USBHub3p (one upstream
USB 3 link). Raw log: `spinnaker.log` (step 3).

- **Step 2:** all five listed with serial and model.
- **Step 3,** one camera (20305113), 50 captures, Mono8, 10 ms exposure:

    - timestamp node `Timestamp`; offset 1792171556.358970 s, which puts the camera's
        counter at zero at 13:25 that day, consistent with a counter that starts at
        power-on;
    - gain read 47.99 dB, the camera's previous state (assumed left by another program),
        since the command doesn't change gain unless `--gain` is passed;
    - latency median 55.9 ms (mean 55.6, min 36.6, max 57.6); frame age median 25.0 ms
        (min 6.8, max 26.2);
    - 49 stale frames dropped in 50 captures, 0 incomplete, 0 missing trailers: one per
        capture, as expected ([Capturing a frame](#capturing-a-frame));
    - streaming ~35.7 frames/s, ~178.8 MB/s.
- **Step 4 failed:** every capture thread raised `AttributeError: module 'PySpin' has
    no attribute 'IMAGE_MISSING_TRAILER'` (165 tracebacks).

    - The driver then used the pre-3.0 status name. PySpin 4.4.0 calls it
        `SPINNAKER_IMAGE_STATUS_MISSING_TRAILER`.
    - The error only appeared with all five cameras streaming, since incomplete frames
        appeared only then. That is expected when ~900 MB/s shares one USB 3 link.
