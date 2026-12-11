# USB3 Vision cameras (Aravis and GenTL)

Hardware notes for USB3 Vision cameras that you reach through `AravisCamera` (`educelab.devices.cameras.aravis`) or `GenTLCamera` (`educelab.devices.cameras.gentl`). These are the lab's generic GenICam frame-camera drivers. Both share their behavior with `SpinnakerCamera` through `GenICamCamera` ([ADR 0006](../adr/0006-genicam-cameras-share-a-core.md)), so a camera behaves the same whichever library reaches it.

If you own one of these cameras, start with the first section: what to do first and what to expect. The hazards and measurements follow; the runs behind them are in evidence files ([Hardware runs](#hardware-runs)). Each camera model has its own page:

- IDS U3-36P0XCP-M-GL: [ids-u3-36p0xcp.md](ids-u3-36p0xcp.md)
- FLIR Chameleon3 CM3-U3-50S5M: [spinnaker.md](spinnaker.md), with its runs through these drivers [below](#hardware-runs)

Tags: **[V]** verified against a primary source (source file, official doc, formula, PyPI metadata) or tested on a lab Mac (macOS 27, arm64, Homebrew). **[I]** inferred or taken from secondary sources, which makes it a hazard until checked on hardware (see [README](README.md#how-sure-we-are)).

## Start here

1. **Install the backend you need.** The setup pages are linked under [The drivers](#the-drivers).
2. **Open a camera by the serial its backend lists.** Aravis shows a FLIR serial in hex, GenTL in decimal ([The drivers](#the-drivers)).
3. **Use one backend per camera per machine,** especially on Windows ([Backends](#backends)).
4. **Check the camera** with `el-devices genicam --backend aravis|gentl` ([Manual check](#manual-check)).
5. **With several cameras on one USB link, set each camera's `throughput_limit`** after `pixel_format` ([Sharing a USB link](#sharing-a-usb-link)). On Linux, also raise `usbfs_memory_mb` ([Hazards](#hazards)).

If a stream goes quiet, see [A stalled stream](../cameras/genicam.md#a-stalled-stream) and [Hazards](#hazards).

## How this page is laid out

From [How the drivers differ](#how-the-drivers-differ-from-aravis-and-gentl) on, the page covers what the drivers add to Aravis and GenTL, then [Chunk data](#chunk-data), [Geometry](#geometry-roi-binning-decimation), [Preview](#preview), [Sharing a USB link](#sharing-a-usb-link) and [Timing](#timing). [Unknowns](#unknowns) and the list of [Hardware runs](#hardware-runs), with the research notes behind the setup steps, come last.

## The drivers

- **Addressing.** Open a camera by the serial number its backend's `discover()` lists. GenTL and Spinnaker list a FLIR camera by FLIR's decimal serial (`20298452`). Aravis lists the same number in hex (`0135BAD4`), which is also the end of the camera's address (`1E100135BAD4`, after FLIR's USB vendor ID). Convert with `int("0135BAD4", 16)`. [V on three CM3s] IDS cameras report the same serial everywhere. After open, `info.serial_number` is always the camera's own `DeviceSerialNumber`, so code that maps saved settings to cameras sees the same serial from every backend. [V]
- **Installing.** Install Aravis and PyGObject by hand, like PySpin. GenTL needs the `[gentl]` extra (which installs `genicam`) and a vendor producer listed in `GENICAM_GENTL64_PATH`. An entry there can be a folder, where every `.cti` file is loaded, or a `.cti` file. For IDS peak on Linux, name `ids_u3vgentl.cti` itself: its folder also holds a proxy producer that breaks opening ([IDS's proxy producer](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-22-linux-asahi-ids.md)). Both drivers import their library only when used, and point to this page when it's missing. [V]

    - Aravis setup: [macOS](../setup/macos.md#aravis), [Fedora](../setup/fedora.md#aravis), [Ubuntu](../setup/ubuntu.md#aravis).
    - GenTL setup: [macOS](../setup/macos.md#gentl), [Fedora](../setup/fedora.md#gentl), [Ubuntu](../setup/ubuntu.md#gentl), [Windows](../setup/windows.md#gentl).
    - What the steps rest on is in the research notes, sections [1](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-21-research-notes.md#1-aravis--pygobject-on-macos-homebrew-apple-silicon), [2](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-21-research-notes.md#2-aravis--pygobject-on-linux-ubuntu-2404-noble) and [4](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-21-research-notes.md#4-ids-peak-gentl-producer).
- **What frames carry.** Every frame's metadata includes `bit_depth` (significant bits per value: 8, 10 or 16) and `timestamp_source`. `timestamp_source` is `"latch"` when the time comes from the camera's timestamp latch. It is `"arrival"` when it is the time the frame reached the host (cameras without a latch). It is `"trigger"` for a triggered frame dated by its trigger (see [ids-u3-36p0xcp.md](ids-u3-36p0xcp.md#timestamps)). [V]

## Backends

| OS | Aravis 0.8 (PyGObject) | GenTL (`genicam` + a vendor `.cti`) |
|---|---|---|
| macOS arm64 | Yes: Homebrew `aravis` + pip PyGObject. Verified with IDS and FLIR cameras. | FLIR cameras only, through Spinnaker's producer (verified). IDS has no macOS producer. |
| Linux x86_64/arm64 | Yes: apt `gir1.2-aravis-0.8` or a source build, + udev rule + usbfs memory. Verified on Fedora with Aravis built from source: the IDS camera, and a CM3-U3-50S5M passing every hardware test (2026-10-23, [below](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-23-linux-fedora-aravis.md)). pgs-scan ran five CM3-U3-50S5Ms through it on Fedora Asahi (2026-12-04, [spinnaker.md](spinnaker.md#settings)). | Yes: IDS peak's `ids_u3vgentl.cti`. Verified with the IDS camera on Fedora. |
| Windows | Only through MSYS2 (not pip-friendly), and it conflicts with IDS's driver. | Yes, verified on hardware: the IDS camera through IDS peak's `ids_u3vgentlk.cti` (2026-10-23, [ids-u3-36p0xcp.md](ids-u3-36p0xcp.md#hardware-runs)), and CM3-U3-50S5Ms through FLIR's producer (from 2026-10-22; all five on the Windows rig, 2026-11-09 and 2026-11-11, [below](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-11-09-windows-gentl-stall.md)). |

- Use one backend per camera per machine, especially on Windows, where a USB device's driver binding is exclusive. [I]
- A vendor's producer opens only that vendor's cameras (IDS's says so; FLIR's lists only FLIR cameras). Aravis opens any USB3 Vision camera. [V]
- GenTL buffers carry no host arrival time. A camera without a timestamp latch can't be timed through GenTL, so the driver refuses `not_before` on it. Aravis times such cameras by frame arrival. [V from the driver]
- Each backend's connection says whether it reports arrival times (`times_arrivals`), so opening a camera that can't be timed doesn't wait for a frame it can't use. Aravis reports them; GenTL and PySpin report none. [V from the driver]

## Hazards

- **Aravis sync USB mode** is not safe on any OS; the driver uses async everywhere.

    - On Linux it can't keep up with a full-resolution stream. With the IDS camera on Fedora (arm64), `arv-camera-test-0.8` in sync mode reported six or more errors, and the driver got only incomplete frames; async streamed cleanly. Sync mode keeps a single 1 MiB transfer in flight (`arvuvstream.c`), which is the likely reason. [V for the symptoms, 2026-10-22; I for the reason]
    - On a shared link it loses cameras for good. When a camera sends a 32-byte packet where its trailer belongs that doesn't parse as one, the sync loop (`arv_uv_stream_thread_sync`) files it as image data and asks for a 48-byte trailer. The next frame's 52-byte leader overflows that read (`LIBUSB_ERROR_OVERFLOW`), the stream endpoint halts, and every later read fails with `LIBUSB_ERROR_PIPE`. The loop never clears the halt, so the camera completes no frame and returns no buffer, not even an incomplete one, until its stream is recreated. Async mode drops that one frame ("Unexpected packet type (was expecting trailer packet)") and goes on. See [2026-10-29](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-29-macos-aravis-five-cameras.md). [V]
- **Aravis async USB mode on macOS, before the drain.** Closing the IDS camera once hung forever in `arv_uv_stream_finalize`, and a later session got only `missing-packets` frames until a power cycle. That was before the driver waited for an async stream to go quiet before dropping it (next point). With the wait, 20 open/capture/close cycles on the IDS camera and a CM3-U3-50S5M, and both cameras' hardware tests, ran without a hang or a bad frame afterwards. [V on the IDS camera, 2026-10-22; V for the fix, 2026-10-29]

    - **Still possible.** The wait makes sure no frame is in flight when the stream is dropped; it doesn't change Aravis. Finalizing an async stream still cancels its pending transfers, and the deadlock came from the stream thread waiting on cancellations only it completes. If a camera is still sending when the drain gives up (the driver logs "still sending ... dropping the stream anyway"), the hang can come back, and `close()` has no timeout. Recovery is a power cycle (`el-devices hub cycle <port>`). [I]
- **Aravis async mode loses a buffer returned too soon.** A buffer pushed back to the stream within about a millisecond of its frame completing never comes back, with no failure or underrun counted. Only small frames are read that fast, so a preview of a small region stopped once all `BUFFER_COUNT` buffers were gone: within 1–10 s on the IDS at 648 × 388 and below (up to 251 kB a frame) and on the CM3-U3-50S5M at 496 × 412 and below, at any frame rate. Frames before the stall grew with the buffer count (about 150 with 4, 340 with 16, 500–760 with 64), grabbing slowly never stalled, and sync mode never stalled. Holding each buffer 0.5 ms before returning it streamed 30 s clean in 12 of 12 runs, so the driver rests each one `BUFFER_REST_S` (2 ms) first; with that, seven sizes on the two cameras streamed 40 s each at full rate. Where in Aravis the buffer goes is unknown. [V] (Aravis 0.8.36, macOS, 2026-11-12)
- **Dropping an async Aravis stream mid-frame.** After AcquisitionStop, the CM3-U3-50S5M still sends the frame it's on. When the driver dropped the stream straight away, Aravis cancelled the transfers part-way, and on Linux every later transfer failed with `LIBUSB_TRANSFER_ERROR`: only `missing-packets` frames, through reopening, until a power cycle. In async mode the driver now waits after a stop until the stream has received nothing for one exposure plus 50 ms, capped at 2 s plus one exposure. The IDS camera showed no such problem. [V 2026-10-23, below]
- **`TLParamsLocked` through Aravis.** Setting it wedged the IDS camera until a power cycle. [V]
- **A free-running camera that stops sending.** Once, through FLIR's GenTL producer on the Windows rig, one of five capped CM3-U3-50S5M sent 3 frames and then nothing until it was closed; a new process opened it fine. It couldn't be made to happen again in 90 runs, and the cause is unknown: most likely the camera or its link (it had just come up at USB 2 and been replugged), not the host's buffers. The core now raises `StreamStalled` with the camera's counters when a free-running capture gets no frame at all, warns at open about a link slower than USB 3, and offers `restart_acquisition()`, which cleared a forced stall on the rig; what to try is in [A stalled stream](../cameras/genicam.md#a-stalled-stream). See [2026-11-09](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-11-09-windows-gentl-stall.md). [V for the stall; I for the cause]
- **Several cameras on one USB link.** Uncapped, they send malformed frames, and under the old sync mode they lost cameras outright. See [Sharing a USB link](#sharing-a-usb-link) for the cap. [V]
- **Windows driver binding.** IDS peak's kernel driver claims IDS cameras. While it's installed, nothing libusb-based (Aravis) can open them. [I]
- **Linux usbfs memory.** The kernel's 16 MB default is less than one 20 MP frame. On Fedora at that default, the three-camera test got only incomplete frames, and raising `usbfs_memory_mb` to 1000 fixed it ([2026-10-23](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-23-linux-fedora-aravis.md)). [V] Background in section [2](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-21-research-notes.md#usbfs-memory); setup steps: [Fedora](../setup/fedora.md#machine-prep), [Ubuntu](../setup/ubuntu.md#machine-prep).

## Manual check

`el-devices genicam --backend aravis|gentl` lists the cameras through the chosen backend, then captures from them all at once. It reports:

- latency, and exposure start (for cameras that can be timed; others are captured without `not_before`);
- dropped frames, bit depth, how frames were timed, and USB bandwidth;
- each camera's `link_speed`, and at the end of its report the `diagnostics()` counters;
- through GenTL, the frame rate the producer received (`frames_started` over the run), to check the frame-ID streaming rate against.

On the CM3s, `link_recoveries` (`USB3LinkRecoveryCount`) rises by about one with each open and close through Spinnaker or FLIR's GenTL producer, and about one in three through Aravis. It doesn't rise while streaming, so only a rise during a run points at the link ([2026-11-09](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-11-09-macos-gentl-buffer-events.md), [2026-11-19](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-11-19-cm3-u3-31s4c-three-backends.md)). [V]

A camera's first failed capture prints its counters at once. A stall (`StreamStalled`, whose message holds the counters) therefore shows the camera's state when it began.

It takes the same options as `el-devices spinnaker` (`--serial`, `--frames`, `--exposure`, `--gain`, `--pixel-format`, `--throughput-limit`, `--trigger software`, `--save-missing-trailer`). With `--frames 0` it only lists. With `--backend gentl`, `--producer PATH` uses only that `.cti` file.

The hardware tests share one suite (`tests/contracts/genicam_hardware.py`):

```bash
ARAVIS_SERIAL=<serial> pytest -m hardware tests/test_aravis_hardware.py -s
GENTL_SERIAL=<serial> pytest -m hardware tests/test_gentl_hardware.py -s
```

Without the variable they use the first camera listed. The multi-camera tests use every attached camera of the same model.

## How the drivers differ from Aravis and GenTL

This section lists what the drivers add to or change in Aravis and GenTL, and why. Where a point has a label, it says what the evidence is; the runs are in [Hardware runs](#hardware-runs) and the camera's own page. A point with no label describes what the driver does.

**Both drivers** (through `GenICamCamera`):

- Captures are newest-only and honour `not_before`, as with `SpinnakerCamera`. The drivers drop stale and incomplete frames and count them in the metadata.
- Without a timestamp latch, the device-to-host offset comes from frame arrivals (Aravis only). Frames a camera stamps before their trigger are dated by the trigger (IDS).
- A software trigger waits until 10 ms after the last frame, because the IDS camera ignores triggers for about 3 ms after one.
- Host time comes from `host_time()`. It uses `time.time()` where that is fine-grained. Otherwise it uses `time.perf_counter()`, lined up with the wall clock at one of its ticks and again every minute.

    - Before Python 3.13, `time.time()` on Windows ticks every 15.6 ms. That threw the latched timestamp offset off by up to 8 ms ([2026-10-22, Windows](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-22-windows-gentl.md)).
    - Short intervals (trigger turnaround, the settle wait) use `time.perf_counter()`, since `time.monotonic()` also ticks every 15.6 ms there.
- **Older node names.** On cameras with the older names, `ExposureTimeAbs` stands in for `ExposureTime`, and `TimestampLatchValue` for `Timestamp`.
- **Optional nodes.** `AcquisitionMode`, `ExposureAuto`, `GainAuto`, `SharpnessEnabled`, `SensorWidth`/`SensorHeight` and the throughput nodes are optional.

    - `SharpnessEnabled` is offered as a setting of that name while the camera has it readable.
    - White balance is offered as `BalanceWhiteAuto`, `balance_ratio_red` and `balance_ratio_blue` while the camera has `BalanceRatioSelector` writable ([spinnaker.md](spinnaker.md#color)).
- **Color filter and size.** `color_filter` is the sensor's mosaic on the camera, and on frames only in Bayer formats. `width` and `height` are read-only, from `Width` and `Height`. `sensor_width` and `sensor_height` come from `SensorWidth` and `SensorHeight`.

    - The IDS camera through Aravis sends frames smaller than its sensor ([ids-u3-36p0xcp.md](ids-u3-36p0xcp.md#identity)).
    - A CM3-U3-50S5M through Aravis and GenTL (FLIR's producer) reports 2448 × 2048 for both, as Spinnaker does. [V: macOS 27, 2026-10-29]
- **Identity.** `discover()` reports each backend's own listing (Aravis's device list, the producer's device info), which comes from the transport layer. Once a camera is open, `info.vendor`, `info.model` and `info.serial_number` come from its own `DeviceVendorName`, `DeviceModelName` and `DeviceSerialNumber`.

    - The vendor is informational. If it can't be read, the driver logs that and leaves it `None`, in discovery and at open. The camera stays visible and `open()` still works.
    - Discovery and the open camera agree on every camera checked, and match Spinnaker's `TLDevice` nodes.
    - The five CM3-U3-50S5M report `Point Grey Research` / `Chameleon3 CM3-U3-50S5M` through Spinnaker, GenTL (FLIR's producer) and Aravis.
    - The IDS camera reports `IDS Imaging Development Systems GmbH` / `U3-36PxXCP-M` through Aravis. [V: macOS 27, Python 3.12, Spinnaker 4.4.0.246, genicam 1.6.0, Aravis 0.8.36, 2026-10-29]
    - Consumers depend on these strings: `pgs-scan` writes them into EXIF and keys saved camera config on them. `test_opening_keeps_the_discovered_vendor_and_model` checks them on each run.
- **Packed formats** are unpacked to `uint16`: Mono10g40IDS, Mono12Packed, Mono12p, and the 12-bit packed Bayer formats.

    - YCbCr8_CbYCr and YCbCr422_8_CbYCrY keep the camera's bytes, as `(H, W, 3)` and `(H, W, 2)`.
    - A buffer's format comes as a PFNC code. The CM3-U3-31S4C sends its YCbCr formats under the older `YUV` codes, which map to the same names ([spinnaker.md](spinnaker.md#pixel-formats)).
    - Formats without a per-pixel shape (YCbCr411) aren't offered.
- **Vendor quirks, by `DeviceVendorName`.**

    - On IDS cameras, `Gain` is a linear factor that the camera rounds down to 4 binary places. So `gain` offers the dB of each factor it keeps as `choices`. A gain range with no steps in it is offered as a dB range instead.
    - On IDS cameras with `frame_rate` at `AUTO`, the driver raises `AcquisitionFrameRate` to its maximum at open and after every write that can move it. The camera lowers it to fit a long exposure and never raises it again.
    - Without `AcquisitionResultingFrameRate`, `resulting_frame_rate` reads `AcquisitionFrameRate` on those cameras. See [ids-u3-36p0xcp.md](ids-u3-36p0xcp.md#frame-rate).
    - On the verified FLIR models (the CM3s), the driver fits the rate instead. It leaves other cameras' rates to them ([exposure.md](../cameras/exposure.md)).
    - The gain rounding and the `AUTO` frame-rate raise were measured on the U3-36PxXCP only but apply to every IDS camera. Check another model's gain steps before relying on them. [V for both, on the IDS camera through Aravis, 2026-11-04; untried through GenTL]

**Aravis** (`AravisCamera`):

- **Async USB transfers everywhere** (`UvUsbMode.ASYNC`). Sync mode delivered only incomplete frames from the IDS camera on Linux. On macOS it starved cameras that share a link, because one malformed trailer halts a camera's stream for the rest of the session. Until 2026-10-29 the driver used sync on macOS, for fear of a close hang. The drain (next point) turned out to prevent that hang. See [Hazards](#hazards).
- **Drain before drop.** After AcquisitionStop, the driver waits until the stream has received nothing for one exposure plus 50 ms, capped at 2 s plus one exposure. Only then does it drop the stream. See [Hazards](#hazards).

    - The core passes the exposure time with each start, stop and close, so the backend needn't know the camera's exposure nodes. A start that fails drains for the exposure it was given.
    - The core reads the exposure only for a backend that drains (`Connection.drains_on_stop`). A failed read falls back to 0 rather than block the stop.
    - It drains after a failed stop and after a failed start (which it follows with a stop), since the camera may be sending either way.
    - A drain that runs out of time, or whose stream statistics can't be read, logs a warning and drops the stream anyway.
    - Cost: every stop takes at least 50 ms plus one exposure (about 70 ms at 20 ms exposure). That includes the pause around a `pixel_format` or `trigger` write and each close. Sync mode didn't wait.
- **A stream only while acquiring.** Creating a stream enables the camera's stream channel, and the IDS camera then refuses `PixelFormat` and `TriggerMode` writes. The driver drops the old stream before making a new one, because finalizing a stream disables the channel even after a newer stream enabled it.
- **Newest only, by callback.** Aravis has no newest-only mode: once its buffers fill, it drops the newer frames. A stream callback recycles every finished frame but the newest. The driver uses four buffers (`BUFFER_COUNT`).
- **An integer without `<Inc>` raises.** The CM3's `Sharpness` has no `<Inc>` node. `get_integer_feature_increment` fails with `arv-gc-error-quark` `[Sharpness] [SharpnessVal_Reg] <Inc> node not found` instead of returning GenICam's default of 1. The driver takes 1 [V `0135BAD4`, 2026-12-08].
- **Features that come and go with the pixel format** read as unavailable: `is_feature_available()` follows the node's `pIsAvailable`. On the CM3-U3-31S4C, `SharpnessEnabled` and white balance appeared and disappeared with the format, as they do through Spinnaker [V 2026-11-19].
- **Access checks on, range checks off.**

    - Aravis's access mode ignores locks (for example `ExposureTime` under auto exposure), so the driver also asks `is_locked()`.
    - Aravis's range check refused Mono16 on the CM3-U3-50S5M, whose XML gives `PixelFormat`'s register a stale maximum. The core checks ranges itself.
- **`TLParamsLocked` is left alone**, as Aravis's own tools do. Setting it wedges the IDS camera until a power cycle.
- **Opening.** The driver opens from the last device listing. It updates the list (about 1 s) only when the serial isn't in it.

    - It refuses to open a camera this process already has open, without asking Aravis. A failed second `Camera.new` releases USB interfaces it never claimed.
    - That was once suspected of wedging the IDS camera. The async-mode hang turned out to be the cause, and the refusal stays as a precaution.
- **One lock** surrounds all Aravis calls, since Aravis isn't thread safe (section [3](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-21-research-notes.md#3-aravis-python-api-essentials-08x-through-gi), Thread safety).
- **Buffers** reach the stream only through their connection. A buffer kept in a traceback can't hold the camera's USB interface after close.

**GenTL** (`GenTLCamera`):

- **Producers** come from `GENICAM_GENTL64_PATH`, or from one named with `producer=` (which `discover()` takes too).

    - Each producer is loaded once per process and unloaded when its last camera closes.
    - A producer that fails to load, list its cameras or unload is skipped with a warning naming it. `ImportError` comes only when none works.
    - What a producer prints to stderr while loading (for example "GenTL producer does not implement DSGetNumFlows") goes to the debug log.
- **Opening twice** in one process is refused with `DeviceBusy`. FLIR's producer would otherwise allow it.
- **Feature access** goes through `genicam.genapi`. The driver reads the camera's XML from `local:` or `file:` URLs, plain or zipped.
- **Buffers** are `bytes` objects, which the producer fills in place. FLIR's producer refuses a `bytearray`.

    - The data stream is set to `NewestOnly` when it has `StreamBufferHandlingMode`. Otherwise the driver drains older frames.
    - Each new-buffer event gives a fresh `genicam` wrapper over the same buffer, which is safe to requeue ([buffer events](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-11-09-macos-gentl-buffer-events.md)).
    - `diagnostics()` reports the stream's GenTL counters (`num_started`, `num_delivered`, `num_underrun`, and the buffers announced, queued and awaiting delivery).
- **`TLParamsLocked`** is set during acquisition and cleared after, as GenTL consumers do. Not recorded for the IDS camera through IDS's producer: its GenTL hardware tests passed (Linux 2026-10-22, Windows 2026-10-23, [ids-u3-36p0xcp.md](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/ids-u3-36p0xcp/2026-10-22-linux-asahi.md#gentl-on-linux)), but whether the node exists there wasn't noted.
- **Waits** are cut into 100 ms slices (`_WAIT_SLICE_MS`), in case `genicam` holds the GIL while waiting, as reported for Harvesters (#508).

## Chunk data

Checked on a CM3-U3-31S4C and a CM3-U3-50S5M (firmware 1.12.3.00) on the lab Mac,
2026-12-08 (probe `camera-processing_20261207`). The IDS has no chunk nodes through
Aravis. What the chunks carry, and what they showed about [#56](https://github.com/educelab/educelab-devices/issues/56), is in
[spinnaker.md](spinnaker.md#chunk-data).

- **Aravis:**

    - **Reading:** call `buffer.has_chunks()`, then use a parser from `camera.create_chunk_parser()`
        (`get_float_value(buffer, "ChunkExposureTime")` and so on).
    - **Writing `ChunkModeActive`:** it writes while acquiring. The next frames came
        complete, with trailers, before the stream was restarted.
    - **The CRC chunk can't be read.** Aravis looks for chunk ID `0x07040002`, which the
        camera doesn't send.
- **GenTL (FLIR's producer):**

    - **What the buffer reports:** `is_containing_chunk_data` and `num_chunks` (14 with
        every chunk on).
    - **Missing:** the producer doesn't implement `delivered_chunk_payload_size`
        (`DSGetBufferInfo`).
    - **Reading:** `genapi.ChunkAdapterU3V(node_map)` with `attach_buffer(raw, size)` makes
        the `Chunk*` nodes readable. genapi can't decode `ChunkPixelFormat`: its value,
        `0x01100007` (Mono16), has no entry.
    - **Writing `ChunkModeActive`:** it is read-only while acquiring.
- **Raw layout:** both backends deliver the U3V layout. Read from the end of the
    payload, each chunk is its data followed by a little-endian 32-bit ID and a 32-bit
    length.
- **Cost:** chunk mode with `ExposureTime`, `Gain`, `BlackLevel` and `Timestamp` adds 60
    bytes to a frame. Frame rate showed no measurable change, through every backend.
- **The driver** turns chunk mode on at open, before acquisition starts, so it works
    through every backend.

    - Through GenTL it makes one `ChunkAdapterU3V` per connection. It attaches each buffer with `size_filled` and detaches it once the chunks are read.
    - That path ran on hardware on 2026-12-08 (see [Hardware runs](#hardware-runs)).
- **Aravis's `get_genicam_xml()` sometimes returns bytes past the document's end.**

    - About one open in a few gave the CM3's 315 kB XML with non-UTF-8 bytes after the
        closing `</RegisterDescription>`. Cut the text there before parsing.
    - When PyGObject returns it as `str`, the decode fails first (`UnicodeDecodeError`). Fetch it again; the
        next fetch was clean.

## Geometry: ROI, binning, decimation

These are the discovery results for camera preview (`conductor/tracks/_archive/preview-mode_20261102/genicam_geometry.py`). Preview uses them (see [Preview](#preview)). The driver's use of them ran on hardware in the [2026-11-11 preview runs](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-11-11-preview.md).

- **Aravis 0.8.36 on the lab Mac** (macOS 27, Python 3.12), 2026-11-10: first with lens caps on, then lit, at fixed exposure and gain (IDS 15 ms, CM3-U3-50S5M 20305114 at 8 ms).
- **Other backends:** the same CM3 also ran through Spinnaker 4.4.0.246 and GenTL (FLIR's producer, genicam 1.6.0).
- **IDS through GenTL** (IDS peak's `ids_u3vgentlk.cti`): run on the Windows rig, Python 3.12.10, in a dim scene (mean level 3).

- **Size changes need an acquisition restart on every backend.**

    - Spinnaker and GenTL lock `Width`, `Height`, `BinningVertical` and `DecimationVertical` while the CM3 streams (`AccessException`: not writable). They write them with acquisition stopped. The stop/start took 0.12–0.14 s and the first frame came 16–164 ms later, with no incomplete frames.
    - Through Aravis, both cameras accept `Width`, `Height`, `Binning*` and `Decimation*` writes while streaming. Aravis then completes no frame at the new size: its buffers are sized for the old payload, and the frames come back `INCOMPLETE`.
    - Stopping and starting acquisition (`_acquisition_paused`) fixes it. That took 0.09–0.16 s on the CM3 and 0.11–0.42 s on the IDS. The first frame came 13–160 ms (CM3) or 70–240 ms (IDS) after it. [V]
- **IDS's producer locks everything while streaming, offsets included.**

    - Through GenTL on the IDS, `Width`, `Height`, `OffsetX`, `OffsetY`, binning, decimation, `PixelFormat` and `DeviceLinkThroughputLimit` all read as not writable during acquisition. They wrote fine paused: stop/start 0.14–0.36 s, first frame 46–141 ms later. On that combination even moving a preview needs a restart.
    - The same producer reports no frame arrival times. The camera opens without a timestamp offset and can't honor `not_before` ("can't latch its timestamp or time arrivals"). [V]
- **Offsets move while streaming** on every other combination: through all three backends on the CM3 and through Aravis on the IDS. On both cameras, `OffsetX`/`OffsetY` writes took effect with no restart.

    - The next frame came one frame period later: 11 ms on the CM3 at 70 frames/s, 160 ms on the IDS at 6.4.
    - The image shifted by exactly the 32 px written (phase correlation). [V]
- **Binning sums; decimation keeps the level.**

    - 2 × 2 binning raised the mean level 3.99× on the IDS and 3.90× on the CM3. On the CM3 alone, 4 × 4 binning gave 6.1×, saturated (the IDS bins only to 2). The IDS's mode node says `Sum` and can't be changed. The CM3 has no mode node.
    - Spinnaker and GenTL agree on the CM3 (2.9× at 2 × 2, with highlights clipped), and GenTL on the IDS (4.4× in a dim scene).
    - Decimation kept the level within 3% (0.97–1.00× on every backend).
    - A binned preview is therefore 4× brighter than the capture unless the driver divides it back down. An 8-bit binned frame saturates where the capture doesn't. Decimation needs no correction. [V]
- **Frame rate.**

    - On the CM3 the rate follows the size. Half the ROI, or 2 × 2 binning or decimation, doubled it (35.7 to 70 frames/s).
    - On the IDS the `AcquisitionFrameRate` maximum rose (6.4 to 12.5 for half the ROI, 24.8 for 2 × 2 binning, 22.5 for decimation). The rate itself stayed at 6.4 until written. [V]
- **The CM3's throughput limit shrinks with the payload and doesn't grow back.**

    - Each smaller geometry lowered `DeviceLinkThroughputLimit` and its maximum (half ROI 88.32 MB/s, 4 × 4 binning 7.36).
    - Back at full size the maximum stayed lower (120.576 instead of 180.864). That caps full frames at 23.3 frames/s instead of 35.7.
    - The camera keeps it into later sessions, as it keeps any limit ([spinnaker.md](spinnaker.md)).
    - A pixel format round trip (Mono16 then Mono8) reset the maximum and the limit to 180.864. [V]
- **Writing the limit above the shrunken maximum breaks the stream.** The camera accepted 180.864 MB/s over a 120.576 maximum. It then sent payloads that didn't match `Width` × `Height`. Aravis rejected every frame (`size-mismatch`), and reopening didn't help. Writing the limit at its maximum, or the pixel format round trip, fixed it. [V]

| | CM3-U3-50S5M | IDS U3-36P0XCP |
|---|---|---|
| `Width` / `Height` step | 8 / 2 | 12 / 2 |
| `OffsetX` / `OffsetY` step | 2 / 2 | 8 / 2 |
| Binning | `BinningVertical` 1, 2 or 4 (3 refused); `BinningHorizontal` read-only, follows it. No selector or mode node. Sums | `BinningHorizontal`/`Vertical` 1–2, `BinningSelector` `Sensor` only, mode `Sum` only (writing it fails, even paused). Sums |
| Decimation | `DecimationVertical` 1–2; `DecimationHorizontal` read-only, follows it. Keeps the level | `DecimationHorizontal`/`Vertical` 1–2, `DecimationSelector` `Sensor` only. Keeps the level |

## Preview

These rules apply on every backend. `start_preview(region, max_size)` maps onto a camera like this:

- **Nothing asked for, nothing written.** The whole sensor at full resolution is the
    capture geometry, so starting and stopping that preview doesn't touch the camera.
- **Region:** the driver writes `OffsetX`, `OffsetY`, `Width` and `Height` as the smallest
    ROI on the camera's increments that contains the region. The host crops the rest. The
    ROI's size depends only on the region's size, so moving a region writes only the offsets.
- **`max_size`:** the driver writes `DecimationVertical` (and `DecimationHorizontal` where
    it's writable) at the largest factor that still leaves `max_size` pixels. The host then
    keeps every n-th pixel. It never uses binning, which sums and would brighten the preview.
- **Restarts:** size and decimation are written with acquisition stopped. Offsets are
    written live where the camera allows it, and stopped where it doesn't (the IDS
    through IDS peak's GenTL producer).
- **After a change,** the driver drops frames stamped before it, so a frame's geometry is
    always the one it was taken with. A camera that can't time frames drops the frames
    already waiting.
- **After a live move,** the driver also drops frames from the next frame period.

    - The IDS was reading a frame out when the offsets changed, and sent it torn. It matched the
        new place 0.61 and the old place not at all. Every later frame matched 0.999.
    - With the extra frame period dropped, the first frame matched 0.999 in three of
        three moves. A dim scene had hidden this the day before. [V] (IDS through
        Aravis, 2026-11-12).
    - A camera that can't time frames waits one frame period before dropping what is
        waiting. A move by restart needs neither.
- **Stop and close** put the capture geometry back, then the throughput limit. The limit
    never goes above its maximum, and is set after a pixel format round trip if the maximum
    has shrunk.
- **Open** puts a leftover ROI or decimation back on the whole image, since a camera
    keeps them until it's power-cycled.
- **Without the nodes** (`Width`, `Height` and the offsets writable before acquisition
    starts), the camera sends whole frames and the host crops and strides them.
- **The exposure is never shortened.** The camera does shorten it by itself:

    - On the CM3 the frame rate follows the image size (`AcquisitionFrameRateAuto`
        `Continuous`), and the longest exposure is one frame period: 27.9 ms for the whole
        image, 14.2 ms for half its height or for decimation by 2, 3.2 ms for a tenth.
    - A smaller image cut a longer exposure to that (10 ms became 3.2 ms for a 0.1 region),
        and putting the whole image back left it cut.
- **On the CM3s and the IDS, the driver fits the rate instead.**

    - It holds `frame_rate` (`AUTO` by default: the fastest the exposure allows). A smaller
        image runs faster but never shorter than the exposure, and the whole image comes
        back at the exposure it had.
    - With a fixed `frame_rate` the exposure is capped at one period, which the size
        doesn't move.
    - Verified through Aravis on five CM3-U3-50S5Ms and the IDS (cm3-exposure_20261120,
        2026-11-24 to 2026-12-03).
    - The 2026-11-11 run held the whole image's rate (35.7 frames/s) instead. It kept the exposure on CM3
        `20305122` through Spinnaker, Aravis and FLIR's GenTL producer [V].
- **On other cameras,** the driver leaves the rate to the camera and re-reads the
    exposure after a size change. If the camera cut it, the driver puts the whole image
    back and has the host crop and stride whole frames. Unit-tested only: no camera
    here needs it.
- **With auto exposure on,** the exposure is the camera's, and the driver leaves it.
    With `frame_rate` at `AUTO`, the driver switches a CM3's rate off. In preview it lowers the
    throughput limit until auto exposure reaches as far as in a capture
    ([spinnaker.md](spinnaker.md#settings)).
- **Preview never raises the throughput limit.** With its rate off, a CM3 raises its own
    limit to the limit's maximum when the image size or decimation is written (80.38 to
    176.96 MB/s, 2026-12-04). The driver lowers it back to the one set.

To try it, run `el-devices genicam --preview [FRAMES] --region X,Y,W,H --max-size PIXELS`
(also available on `el-devices spinnaker`). It previews each camera after its captures
and prints the geometry applied, the start and stop times and the frame rate.

## Sharing a USB link

Cameras on one hub share its upstream link. A USB 3 (5 Gbit/s) link carried about 380–430 MB/s on the lab rigs. A free-running camera sends every frame whether or not anyone captures. Uncapped cameras together can therefore ask for far more than the link carries: five CM3-U3-50S5M at their Mono16 maximum of 190.9 MB/s ask for about 950 MB/s (Mono8's maximum is 180.864).

**Cap each camera's `throughput_limit` so the caps add up to about 400 MB/s per link.** For the lab rig's five CM3-U3-50S5M on one Acroname hub, that is **80 MB/s each** (the camera keeps 80.384, its nearest step):

```python
camera.set_setting("pixel_format", "Mono16")
camera.set_setting("throughput_limit", 80)  # after pixel_format: see below
```

- **Set it after `pixel_format`.** Changing the CM3-U3-50S5M's pixel format resets its limit to the new format's maximum (Mono16 → Mono8 read back 180.864). Writing the format it already has, exposure, or gain leaves the limit alone. Reapply the cap after every format change. [V 2026-10-29]
- **Don't set it much lower.** A cap well under the share slows captures, because each frame takes longer to send. At 70 MB/s a 10 MB Mono16 frame takes about 143 ms. [V]
- **Don't set it much higher.** Above the share, cameras send malformed frames (missing or unparseable trailers). They come back incomplete and cost a retry. [V]
- **The link doesn't split evenly at 80 MB/s each.**

    - Through GenTL at Mono8, five cameras together streamed less than five caps: 284–288 MB/s on the lab Mac and 286–345 MB/s on the Windows rig (frame-ID rates).
    - Two cameras held their cap while others got 40–55 MB/s, with no incomplete frames.
    - Spinnaker on the Windows rig carried 331–341 MB/s. [V 2026-11-09, [details](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-11-09-windows-gentl-stall.md)]
    - **At a 64 MB/s cap, every camera gets the same rate, but captures are slower.** The camera keeps 65.312. Every camera got its full cap, 326.5 MB/s together in all 10 runs. The all-camera capture median rose from 125–139 ms to 154 ms. So 80 MB/s is faster at Mono8, and 64 MB/s gives every camera the same rate. [V 2026-11-09]
    - **At Mono16 the gap is wider.** At 80 MB/s, three cameras got 80.4 MB/s and two got exactly half, 40.2 (321.6 MB/s together). At 64 MB/s (kept as 60.288 at Mono16) all five got 60.3 (301.5 together), but the all-camera median rose from 250 ms to 333 ms. Ten runs each, all clean, no incomplete frames. [V 2026-11-09]
    - **Keep 80 MB/s unless every camera needs the same rate.** The one stall on the rig ([Hazards](#hazards)) isn't tied to the cap: 130 later runs at 80 didn't stall, and it followed a USB 2 enumeration and replug. A lower cap isn't a margin either: five cameras at 65.312 come to 326.5 MB/s, within the 322–345 MB/s the link carried at Mono8. [I]
- **The format sets what a camera asks.**

    - The limit's maximum is the format's. On the CM3-U3-31S4C it runs from 117.216 MB/s in Mono8 to 198.24 in RGB8 and YCbCr8, which carry 3 bytes per pixel (9.4 MB per 2048 × 1536 frame; [spinnaker.md](spinnaker.md#pixel-formats)).
    - A color camera previewing in RGB8 asks for about three times what it does in BayerRG8 for the same frame. Cap it as for any other format. [V 2026-11-19]
- **Other numbers of cameras or links:** divide about 400 MB/s by the cameras on each link and round down to the camera's step. Check the result with the [Manual check](#manual-check). Each camera's step and range are in its `setting("throughput_limit")`.
- **The IDS's maximum doesn't fit beside another streaming camera.** With one CM3-U3-50S5M free-running at 80 on the lab Mac, nearly every IDS frame came in `size-mismatch` at 280 or 300 MB/s. At 240 MB/s and below, none did. The IDS's minimum is 108 MB/s in Mono8, above an 80 MB/s share. [V 2026-11-23]
- **Give the IDS less than an even share beside other cameras.** Three cameras at an even 400 MB/s overran the link.

    - The IDS, a CM3-U3-31S4C and a CM3-U3-50S5M were all streaming, each capped near 133 MB/s (134.0, 133.056 and 135.648).
    - The IDS still got runs of `size-mismatch` frames (165 in a 13-minute dark-frame run), and its room-light captures timed out. Alone, it was clean. [V 2026-12-08]
- **Moving a triggered CM3's cap between frames can brighten its next frame.** Lowering the cap and raising it back with no frame between puts the CM3 in its bright state ([spinnaker.md](spinnaker.md#hazards)). [V 2026-11-23]

This table is from five CM3-U3-50S5M at 20 ms exposure through `AravisCamera` (async) on the lab Mac. Each round captured from all five in parallel with `not_before = now`; 30 rounds (2026-10-29, [details](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-29-macos-aravis-five-cameras.md)). [V]

| Cap per camera | Mono16 round median | Mono16 incomplete frames | Mono8 round median | Mono8 incomplete frames |
|---|---|---|---|---|
| none (190.9 MB/s) | 419–435 ms | 142 | 139–150 ms | 0 |
| 90.432 MB/s | 359 ms | 17 | 177 ms | 0 |
| **80.384 MB/s** | **251 ms** | **0** | **124 ms** | **0** |
| 70.336 MB/s | 428 ms | not counted | not run | not run |

Spinnaker agrees. On the same rig, an 80 MB/s cap removed the missing trailers there too, and its all-camera Mono16 capture median was 249 ms ([spinnaker.md](spinnaker.md), USB topology). Uncapped, five cameras through Spinnaker took 286 ms a round.

## Timing

- `AravisCamera.discover()` takes about a second, the cost of `Aravis.update_device_list()` ([Measured timing](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-22-lab-mac-without-camera.md#measured-timing)). Opening a camera usually doesn't pay it. [V]
- GenTL enumeration waits up to 500 ms per interface and device list (`_LIST_TIMEOUT_MS`). That figure is a loose guess. [I]
- Capture rates through each backend for the CM3-U3-50S5M are in the [Hardware runs](#hardware-runs). For the IDS camera, see its page.

## Unknowns

- **On IDS's GenTL producer,** none of these was recorded: the `StreamBufferHandlingMode`
    node on its data stream, `TLParamsLocked` on the IDS camera, and which exception a
    camera held by another process raises (the IDS page says only that the driver reports
    `DeviceBusy`). A GenTL hardware run on the IDS that logs them would settle it.
- **Why Aravis's newest-only callback met half the stale frames** of Spinnaker and GenTL,
    and captured about 50% faster, on the same CM3-U3-50S5M
    ([comparison](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-22-cm3-u3-50s5m-three-backends.md)).
- **Why a CM3's trailer is malformed on an oversubscribed link.** It happens in both USB
    modes and only with the link oversubscribed. Aravis can't print a packet's bytes, so
    what the camera sent in place of its trailer wasn't seen
    ([2026-10-29](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-29-macos-aravis-five-cameras.md)).

## Hardware runs

Each run is in its own file in
[`docs/evidence/usb3-vision/`](https://github.com/educelab/educelab-devices/tree/main/docs/evidence/usb3-vision),
in date order. The research behind the setup steps and the drivers is in
[research notes](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-21-research-notes.md).

- [2026-10-22: Aravis and genicam on a lab Mac, without a camera](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-22-lab-mac-without-camera.md)
- [2026-10-22: Aravis on macOS, first hardware runs (CM3-U3-50S5M)](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-22-macos-aravis.md)
- [2026-10-22: GenTL on macOS, through Spinnaker's producer](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-22-macos-gentl.md)
- [2026-10-22: GenTL on Windows, and the coarse clock](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-22-windows-gentl.md)
- [2026-10-22: the IDS camera on Fedora Asahi, and IDS's proxy producer](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-22-linux-asahi-ids.md)
- [2026-10-22: CM3-U3-50S5M, three backends compared](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-22-cm3-u3-50s5m-three-backends.md)
- [2026-10-23: Aravis on Fedora, usbfs memory and stream restarts](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-23-linux-fedora-aravis.md)
- [2026-10-29: five cameras through Aravis, sync against async](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-10-29-macos-aravis-five-cameras.md)
- [2026-11-09: GenTL buffer events on macOS (#32)](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-11-09-macos-gentl-buffer-events.md)
- [2026-11-09: GenTL stall runs on Windows, five cameras](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-11-09-windows-gentl-stall.md)
- [2026-11-11 to 16: preview hardware tests, macOS and Windows](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-11-11-preview.md)
- [2026-11-19: CM3-U3-31S4C, three backends](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-11-19-cm3-u3-31s4c-three-backends.md)
- [2026-12-03: timing contract on macOS](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-12-03-macos-timing.md)
- [2026-12-04: review fixes on macOS](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-12-04-macos-review-fixes.md)
- [2026-12-08: processing, black level and chunks](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/usb3-vision/2026-12-08-macos-processing.md)

The CM3-U3-50S5M's runs through Spinnaker are listed in [spinnaker.md](spinnaker.md#hardware-runs), and the IDS camera's in [ids-u3-36p0xcp.md](ids-u3-36p0xcp.md).
