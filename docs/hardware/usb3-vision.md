# USB3 Vision cameras (Aravis and GenTL)

Hardware notes for USB3 Vision cameras that you reach through `AravisCamera` (`educelab.devices.cameras.aravis`) or `GenTLCamera` (`educelab.devices.cameras.gentl`). These are the lab's generic GenICam frame-camera drivers. Both share their behavior with `SpinnakerCamera` through `GenICamCamera` ([ADR 0006](../adr/0006-genicam-cameras-share-a-core.md)), so a camera behaves the same whichever library reaches it.

If you own one of these cameras, start with the first section: what to do first and what to expect. The hazards, measurements and run logs follow. Each camera model has its own page:

- IDS U3-36P0XCP-M-GL: [ids-u3-36p0xcp.md](ids-u3-36p0xcp.md)
- FLIR Chameleon3 CM3-U3-50S5M: [spinnaker.md](spinnaker.md), with its runs through these drivers [below](#hardware-runs)

Tags: **[V]** verified against a primary source (source file, official doc, formula, PyPI metadata) or tested on a lab Mac (macOS 27, arm64, Homebrew). **[I]** inferred or taken from secondary sources, which makes it a hazard until checked on hardware (see [README](README.md#how-sure-we-are)).

## Start here

1. **Install the backend you need.** The setup pages are linked under [The drivers](#the-drivers).
2. **Open a camera by the serial its backend lists.** FLIR serials differ between Aravis and GenTL ([The drivers](#the-drivers)).
3. **Use one backend per camera per machine,** especially on Windows ([Backends](#backends)).
4. **Check the camera** with `el-devices genicam --backend aravis|gentl` ([Manual check](#manual-check)).
5. **With several cameras on one USB link, set each camera's `throughput_limit`** after `pixel_format` ([Sharing a USB link](#sharing-a-usb-link)). On Linux, also raise `usbfs_memory_mb` ([Hazards](#hazards)).

If a stream goes quiet, see [A stalled stream](../cameras/genicam.md#a-stalled-stream) and [Hazards](#hazards).

## How this page is laid out

From [How the drivers differ](#how-the-drivers-differ-from-aravis-and-gentl) on, the page covers what the drivers add to Aravis and GenTL, then [Chunk data](#chunk-data), [Geometry](#geometry-roi-binning-decimation), [Preview](#preview), [Timing](#timing) and [Sharing a USB link](#sharing-a-usb-link). [Checked on a lab Mac, without a camera](#checked-on-a-lab-mac-without-a-camera) holds the checks that needed no hardware. The logs of each hardware run ([Hardware runs](#hardware-runs)) and the [research notes](#research-notes) behind the setup steps come last.

## The drivers

- **Addressing.** Open a camera by the serial number its backend's `discover()` lists. Aravis lists a FLIR camera by its USB serial (`0135BAD4`). GenTL and Spinnaker list FLIR's decimal serial (`20298452`). IDS cameras report the same serial everywhere. After open, `info.serial_number` is always the camera's own `DeviceSerialNumber`, so code that maps saved settings to cameras sees the same serial from every backend. [V]
- **Installing.** Install Aravis and PyGObject by hand, like PySpin. GenTL needs the `[gentl]` extra (which installs `genicam`) and a vendor producer listed in `GENICAM_GENTL64_PATH`. An entry there can be a folder, where every `.cti` file is loaded, or a `.cti` file. For IDS peak on Linux, name `ids_u3vgentl.cti` itself: its folder also holds a proxy producer that breaks opening ([IDS's proxy producer](#2026-10-22-linux-fedora-on-asahi-arm64-gentl-and-aravis)). Both drivers import their library only when used, and point to this page when it's missing. [V]

    - Aravis setup: [macOS](../setup/macos.md#aravis), [Fedora](../setup/fedora.md#aravis), [Ubuntu](../setup/ubuntu.md#aravis).
    - GenTL setup: [macOS](../setup/macos.md#gentl), [Fedora](../setup/fedora.md#gentl), [Ubuntu](../setup/ubuntu.md#gentl), [Windows](../setup/windows.md#gentl).
    - What the steps rest on is in the research notes, sections [1](#1-aravis--pygobject-on-macos-homebrew-apple-silicon), [2](#2-aravis--pygobject-on-linux-ubuntu-2404-noble) and [4](#4-ids-peak-gentl-producer).
- **What frames carry.** Every frame's metadata includes `bit_depth` (significant bits per value: 8, 10 or 16) and `timestamp_source`. `timestamp_source` is `"latch"` when the time comes from the camera's timestamp latch. It is `"arrival"` when it is the time the frame reached the host (cameras without a latch). It is `"trigger"` for a triggered frame dated by its trigger (see [ids-u3-36p0xcp.md](ids-u3-36p0xcp.md#timestamps)). [V]

## Backends

| OS | Aravis 0.8 (PyGObject) | GenTL (`genicam` + a vendor `.cti`) |
|---|---|---|
| macOS arm64 | Yes: Homebrew `aravis` + pip PyGObject. Verified with IDS and FLIR cameras. | FLIR cameras only, through Spinnaker's producer (verified). IDS has no macOS producer. |
| Linux x86_64/arm64 | Yes: apt `gir1.2-aravis-0.8` or a source build, + udev rule + usbfs memory. Verified on Fedora with Aravis built from source: the IDS camera, and a CM3-U3-50S5M passing every hardware test (2026-10-23, [below](#2026-10-23-linux-fedora-aravis)). pgs-scan ran five CM3-U3-50S5Ms through it on Fedora Asahi (2026-12-04, [spinnaker.md](spinnaker.md#settings)). | Yes: IDS peak's `ids_u3vgentl.cti`. Verified with the IDS camera on Fedora. |
| Windows | Only through MSYS2 (not pip-friendly), and it conflicts with IDS's driver. | Yes, verified on hardware: the IDS camera through IDS peak's `ids_u3vgentlk.cti` (2026-10-23, [ids-u3-36p0xcp.md](ids-u3-36p0xcp.md#last-run)), and CM3-U3-50S5Ms through FLIR's producer (from 2026-10-22; all five on the Windows rig, 2026-11-09 and 2026-11-11, [below](#2026-11-09-windows-gentl-five-cameras-stall-runs)). |

- Use one backend per camera per machine, especially on Windows, where a USB device's driver binding is exclusive. [I]
- A vendor's producer opens only that vendor's cameras (IDS's says so; FLIR's lists only FLIR cameras). Aravis opens any USB3 Vision camera. [V]
- GenTL buffers carry no host arrival time. A camera without a timestamp latch can't be timed through GenTL, so the driver refuses `not_before` on it. Aravis times such cameras by frame arrival. [V from the driver]
- Each backend's connection says whether it reports arrival times (`times_arrivals`), so opening a camera that can't be timed doesn't wait for a frame it can't use. Aravis reports them; GenTL and PySpin report none. [V from the driver]

## Hazards

- **Aravis sync USB mode** is not safe on any OS; the driver uses async everywhere.

    - On Linux it can't keep up with a full-resolution stream. With the IDS camera on Fedora (arm64), `arv-camera-test-0.8` in sync mode reported six or more errors, and the driver got only incomplete frames; async streamed cleanly. Sync mode keeps a single 1 MiB transfer in flight (`arvuvstream.c`), which is the likely reason. [V for the symptoms, 2026-10-22; I for the reason]
    - On a shared link it loses cameras for good. When a camera sends a 32-byte packet where its trailer belongs that doesn't parse as one, the sync loop (`arv_uv_stream_thread_sync`) files it as image data and asks for a 48-byte trailer. The next frame's 52-byte leader overflows that read (`LIBUSB_ERROR_OVERFLOW`), the stream endpoint halts, and every later read fails with `LIBUSB_ERROR_PIPE`. The loop never clears the halt, so the camera completes no frame and returns no buffer, not even an incomplete one, until its stream is recreated. Async mode drops that one frame ("Unexpected packet type (was expecting trailer packet)") and goes on. See [2026-10-29](#2026-10-29-macos-aravis-five-cameras-at-mono16). [V]
- **Aravis async USB mode on macOS, before the drain.** Closing the IDS camera once hung forever in `arv_uv_stream_finalize`, and a later session got only `missing-packets` frames until a power cycle. That was before the driver waited for an async stream to go quiet before dropping it (next point). With the wait, 20 open/capture/close cycles on the IDS camera and a CM3-U3-50S5M, and both cameras' hardware tests, ran without a hang or a bad frame afterwards. [V on the IDS camera, 2026-10-22; V for the fix, 2026-10-29]

    - **Still possible.** The wait makes sure no frame is in flight when the stream is dropped; it doesn't change Aravis. Finalizing an async stream still cancels its pending transfers, and the deadlock came from the stream thread waiting on cancellations only it completes. If a camera is still sending when the drain gives up (the driver logs "still sending ... dropping the stream anyway"), the hang can come back, and `close()` has no timeout. Recovery is a power cycle (`el-devices hub cycle <port>`). [I]
- **Aravis async mode loses a buffer returned too soon.** A buffer pushed back to the stream within about a millisecond of its frame completing never comes back, with no failure or underrun counted. Only small frames are read that fast, so a preview of a small region stopped once all `BUFFER_COUNT` buffers were gone: within 1–10 s on the IDS at 648 × 388 and below (up to 251 kB a frame) and on the CM3-U3-50S5M at 496 × 412 and below, at any frame rate. Frames before the stall grew with the buffer count (about 150 with 4, 340 with 16, 500–760 with 64), grabbing slowly never stalled, and sync mode never stalled. Holding each buffer 0.5 ms before returning it streamed 30 s clean in 12 of 12 runs, so the driver rests each one `BUFFER_REST_S` (2 ms) first; with that, seven sizes on the two cameras streamed 40 s each at full rate. Where in Aravis the buffer goes is unknown. [V] (Aravis 0.8.36, macOS, 2026-11-12)
- **Dropping an async Aravis stream mid-frame.** After AcquisitionStop, the CM3-U3-50S5M still sends the frame it's on. When the driver dropped the stream straight away, Aravis cancelled the transfers part-way, and on Linux every later transfer failed with `LIBUSB_TRANSFER_ERROR`: only `missing-packets` frames, through reopening, until a power cycle. In async mode the driver now waits after a stop until the stream has received nothing for one exposure plus 50 ms, capped at 2 s plus one exposure. The IDS camera showed no such problem. [V 2026-10-23, below]
- **`TLParamsLocked` through Aravis.** Setting it wedged the IDS camera until a power cycle. [V]
- **A free-running camera that stops sending.** Once, through FLIR's GenTL producer on the Windows rig, one of five capped CM3-U3-50S5M sent 3 frames and then nothing until it was closed; a new process opened it fine. It couldn't be made to happen again in 90 runs, and the cause is unknown: most likely the camera or its link (it had just come up at USB 2 and been replugged), not the host's buffers. The core now raises `StreamStalled` with the camera's counters when a free-running capture gets no frame at all, warns at open about a link slower than USB 3, and offers `restart_acquisition()`, which cleared a forced stall on the rig; what to try is in [A stalled stream](../cameras/genicam.md#a-stalled-stream). See [2026-11-09](#2026-11-09-windows-gentl-five-cameras-stall-runs). [V for the stall; I for the cause]
- **Several cameras on one USB link.** Uncapped, they send malformed frames, and under the old sync mode they lost cameras outright. See [Sharing a USB link](#sharing-a-usb-link) for the cap. [V]
- **Windows driver binding.** IDS peak's kernel driver claims IDS cameras. While it's installed, nothing libusb-based (Aravis) can open them. [I]
- **Linux usbfs memory.** The kernel's 16 MB default is less than one 20 MP frame. On Fedora at that default, the three-camera test got only incomplete frames, and raising `usbfs_memory_mb` to 1000 fixed it ([2026-10-23](#2026-10-23-linux-fedora-aravis)). [V] Background in section [2](#usbfs-memory); setup steps: [Fedora](../setup/fedora.md#machine-prep), [Ubuntu](../setup/ubuntu.md#machine-prep).

## Manual check

`el-devices genicam --backend aravis|gentl` lists the cameras through the chosen backend, then captures from them all at once. It reports:

- latency, and exposure start (for cameras that can be timed; others are captured without `not_before`);
- dropped frames, bit depth, how frames were timed, and USB bandwidth;
- each camera's `link_speed`, and at the end of its report the `diagnostics()` counters;
- through GenTL, the frame rate the producer received (`frames_started` over the run), to check the frame-ID streaming rate against.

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

    - Before Python 3.13, `time.time()` on Windows ticks every 15.6 ms. That threw the latched timestamp offset off by up to 8 ms (see the Windows run below).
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
- **One lock** surrounds all Aravis calls, since Aravis isn't thread safe (section [3](#3-aravis-python-api-essentials-08x-through-gi), Thread safety).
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
    - Each new-buffer event gives a fresh `genicam` wrapper over the same buffer, which is safe to requeue ([GenTL on macOS](#gentl-on-macos)).
    - `diagnostics()` reports the stream's GenTL counters (`num_started`, `num_delivered`, `num_underrun`, and the buffers announced, queued and awaiting delivery).
- **`TLParamsLocked`** is set during acquisition and cleared after, as GenTL consumers do. Not recorded for the IDS camera through IDS's producer: its GenTL hardware tests passed (Linux 2026-10-22, Windows 2026-10-23, [ids-u3-36p0xcp.md](ids-u3-36p0xcp.md#gentl-on-linux)), but whether the node exists there wasn't noted.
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

These are the discovery results for camera preview (`conductor/tracks/_archive/preview-mode_20261102/genicam_geometry.py`). Preview uses them (see [Preview](#preview)). The driver's use of them ran on hardware in the [2026-11-11 preview runs](#2026-11-11-preview-macos-and-windows).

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

## Timing

- `AravisCamera.discover()` takes about a second, the cost of `Aravis.update_device_list()` ([Measured timing](#measured-timing)). Opening a camera usually doesn't pay it. [V]
- GenTL enumeration waits up to 500 ms per interface and device list (`_LIST_TIMEOUT_MS`). That figure is a loose guess. [I]
- Capture rates through each backend for the CM3-U3-50S5M are in the [Hardware runs](#hardware-runs). For the IDS camera, see its page.

## Sharing a USB link

Cameras on one hub share its upstream link. A USB 3 (5 Gbit/s) link carried about 380–430 MB/s on the lab rigs. A free-running camera sends every frame whether or not anyone captures. Uncapped cameras together can therefore ask for far more than the link carries: five CM3-U3-50S5M at their 190.9 MB/s maximum ask for about 950 MB/s.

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
    - Spinnaker on the Windows rig carried 331–341 MB/s. [V 2026-11-09, [details](#2026-11-09-windows-gentl-five-cameras-stall-runs)]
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

This table is from five CM3-U3-50S5M at 20 ms exposure through `AravisCamera` (async) on the lab Mac. Each round captured from all five in parallel with `not_before = now`; 30 rounds (2026-10-29, [details](#2026-10-29-macos-aravis-five-cameras-at-mono16)). [V]

| Cap per camera | Mono16 round median | Mono16 incomplete frames | Mono8 round median | Mono8 incomplete frames |
|---|---|---|---|---|
| none (190.9 MB/s) | 419–435 ms | 142 | 139–150 ms | 0 |
| 90.432 MB/s | 359 ms | 17 | 177 ms | 0 |
| **80.384 MB/s** | **251 ms** | **0** | **124 ms** | **0** |
| 70.336 MB/s | 428 ms | not counted | not run | not run |

Spinnaker agrees. On the same rig, an 80 MB/s cap removed the missing trailers there too, and its all-camera Mono16 capture median was 249 ms ([spinnaker.md](spinnaker.md), USB topology). Uncapped, five cameras through Spinnaker took 286 ms a round.

## Checked on a lab Mac, without a camera

This section covers Aravis 0.8.36 (Homebrew), PyGObject 3.58.1 and pycairo 1.29.2 built into the project venv (Python 3.15, macOS 27, arm64), 2026-10-22. [V] for everything here, on that machine.

### Install

- With Homebrew's `aravis`, `pkgconf`, `cairo`, `glib` and `gobject-introspection` present, `pip install pycairo` and then `pip install PyGObject` built and installed with no environment variables. `gi.require_version("Aravis", "0.8")` found the typelib in `/opt/homebrew/lib/girepository-1.0`.
- `tests/test_fake_aravis.py` passes against the real module. The fake's method names, the PFNC pixel-format codes in `cameras/aravis.py`, and the buffer-status and error enums all match.

### Measured timing

- `Aravis.update_device_list()` takes about **1.0 s** every call (measured twice). Opening a camera by ID (`Aravis.Camera.new`) takes about 3 ms. The time goes on GigE Vision discovery, which runs even with no network cameras.
- The driver therefore opens cameras from the last listing. It updates the list only when the serial isn't in it, or when opening a stale entry fails.
- `discover()` always updates, so it always costs about a second.

### Aravis's simulated camera

Aravis ships a simulated camera on its "Fake" interface (`Aravis.enable_interface("Fake")`, ID `Fake_1`, serial `1`). `tests/test_aravis_library.py` drives `AravisCamera` through the real library with it. It showed:

- The camera names exposure **`ExposureTimeAbs`**, the pre-SFNC-2.0 name, and has no `ExposureTime`. The core now falls back to `ExposureTimeAbs`, as it does for `TimestampLatchValue`. Some older real cameras use that name too.
- It has no `TimestampLatch`, `Gain`, `ExposureAuto`, `DeviceFirmwareVersion` or throughput nodes. The driver leaves those settings out.
- Without the latch, the timestamp offset now comes from frame arrivals, and `not_before` works (`test_without_a_timestamp_latch_frame_arrivals_set_the_offset`).
- `get_feature_access_mode()` returns an `Aravis.GcAccessMode`, and `get_data()` returns `bytes`.
- Every pixel format it offers captured with the right shape and dtype (Mono8/16, RGB8, four Bayer 8-bit). The driver allocated new buffers for the larger RGB8 and Mono16 payloads.
- The software trigger primed in about 38 ms.
- A second `Camera.new` on the same simulated camera succeeds. Busy detection (`DeviceBusy`) can therefore only be checked on a real USB camera (`test_a_second_open_of_the_same_camera_is_busy`).

### genicam's genapi, without a producer

This section covers genicam 1.6.0 in a Python 3.12 venv on the same Mac, 2026-10-22. It used a hand-written camera XML served through a stand-in port (`tests/test_gentl_library.py`). [V] for each point below:

- `NodeMap.get_node(name)` returns a typed node (`IFloat`, `IInteger`, `IEnumeration`, `ICommand`, `IString`). A missing node raises `genapi.LogicalErrorException` ("Node not existing"). `has_node()` doesn't raise.
- `get_access_mode()` returns `genapi.EAccessMode` (`RO` = 3, `RW` = 4) and follows `pIsLocked`. A float locked by an auto mode reads as `RO`.
- Writing a locked or read-only node raises `genapi.AccessException`. An unknown enum entry raises `genapi.InvalidArgumentException`. Both derive from `genapi.GenericException`, which is a different class from `gentl.GenericException`.
- `IEnumeration.symbolics` leaves out entries whose `pIsAvailable` is false, so the driver's enum choices are the available ones.
- XML loaded with `load_xml_from_string`, from a `local:` URL (NUL-padded, or zipped), works with a `genapi.AbstractPort` subclass passed to `connect()`.
- `gentl.BufferToken` accepts a `bytearray`.

The GenTL hardware run on FLIR's producer checked the stream lifecycle, `TLParamsLocked` and `timestamp_ns` ([GenTL on macOS](#gentl-on-macos)). On IDS's producer, busy detection worked (Linux, 2026-10-22; [ids-u3-36p0xcp.md](ids-u3-36p0xcp.md#gentl-on-linux)). Not recorded for IDS's producer:

- the `StreamBufferHandlingMode` node on IDS's data stream
- `TLParamsLocked` on the IDS camera
- which exception a camera held by another process raises (the IDS page says only that the driver reports `DeviceBusy`)

## Hardware runs

The entries are not in strict date order: the 2026-10-22 Mac runs come first, then 2026-12-08 back to 2026-11-09, then the earlier Windows, Linux and Aravis runs, then the three-backend comparisons. Each heading carries its date.

### 2026-10-22, macOS, Aravis 0.8.36

These runs used the lab Mac with five Chameleon3 CM3-U3-50S5M cameras and one IDS camera, through `tests/test_aravis_hardware.py`.

The IDS camera's results, from the first session (8 of 23 passed) to all passing, are in [ids-u3-36p0xcp.md](ids-u3-36p0xcp.md). What they taught about Aravis itself is in [How the drivers differ](#how-the-drivers-differ-from-aravis-and-gentl) and [Hazards](#hazards).

**CM3-U3-50S5M** (serial `0135BAD4` in Aravis, `20298452` in Spinnaker; firmware `1.12.3.00`), Python 3.12 (`aravis-test-flir-1.log`): 20 of 23 passed. All 23 pass after these fixes, each verified on this unit:

- **Serial numbers differ between libraries.** Aravis lists FLIR cameras by their USB serial (`0135BAD4`, also the end of the address `1E100135BAD4`), not FLIR's decimal serial number. Address a camera by the serial its own backend's `discover()` reports.
- **Locks.** `get_feature_access_mode()` ignores `pIsLocked`. `ExposureTime` read as RW under `ExposureAuto = Continuous`, while `is_locked()` was true. The driver now checks `is_locked()` (Aravis's `arv_gc_feature_node_get_actual_access_mode` never consults the lock).
- **Range check.** With Aravis's range check on, writing Mono16 failed: "Value '17825799' greater than allowed maximum '17301505'". The camera's XML gives the register behind `PixelFormat` a maximum of Mono8's code.

    - With the check off, Mono16 writes and captures.
    - The driver leaves the check off, since the core already checks ranges. The camera then accepts an out-of-range exposure write without error.
- **Changing the payload.** Making a new stream before the old one was finalized sometimes left the new stream with no frames (2 runs in 3). Finalizing a stream disables the camera's stream channel. The driver now drops the old stream first. Mono8 → Mono16 → Mono8 then captured every time.
- **Newest only.**

    - Before the stream callback, a capture after a 1 s pause got a frame exposed 972 ms before the call. The buffers had filled, and Aravis dropped the newer frames.
    - With the callback recycling older frames as new ones land, 300 `not_before` captures met 301 stale frames rather than 599. The capture rate rose from 11.9 to 17.8 per second.
- **Releasing the camera.** A buffer left in a failed test's traceback kept the stream, and with it the USB interface, after close. Reopening then failed with `LIBUSB_ERROR_ACCESS`. Buffers now reach the stream only through their connection.
- **Timestamps.** The offset spread over 5 measurements was 6 µs. The buffer's arrival time minus the device stamp was 0.8 ms on all 10 frames, at 27.9 ms exposure.

    - Aravis takes the arrival time when the frame's leader packet arrives (`arvuvstream.c`), so the camera stamps the frame just before sending it.
    - That fits the stamp marking the end of exposure, as with Spinnaker.
- **Software trigger.** Switching to software trigger took 1.1 s, with a 57 ms turnaround. Triggered exposures began 0.7–1.0 ms after the request (one at 57 ms), against 2–3 ms through Spinnaker.
- **Missing nodes.** There is no `AcquisitionResultingFrameRate` through Aravis (`AcquisitionFrameRate` exists). `PixelFormat` also offers `Mono12Packed` and `Mono12p`, which the driver couldn't shape then (it does now; [spinnaker.md](spinnaker.md#pixel-formats)).

### GenTL on macOS

Spinnaker installs a GenTL producer on macOS, in `/usr/local/lib/spinnaker-gentl`, and sets `GENICAM_GENTL64_PATH` to it. Through it, `genicam` lists the five CM3-U3-50S5M cameras by FLIR serial number, with addresses like `USB\VID_1E10&SRL_0135D4E2`. [V] So a macOS GenTL producer does exist, for FLIR cameras. The finding that there's no macOS producer (section 6) holds only for IDS cameras.

**CM3-U3-50S5M through it** (`20298452`, Python 3.12, genicam 1.6.0, 2026-10-22): all 23 GenTL hardware tests passed after two fixes. [V] for each point below, on this unit:

- **Buffer memory.** `DSAnnounceBuffer` refuses a `bytearray` ("Parameter not valid or out of range") and accepts `bytes`, as Harvesters uses. The driver now announces `bytes` objects, which the producer fills in place.
- **Opening twice.** The producer lets one process open a camera it already has open. The driver now refuses that itself, with `DeviceBusy`, so a leftover second instance can no longer stream behind the first.
- **Things that work as expected.**

    - `DataStream.buffer_alignment` raises `NotImplementedException`.
    - `defines_payload_size()` is true.
    - The payload is 5,013,504 bytes for Mono8 at 2448 × 2048.
    - `buffer_announce_min` is 2.
- **Timestamps.** Node `Timestamp`, with an offset spread of 2 µs over 5 measurements.
- **Captures.** 300 `not_before` captures met 600 stale frames, at 11.9 captures per second, which matches Spinnaker. After a 1 s pause the frame taken was exposed 78 ms before the call, so the stream keeps only the newest frame.
- **Software trigger.** Switching to software trigger took 1.27 s, with a 59 ms turnaround. Exposures began 2.2–3.1 ms after the request (median 3.1), with one outlier at 115.9 ms.
- **Ranges.** genapi refuses an out-of-range exposure write itself (`OutOfRangeException`).

**Buffer events** (`20305122`, macOS 27.0.1, Spinnaker 4.4.0.246, Python 3.13, genicam 1.6.0, 2026-11-09), probed for the stall in [issue #32](https://github.com/educelab/educelab-devices/issues/32). [V] for each point below, on this unit:

- **`EventManagerNewBuffer.buffer` is a new wrapper on every read**, even read twice without an update, and is never the object `announce_buffer` returned.

    - Each wrapper stays bound to its own buffer. Four wrappers held across later updates kept their contexts (2, 3, 0, 1) and frame IDs (34–37).
    - Requeueing a wrapper returns its buffer to the input pool. Compare buffers by `context`, never by identity.
- **`NewestOnly` leaves at most one frame waiting** (`num_awaiting_delivery` 1, one event queued), however long the host waits. In 30 grabs 250 ms apart, `grab()` never found an older frame to requeue, and all four buffers were queued again after each.
- **Holding every buffer starves the stream.** With all four held, no event came in 1 s, and `num_underrun` stayed 0.
- **Link nodes.**

    - There is no `DeviceLinkSpeed` or `DeviceLinkCurrentThroughput`. The camera names its speed in `U3VCurrentSpeed` (SuperSpeed on `20305122` and `20305113`), and the producer's device node map in `DeviceCurrentSpeed`. `link_speed` reads the former as 625 MB/s.
    - `DeviceMaxThroughput` is 180.864 MB/s.
    - The camera also counts `TransmitFailureCount` (0 on both, reset by `TransmitFailureCountReset`) and `USB3LinkRecoveryCount` (6 and 1). `20305122`'s count rose from 5 to 6 between two opens a minute apart, so it may count reconnects as well as errors.
- **The report, five cameras** (`el-devices genicam --backend gentl --pixel-format Mono8 --exposure min --throughput-limit 80 --frames 100`, twice): 100/100 from every camera, no stall.

    - The producer's received rate (`frames_started` over the run) matched the frame-ID streaming rate on every camera (for example 8.7 and 8.8, 15.0 and 15.0 frames/s). Frame IDs therefore count every frame sent through this producer.
    - `USB3LinkRecoveryCount` rose by one at each open (`20305122`: 6, 7, 8) and never during a run. Only a rise during a run points at the link.
    - `underruns` and `transmit_failures` stayed 0.
    - `frames_delivered` can exceed the captures (199 for 100), since the core discards stale frames.
- **Stream counters.** `num_started` follows the frame ID (frame 7 at 8 started), so it counts every frame the producer received, including those `NewestOnly` discarded. `num_delivered` counts only frames handed to the host.

Loading the producer makes genicam print five lines such as "GenTL producer does not implement DSGetNumFlows" to stderr, one for each optional GenTL 1.6 function the producer lacks. They are harmless. The driver logs them at debug level instead of letting them reach the console.

### 2026-12-08, macOS, processing, black level and chunks (camera-processing_20261207)

These runs used the lab Mac (Python 3.12.15, Aravis 0.8.36, Spinnaker 4.4.0.246 and its GenTL producer), with one camera per model: the CM3-U3-31S4C `01267ABD` (`19299005`), the CM3-U3-50S5M
`0135BAD4` (`20298452`) and the IDS, under room light and the lab lights. [V for each
point]

- **Whole Aravis suite on the 50S5M:** 47 of 48 passed. The one failure was a frame
    beginning after a write at the old exposure (see [spinnaker.md](spinnaker.md#chunk-data)).
- **The timing contract on the 31S4C ([#53](https://github.com/educelab/educelab-devices/issues/53))** passed, 8 of 8 in `Mono16` and in `RGB8`,
    once signal ratios left out pixels above 75 % of full scale. Its response flattens
    above about 80 %: four times the exposure read 3.28–3.80 times the signal there, and 4.02–4.09
    below, at 12.5 to 500 ms ([spinnaker.md](spinnaker.md#settings)).
- **Chunks, on every backend:** frames carry `black_level_source` `"chunk"` and the
    exposure and gain set, through Aravis (both CM3s), Spinnaker and GenTL (the 50S5M).
    GenTL's `ChunkAdapterU3V` with `size_filled` works. The IDS has no chunks, and reports
    `"node"`.
- **The exposure after a write:** set 5 ms, capture, set 50 ms, capture without `not_before`, 12 times.

    - All 12 frames were the one waiting from before the write, and reported 5 ms.
    - Their signal over a 50 ms frame's, per reported second, was 0.73–0.95 by camera, format and
        backend, steady within each run. A frame misreported by the other exposure would read
        0.1 or 10.
- **Processing switches** are recorded in frames on both CM3s, in the format with the
    most of them (the 31S4C's YCbCr, all six; the 50S5M's `Mono12Packed`, gamma,
    sharpening and defect correction). Turning gamma or the LUT on makes
    `black_level` `None`.
- **What recording processing costs a capture** is the metadata reads for processing and
    black level, median of 10:

    | Camera, backend, format | First capture after a write | Then |
    |---|---|---|
    | 50S5M, Aravis, `Mono12Packed` | 8.2 ms | 1.6 ms |
    | 31S4C, Aravis, `YCbCr422_8_CbYCrY` | 16.9 ms | 6.7 ms |
    | 50S5M, Spinnaker, `Mono12Packed` | 1.0 ms | 0.9 ms |
    | 50S5M, GenTL, `Mono12Packed` | 0.9 ms | 0.9 ms |

    That is small beside the capture: 168 ms for the 50S5M, 500 ms for the 31S4C at their
    exposures.

- **The CM3's `Sharpness` has no `<Inc>` through Aravis** ([How the drivers differ](#how-the-drivers-differ-from-aravis-and-gentl)).
    That broke `settings()` in every sharpening format until the driver took 1.

### 2026-12-04, macOS, review fixes (cm3-exposure_20261120)

These are the [#55](https://github.com/educelab/educelab-devices/issues/55) review fixes, on the 50S5M `0135D4E2` (`20305122`) through Aravis. The setup matched 2026-12-03, with a dimmer scene (gain 0, Mono8). [V for each point]

- **A refused limit write is undone.** With `frame_rate` held at 30, `throughput_limit =
    40` was refused ("would leave frame_rate 30.0 unheld; left at 180.864").

    - The limit read 180.864 again, frames came every 33.35 ms, and three were lost to the write and
        its undo.
    - The CM3 has no `DeviceLinkThroughputLimitMode` through Aravis. Undoing a
        write that switched the limit on is therefore tested only on the fake.
- **Only a lowered limit changes how a timeout reads.** Of 16 writes, the 8 that
    lowered the limit marked a timeout before the next frame as the limit's doing. The
    8 that raised it didn't.
- **The frame already begun arrives before the silence.**

    - After a lowered limit at a 5 ms
        exposure, the first frame had ended 2–4 ms before the write returned. The next came
        325 ms later at 50 MB/s, and 3 s later at 5 MB/s ([spinnaker.md](spinnaker.md#hazards)).
    - That first frame cleared the mark, so a capture timing out in the silence raised
        `StreamStalled` (6 of 6).
    - Fixed: the mark now stays until a frame that began after
        the write arrives. The same captures raised `DeviceTimeout` naming the limit
        (5 of 5). Captures still deliver the frame already begun; only the error changed.
- **A timeout shorter than the frame period still reads as a stall.** At 5 MB/s a frame
    takes about 1 s to send, and a capture with a 0.5 s timeout raised `StreamStalled`
    between healthy frames. Only the exposure is compared with the timeout ([#57](https://github.com/educelab/educelab-devices/issues/57)).

### 2026-12-03, macOS, timing (cm3-exposure_20261120)

These runs used the lab Mac (macOS 27.2.1, Python 3.12.15, Aravis 0.8.36, Spinnaker 4.4.0.246 and its
GenTL producer): five CM3-U3-50S5M and the IDS on one Acroname hub. They were aimed at a 75 % Spectralon lit by the
XLC2's white channel (0.03 for the CM3s, 0.15 for the IDS), gain at minimum. [V for each
point]

- **The timing contract passed** on all five 50S5Ms and the IDS through Aravis.

    - It covered exposures to 2 s kept by node and by signal, free-running and triggered, under `AUTO`
        and a held rate, through pixel-format, trigger and throughput-limit writes.
    - Signal stayed within 3 % across mode history.
    - The CM3-U3-31S4C wasn't run (it passed on 2026-12-08, above).
- **`pytest -m hardware`:** the 50S5M `0135D4E2` (`20305122`) passed 40 through Aravis,
    41 through Spinnaker and 40 through GenTL (FLIR's producer). The IDS passed 39.

    - The only failure, the 12-bit layout check on the 50S5M, came from the featureless target:
        Mono12Packed differed from Mono16 by exactly its frame-to-frame noise.
    - The check now skips when the scene has too little detail, as the two preview region-position
        checks already did.
- **A frame in flight when the exposure was shortened** carried the new exposure past
    `not_before` (56 ms to 2 ms). Fixed; see [exposure.md](../cameras/exposure.md).
- **A lowered throughput limit silences a CM3** for up to about 40 frame periods
    ([spinnaker.md](spinnaker.md#hazards)).
- **Preview by hand** (`el-devices preview`, both cameras): exposure kept through zoom
    and pan, the rate recovered after short exposures, and there was no stutter.

### 2026-11-11, preview, macOS and Windows

These are the preview hardware tests (`pytest -m hardware -k "preview or region or max_size or eight_bit"`), on commit `c456fd3`, one camera at a time. [V]

- **Lab Mac** (macOS 27, Python 3.12): CM3-U3-50S5M `20305122` through Spinnaker, Aravis and FLIR's GenTL producer, and the IDS through Aravis. 8 passed on each. The scene was dim: the CM3 ran at its longest exposure (27.9 ms) and 22 dB of gain.
- **Windows rig** (`DESKTOP-Q940IU7`, Windows 11, Python 3.12.10), through GenTL:

    - All five CM3-U3-50S5M through FLIR's producer: 8 passed on each. A region preview started in 0.06–0.09 s. A move took 3–4 ms, with the first frame 56 ms after asking. A stop took 0.07–0.08 s.
    - The IDS through IDS peak's producer: 6 passed, 2 skipped. A region preview started in 0.35 s. A move took 0.09 s (a restart, since the offsets are locked while streaming), with the first frame 0.14 s after asking. A stop took 0.20 s.
    - Skipped on the IDS: the moved region's content (the scene was too flat to tell where a region was) and `not_before` (frames can't be timed through this producer).
- **Windows rig again, 2026-11-12** (commit `e11ba4c`, with the frame period dropped after a live move), through GenTL: all five CM3-U3-50S5M passed 8 each, with the first frame 84 ms after asking for a move (56 ms before). The IDS through IDS peak's producer passed 7, with 1 skipped (`not_before`). The moved region's content, skipped for a flat scene the day before, matched.
- **The size floor on the IDS, 2026-11-16** (Aravis, lab Mac, commit `16a8f51`):

    - The whole sensor at `min_size=1000` came as 1278 × 960 (decimation 2, then every other pixel). `max_size=1000` gave 852 × 640, and `min_size=2000` the whole decimated 2556 × 1920.
    - A 0.2 region at `min_size=1000` came undecimated at 1026 × 770 (`scale` 1.0).
    - `full_scale` was 255 in Mono8 and 1023 in Mono10g40IDS, for captures and previews alike. The camera has no `PixelDynamicRangeMin`, `PixelDynamicRangeMax` or `AdcBitDepth` node to read it from.
    - The full Aravis hardware suite passed (32 passed, 2 skipped).
    - About 360 random zooms and moves through the viewer's frame thread over two minutes raised nothing ([#35](https://github.com/educelab/educelab-devices/issues/35)). [V]
- **Levels.** `max_size` by decimation kept the level: 0.999–1.004× a capture's on the CMs, 0.975–0.987× on the IDS.
- **Mono8 is the top bits** of the CM3's Mono16 (12 bits, left-aligned). The two differed by no more than one Mono8 frame does from the next. The IDS's Mono10g40IDS agreed too (0.27 counts), but on a dark image that used 7 of its 10 bits, so that check is weak.

### 2026-11-09, Windows, GenTL, five cameras (stall runs)

These runs followed the stall probed under [GenTL on macOS](#gentl-on-macos). They used the Windows rig (`DESKTOP-Q940IU7`, Python 3.12.10, genicam 1.6.0, FLIR's GenTL producer) with five CM3-U3-50S5M on one Acroname hub. Each run was `el-devices genicam --backend gentl --pixel-format Mono8 --exposure min --throughput-limit 80 --frames 100`. [V] for each point below:

- **The stall.** In one of eight runs on 0.4.0, `20305113` delivered 3 frames, then none. 97 captures timed out at 5 s each, about 8 minutes, with no incomplete frames from any camera.

    - The other four captured 100/100 at 80.4 MB/s each, 322 MB/s together.
    - A new process a minute later opened the camera fine.
    - Before those runs it had enumerated at USB 2 and been replugged.
- **No stall in 90 more runs** with the stream counters in the report: 80 through GenTL (`20305113` opened last in 10, first in 70, including 10 with the order forced by `--serial`) and 10 through Spinnaker.

    - Every camera captured 100/100 in every run, with `link_speed` 625 MB/s and no transmit failures, link recoveries or underruns.
    - At the original rate of 1 in 8, 80 clean GenTL runs would happen about once in 40,000 tries, so something about the first session mattered.
- **Not the host's buffers.** Every announced buffer was queued again after each run, and the producer's received rate (`frames_started`) matched the frame-ID rate within 0.3 frames/s. See [Buffer events](#gentl-on-macos) for why `grab()`'s buffer handling can't lose one.
- **The link carried 286–345 MB/s** through GenTL and 331–341 MB/s through Spinnaker, short of the 402 MB/s the caps allow. Which cameras got less moved between runs. See [Sharing a USB link](#sharing-a-usb-link).
- **With `StreamStalled` and `restart_acquisition()`** (`20305113`, both backends): `force-stall.py` executed `AcquisitionStop` behind the driver's back.

    - One more frame arrived. The next capture raised `StreamStalled` after its 2 s timeout, carrying the counters.
    - Through Spinnaker the message is Spinnaker's own ("Failed waiting for EventData on NEW_BUFFER_DATA event", GenTL error -1011).
    - `restart_acquisition()` then brought frames back: 10 of 10, with frame IDs and GenTL's stream counters starting again from 0.
- **Ten more runs on that code** at 80 MB/s, in the original order (`20305113` last): all ok, 321.7–326.4 MB/s together. `20305122` and `20298479` were squeezed to 43–52 MB/s. **Ten at 64 MB/s:** all ok, every camera at 65.3 MB/s in every run.
- **The same at Mono16**, ten runs each: all ok at both caps. At 80 MB/s: 250 ms all-camera median, `20298452` and `20305113` at 40.2 MB/s. At 64 MB/s (60.288): 333 ms, every camera at 60.3 MB/s.
- **Logs** are on the lab's PNY drive: `gentl-stall/`, `gentl-stall-re/`, `gentl-stall-p3/`, `gentl-stall-mono16/` and `hw-logs/force-stall-*.txt`. The scripts are in `conductor/tracks/_archive/gentl-stall_20261109/`.

### 2026-10-22, Windows, GenTL

**CM3-U3-50S5M** (`20305122`, firmware `1.12.3.00`) through Spinnaker's producer (`C:\Program Files\FLIR Systems\Spinnaker\cti64\vs2015\FLIR_GenTL_v140.cti`), Python 3.12.10, genicam 1.6.0: 22 of 23 hardware tests passed. [V] for each point below, on this unit:

- **Coarse clock.** The timestamp offset spread over 5 measurements was 8.2 ms, against 2–35 µs on the Mac, so `test_timestamp_offset_is_stable` failed. Python 3.12's `time.time()` on Windows ticks every 15.6 ms, and the latch measurement read it either side of each latch.
- **Stale triggered frames, from the same cause.** In `el-devices genicam --trigger software`, every one of 20 captures dropped its first frame as stale and took the next. Exposures began a median 77 ms after the request (61–146 ms in the hardware test), against 2–3 ms on the Mac. An offset several milliseconds off dates a triggered frame more than the 1 ms tolerance before its trigger.
- **Other results, before the fix.** Busy detection, reopening, pixel formats (Mono8 and Mono16), throughput limit and newest-only all passed.

    - 300 `not_before` captures met 563 stale frames, at 13.4 captures per second.
    - Switching to software trigger took 1.23 s, with a "47 ms" turnaround: exactly three ticks of `time.monotonic()`, which the driver then used to time it.
    - genapi refused an out-of-range exposure.
- The driver reads host time from `host_time()`, and times short intervals with `perf_counter()` (see [How the drivers differ](#how-the-drivers-differ-from-aravis-and-gentl)). The unit tests pass under a simulated 15.6 ms clock.
- **Rerun with the fix** (same camera, Python 3.12.10): 23 of 23 passed (1 skipped: the multi-camera test). [V]

    - The offset spread over 5 measurements fell from 8.2 ms to 86 µs.
    - Switching to software trigger took 0.11 s, with a 58 ms turnaround, and the 20 triggered captures needed no second trigger.
    - In `el-devices genicam --trigger software`, 1 of 20 captures dropped a stale frame (against 20 of 20). Exposures began a median 9.7 ms after the request, most of it the 10 ms settle wait after the previous frame.
    - 300 `not_before` captures met 480 stale frames, at 13.8 captures per second.
- **Serial and address.** `discover()` lists the FLIR serial (`20305122`) at an address like `USB\VID_1E10&PID_3300&MI_00\7&C357BFF&0&0000_0`.

### 2026-10-22, Linux (Fedora on Asahi, arm64), GenTL and Aravis

The IDS camera: see [ids-u3-36p0xcp.md](ids-u3-36p0xcp.md#gentl-on-linux). In short, over USB 3 GenTL works but can't time the camera's frames. Aravis in sync USB mode got only incomplete frames. Rerun in async mode, it passed 22 tests with 2 skipped.

- **IDS's proxy producer.** IDS peak installs `ids_proxygentl.cti` beside `ids_u3vgentl.cti` and `ids_gevgentl.cti`. The proxy wraps IDS's other producers.

    - With the folder in `GENICAM_GENTL64_PATH`, the driver loaded the camera's producer twice, and opening failed with an exception on close.
    - Moving the proxy out of the folder fixed it. So did naming `ids_u3vgentl.cti` itself in `GENICAM_GENTL64_PATH` (or `--producer` / `producer=`). [V by the maintainer]
    - The driver now skips a producer that fails, with a warning. Naming the one producer you want is still the reliable setup ([Fedora](../setup/fedora.md#gentl), [Ubuntu](../setup/ubuntu.md#gentl)).
- **Check the link is USB 3.** The first runs went through a USB 2 A-to-C adapter. Aravis then reported `USB 2.10 (Low bandwidth)`, its stream completed no frames, and GenTL's control channel fell apart.

    - With a direct USB 3 connection (5000M in `lsusb -t`), GenTL passed every test that doesn't need timing.
    - Aravis logs the link speed when it opens a camera (with `Aravis.debug_enable("device:1")`). [V]

### 2026-10-23, Linux (Fedora), Aravis

**CM3-U3-50S5M** (`0135BAD4`, firmware `1.12.3.00`), Python 3.14.8, Aravis built from source, async USB mode. [V] for each point, on this unit:

- **usbfs memory.** On a machine still at the kernel's 16 MB default, the three-camera test got only incomplete frames. Raising `usbfs_memory_mb` to 1000 fixed it.
- **Restarting the stream.** With the memory raised, every test passed until the first stream restart, in the pixel-format test (even setting the format the camera already had). From that restart on, every frame was `missing-packets`, through reopening. Aravis logged `Leader/Payload/Trailer transfer failed (LIBUSB_TRANSFER_ERROR)` for every transfer.
- **A probe** (Aravis alone, no driver; three restarts each, power-cycled between runs) showed what matters:

    | How the stream was restarted | Result |
    |---|---|
    | Stop, drop the stream, new stream (the driver then) | broke on restart 2 and stayed broken |
    | Stop, drop, wait 0.5 s, new stream | broke on restart 2, recovered on 3 |
    | Stop, wait 0.3 s, drop, new stream | 3 of 3 clean |
    | Stop and start on the same stream | 3 of 3 clean |
    | The first way, in sync mode | 3 of 3 clean |

    The camera has no `AcquisitionAbort`. The driver now waits before dropping an async stream (see [Hazards](#hazards)).

- **Rerun with the fix:** 23 passed, 1 skipped (the check for cameras that can't be timed), the three-camera test among the passes.

    - Mono8 and Mono16 both captured, there were no incomplete frames, and the offset spread over 5 measurements was 10 µs.
    - 300 `not_before` captures met 600 stale frames, at 11.9 captures per second.
    - Switching to software trigger took 1.25 s, with a 57 ms turnaround. The 20 triggered exposures began 9–133 ms after the request, none needing a second trigger.
    - The IDS camera, rerun on the same machine with the fix, passed too (see [ids-u3-36p0xcp.md](ids-u3-36p0xcp.md#last-run)).

### 2026-10-29, macOS, Aravis, five cameras at Mono16

This run was reported from pgs-scan's 1.3.0 rig check: five CM3-U3-50S5M on the Acroname hub, all at USB 3, Mono16, uncapped (`throughput_limit` 190.9 MB/s), 20 ms exposure, gain 0, auto exposure and gain off. A round takes `not_before = now` and captures from all five in parallel threads, 4 s timeout; 30 rounds. The runs used Aravis 0.8.36 (Homebrew) and Python 3.14.8. Spinnaker figures are from PySpin 4.4.0.246 on Python 3.12. [V for each row]

| Backend, USB mode | Format | Cap | Round median / max | Frames |
|---|---|---|---|---|
| Aravis, sync (the driver then) | Mono16 | none | 4005 / 4005 ms | 1 or 2 cameras 0/30, the rest 30/30 |
| Aravis, async | Mono16 | none | 419–435 / 540–616 ms | 150/150, both open orders |
| Aravis, async | Mono16 | 80.384 MB/s | 249–251 / 374–440 ms | 150/150, no incomplete frames |
| Aravis, async | Mono16 | 90.432 MB/s | 359 / 745 ms | 150/150, 17 incomplete |
| Aravis, async | Mono16 | 70.336 MB/s | 428 / 429 ms | 150/150 |
| Aravis, async | Mono8 | 80.384 MB/s | 124 / 139 ms | 150/150, no incomplete frames |
| Aravis, async | Mono8 | none | 139 / 168 ms | 150/150 |
| Spinnaker | Mono16 | none | 286 / 373 ms | 150/150 |
| Spinnaker | Mono8 | none | 140 / 170 ms | 150/150 |

- **Which camera starved** in sync mode depended on open order, not on the camera or its cable. Every camera captured cleanly alone, and four together were fine.
- **What happened to it.** Aravis's stream statistics showed one leader and one full payload (10,027,060 bytes), 32 ignored bytes, and nothing after.

    - Its debug log (`ARV_DEBUG=sp:3`, one `arv-camera-test-0.8 -s sync` process per camera) showed the mechanism in [Hazards](#hazards): a 32-byte non-trailer packet after the payload, `LIBUSB_ERROR_OVERFLOW` on the 48-byte trailer read, then `LIBUSB_ERROR_PIPE` in a tight loop (about 450,000 in 5 s).
    - A good camera's trailer is also 32 bytes.
- **Async mode, same load.** Each camera dropped 6–26 frames in 8 s as "Unexpected packet type (was expecting trailer packet)", and every camera kept delivering. All five closed cleanly.
- **The cap was lost at first.** The handoff's script set `throughput_limit` before `pixel_format`, and a format change resets the limit (see [Sharing a USB link](#sharing-a-usb-link)). The capped rows above set it after and read it back.
- **Close hang check.** In async mode, 10 open/capture/close cycles each on the IDS camera (Mono10g40IDS and Mono8) and on `0135BAD4` (Mono16 and Mono8) showed no hang, closes in 0.08–0.28 s, and no incomplete frames in the next session. `tests/test_aravis_hardware.py`: IDS camera 23 passed, 2 skipped; `0135BAD4` 24 passed, 1 skipped.
- **Why the trailer is malformed** is **unknown**. It happens in both modes and only with the link oversubscribed. Aravis can't print a packet's bytes, so what the camera sent in place of its trailer wasn't seen.

### CM3-U3-50S5M: three backends compared

This table compares the same camera (`20298452`, firmware `1.12.3.00`) on the same Mac, Python 3.12, 2026-10-22, through each driver's hardware tests. [V] for each figure, from the runs above and `spinnaker.md` (Last run):

| | `SpinnakerCamera` | `AravisCamera` | `GenTLCamera` (FLIR's producer) |
|---|---|---|---|
| Hardware tests | 16 of 16 | 23 of 23 | 23 of 23 |
| Serial listed by `discover()` | `20298452` | `0135BAD4` (USB serial) | `20298452` |
| Timestamp offset spread (5 measurements) | 35 µs | 6 µs | 2 µs |
| 300 `not_before` captures | 600 stale, about 11.9/s | 301 stale, 17.8/s | 600 stale, 11.9/s |
| Switching to software trigger | 0.19 s | 1.1 s | 1.27 s |
| Trigger turnaround | 58 ms | 57 ms | 59 ms |
| Triggered exposure start after the request | 1.8–3.3 ms | 0.7–1.0 ms (one at 57 ms) | 2.2–3.1 ms (one at 116 ms) |
| Out-of-range exposure write | refused by the core | accepted by the camera (range check off), refused by the core | refused by genapi |

The Spinnaker 11.9/s is as the GenTL run reported it ("matches Spinnaker"). The FLIR cameras therefore work fully without PySpin through either generic driver. Aravis's newest-only callback met half the stale frames of the other two and captured about 50% faster. Why is **unknown**.

### CM3-U3-31S4C: three backends

This is the color Chameleon3 (`19299005`, listed by Aravis as `01267ABD`, firmware `1.12.3.00`) on the lab Mac, Python 3.12.15, Spinnaker 4.4.0.246 (its GenTL producer for `GenTLCamera`), Aravis 0.8.36, 2026-11-19, on a static scene. [V]

| | `SpinnakerCamera` | `AravisCamera` | `GenTLCamera` (FLIR's producer) |
|---|---|---|---|
| Hardware tests | 39 passed, 1 skipped | 38 passed, 1 skipped | 38 passed, 1 skipped |
| Every format, 60 frames at 2 ms | all 60/60 | all 60/60 | all 60/60 |
| 12-bit vs `Mono16 >> 4`, correlation | 0.997 | 0.9985–0.9987 | 0.9985 |
| Sensor mosaic (`PixelColorFilter`) in every format | `BayerRG` | `BayerRG` | `BayerRG` |
| Recording white balance per capture, auto `Continuous` / `Off` | 4.9 / 0.8 ms | 6.8–7.2 / 1.2 ms | 4.8 ms / not timed |
| Changing pixel format: the change, then the first fresh frame after asking | 0.13 s, 0.19–0.24 s | 0.14 s, 0.20–0.24 s | 0.13 s, 0.18–0.24 s |
| `link_recoveries` per open and close | about 1 | about 1 in 3 | about 1 |

Frame rates and MB/s matched to the digit on all three ([spinnaker.md](spinnaker.md#pixel-formats)). The YCbCr buffers came with the older `YUV` codes on all three. The preview move test passes, but Bayer previews correlate about 0.85 with their region, near its 0.8 bar ([spinnaker.md](https://github.com/educelab/educelab-devices/blob/main/docs/evidence/spinnaker/2026-11-19-cm3-u3-31s4c.md)).

## Research notes

These numbered sections are research notes, started on 2026-10-21 and added to by later runs (their labels give the dates). They are kept as reference for installing and for the libraries' APIs.

## 1. Aravis + PyGObject on macOS (Homebrew, Apple Silicon)

### Versions

- **Aravis 0.8.36** is the current stable release. Upstream tagged 0.8.36 and the development release 0.9.2 on the same day, 2026-04-26. [V] (GitHub releases; https://formulae.brew.sh/api/formula/aravis.json)

    - Aravis uses odd minor numbers for development and even for stable. Before 1.0, stable series with different minors are parallel-installable and incompatible.
    - 0.9.x is the development series for the next stable, with API version `0.10` (main `meson.build`: `aravis_api_version = '0.10'`). 0.8.x has `aravis_api_version = '0.8'`. [V] (`docs/reference/aravis/building.md`, `meson.build` at tags 0.8.36 and main)
- **Homebrew `aravis`** is 0.8.36 and bottled for arm64 sonoma, sequoia, tahoe and golden_gate, plus Linux.

    - Its runtime deps are `glib gstreamer gtk+3 libusb adwaita-icon-theme gettext`.
    - `gobject-introspection` is a build-only dep, so the typelib is generated and installed. [V] (https://github.com/Homebrew/homebrew-core/blob/HEAD/Formula/a/aravis.rb)
- **Homebrew `pygobject3`** is 3.58.1. It is built **only for Homebrew `python@3.14` and `python@3.15`**. [V] (Formula/p/pygobject3.rb, `depends_on "python@3.14"` / `"python@3.15"`)
- **PyPI `PyGObject`** is 3.58.1 (2026-10-09). [V] (PyPI JSON; `meson.build` in the 3.58.1 sdist)

    - It ships an **sdist only, with no wheels**. It has `requires-python >=3.10` and requires `pycairo>=1.16`.
    - The build backend is meson-python. It needs `girepository-2.0 >= 2.80`, `glib-2.0 >= 2.80` and `libffi`, and cairo for the pycairo integration.
- **PyPI `pycairo`** 1.29.2 has wheels **for Windows only**. On macOS and Linux it builds from source against system cairo. [V] (PyPI JSON)
### Installing

The recommended path is Homebrew libraries (`aravis`, `pkgconf`, `cairo`; glib comes with aravis and provides `girepository-2.0.pc`) plus a pip-built PyGObject in the venv. Setup steps: [macOS](../setup/macos.md#aravis). To check that the typelib loads, run `python -c "import gi; gi.require_version('Aravis','0.8'); from gi.repository import Aravis; print(Aravis.get_major_version(), Aravis.get_minor_version())"`.

- **Tested here [V]:** PyGObject 3.58.1 and pycairo 1.29.2 build from source in a Python 3.12 venv against Homebrew glib 2.90 and cairo 1.18.6. `from gi.repository import GLib` then works **with no `GI_TYPELIB_PATH`**.

    - The built `_gi.so` links `/opt/homebrew/opt/glib/lib/libgirepository-2.0.0.dylib`.
    - Homebrew's `libgirepository-2.0.dylib` has `/opt/homebrew/lib/girepository-1.0` compiled in as a search path (confirmed with `strings`), and `brew install aravis` links `Aravis-0.8.typelib` there. So the typelib should be found automatically. [V for the path; I for Aravis itself, which was not installed here]
- **Gotchas found while testing [V]:**

    - The build needs a **`pkg-config` binary**. Without one, the pycairo build fails with `Did not find pkg-config`. Use `brew install pkgconf`. The PyPI `pkgconf` wheel also works, but you then have to set `PKG_CONFIG_PATH` to include `/opt/homebrew/lib/pkgconfig`, `/opt/homebrew/share/pkgconfig` and Homebrew's macOS SDK pc dir. Brew's pkgconf already knows all three.
    - Install **pycairo in a separate, earlier `pip install`**. If pycairo isn't already in the target environment, the PyGObject build falls back to looking for `py3cairo.h` through pkg-config and can fail with `'py3cairo.h' file not found`. PyGObject's own docs also install `pycairo` first, as a separate step (https://pygobject.gnome.org/getting_started.html).
    - The C compiler comes from the Xcode Command Line Tools. [I]
- **Alternative [V]:** use Homebrew's `python@3.14` or `python@3.15` with `brew install pygobject3`, and create the venv with `--system-site-packages`. This avoids building, but works only for those two Python versions.
- **`GI_TYPELIB_PATH`** is needed only when Aravis lives outside Homebrew's prefix, for example a source build in `/usr/local`. Aravis' own example scripts carry a note to that effect. [V] (`tests/python/*.py` header)
- **The shared library:** girepository dlopens the library named in the typelib. Homebrew typelibs normally record an absolute `/opt/homebrew/...` dylib path, so `DYLD_LIBRARY_PATH` should not be needed. [I]

### `gi.require_version` string

- Use **`gi.require_version('Aravis', '0.8')`** for every 0.8.x release, which covers Homebrew, Ubuntu and Debian. A 0.9.x or 0.10 install needs `'0.10'` and has a slightly different API: 0.9.1 says "replace create_stream_full by stream_create, break API". [V] (Aravis NEWS.md on main; 0.8.36 example scripts)

### USB permissions on macOS

- **[I]** macOS has no udev, and no kernel driver claims USB3 Vision class devices (misc class `EF/02/01`), so libusb can open them as an ordinary user.

    - No macOS-specific USB permission issue showed up in Aravis' issue tracker. The open macOS issue there, #1092, is about GigE discovery.
    - On macOS, Aravis is used through the Homebrew build, and Aravis CI targets Linux, MinGW and MSVC.
- For best throughput, use libusb's async API: `camera.uv_set_usb_mode(Aravis.UvUsbMode.ASYNC)`. The default is sync. [V] (`docs/reference/aravis/usb.md`)

---

## 2. Aravis + PyGObject on Linux (Ubuntu 24.04 "noble")

### apt packages
Ubuntu versions are from Launchpad's published sources. [V]

| Series | aravis | pygobject (python3-gi) | libgirepository-2.0-dev |
|---|---|---|---|
| noble 24.04 | **0.8.30-1build2** | 3.48.2-1 | 2.80.0-6ubuntu3.x (glib 2.80) |
| resolute 26.04 | 0.8.34-1build2 | 3.56.2-1 | 2.88.0 |
| next (stonking/tenacious) | 0.8.36-2 | 3.57.1-1 | 2.90.0 |

The Debian source package `aravis` (0.8.36-2) produces these binary packages: `libaravis-0.8-0`, `libaravis-dev`, **`gir1.2-aravis-0.8`**, `libaravis-doc`, `aravis-tools` (viewer) and `aravis-tools-cli` (`arv-tool-0.8`, ...). [V] (https://sources.debian.org/src/aravis/0.8.36-2/debian/control)

There are two ways to get PyGObject. Setup steps: [Ubuntu](../setup/ubuntu.md#aravis), which uses option B.

- **Option A: system Python.** Install `gir1.2-aravis-0.8`, `libaravis-0.8-0`, `aravis-tools-cli` and `python3-gi` from apt, in a venv made with `--system-site-packages`. python3-gi is built for the system Python only (3.12 on noble).
- **Option B: any Python, with PyGObject built by pip** (follows PyGObject's getting-started page). Install `gir1.2-aravis-0.8` plus what the build needs (`libgirepository-2.0-dev`, `libcairo2-dev`, `pkg-config`, `python3-dev`, `gcc`), then pycairo and PyGObject from pip.
- PyGObject **3.52 and later** link `girepository-2.0`, which ships in glib 2.80+. Older releases used `libgirepository1.0-dev`.

    - Current PyGObject 3.58.1 needs glib >= 2.80. Noble ships glib **2.80.0**, which meets the requirement exactly, and `libgirepository-2.0-dev` exists in noble. [V] (PyGObject `meson.build`; Launchpad)
- On jammy (22.04, glib 2.72) the current PyGObject won't build. You would need to pin `PyGObject<3.51`. [I, inferred from the glib 2.80 floor]
- The typelib goes to `/usr/lib/x86_64-linux-gnu/girepository-1.0/Aravis-0.8.typelib`, which is a default search path, so `GI_TYPELIB_PATH` is not needed. [I]

### Building Aravis from source (Fedora)

Fedora's main repositories don't appear to package Aravis. A COPR project builds it (`emmanuelp/Aravis`). [I]

Built from source with meson into the default `/usr/local` prefix, Aravis puts its library and typelib under `/usr/local/lib64`. Fedora searches neither: its linker leaves `/usr/local/lib64` out of the default path (Ubuntu includes `/usr/local/lib`), and GObject introspection looks only in its own prefix. `gi.require_version("Aravis", "0.8")` then fails with "Namespace Aravis not available". [V on the lab's Fedora arm64 machine, 2026-10-22]

PyGObject needs to find two things: the typelib (`Aravis-0.8.typelib`), and the shared library it names (`libaravis-0.8.so.0`), which it loads through the dynamic linker.

The [Fedora setup steps](../setup/fedora.md#aravis) build into `/usr`, which needs nothing else. For a `/usr/local` build, they register the library with the linker once (an `/etc/ld.so.conf.d/` entry and `ldconfig`) and set `GI_TYPELIB_PATH` in the venv's `bin/activate`.

These are all the options, for the library and for the typelib: [I unless marked]

| Option | Library | Typelib | Trade-offs |
|---|---|---|---|
| `/etc/ld.so.conf.d/` entry + `ldconfig` | Yes | No | The standard way to add a library directory: one root-owned file, every program sees it. |
| `GI_TYPELIB_PATH` in the venv's `bin/activate` | No | Yes | Only that venv, and only once activated; `venv/bin/python` run directly doesn't get it. |
| `GI_TYPELIB_PATH` in `/etc/profile.d/aravis.sh` | No | Yes | Every login shell; not services or cron. |
| `LD_LIBRARY_PATH` | Yes | No | Per shell, and it overrides the system's choice of libraries for everything run from that shell. Works ([V]), but best kept for a quick test. |
| Symlink the typelib into `/usr/lib64/girepository-1.0/` | No | Yes | No variable needed, but puts a file the package manager doesn't own in `/usr`. |
| Build with `meson setup --prefix=/usr` | Yes | Yes | Needs nothing else ([V] on Fedora Asahi, from pgs-scan, 2026-11-04), but installs files the package manager doesn't know about into `/usr`, where a later Aravis package could overwrite them. |
| A packaged Aravis (COPR, or `dnf search aravis`) | Yes | Yes | Installs to `/usr` and is managed by `dnf`; depends on a third-party repository and its version. |

**Building PyGObject on Fedora.** pip builds both pycairo and PyGObject from source, so they need the headers of the venv's Python and of cairo, GLib and gobject-introspection. On a fresh Fedora machine with Python 3.14, this set let both build: `gcc`, `pkgconf-pkg-config`, `python3-devel` (`python3.12-devel` for a 3.12 venv), `cairo-devel`, `cairo-gobject-devel` and `gobject-introspection-devel`. [V for the set, 2026-10-23] Setup steps: [Fedora](../setup/fedora.md#aravis).

The run didn't isolate which of these were strictly needed. Another Fedora machine built them without the step, probably because earlier builds had already installed the packages. Without the Python headers, pycairo's meson build fails saying it can't find Python. [V for the symptom; I for which packages]

After that, the machine needs the udev rules and more usbfs memory, below ([machine prep](../setup/fedora.md#machine-prep)).

### udev rule

- Upstream ships an **example** file, **`src/aravis.rules`**. Meson does **not install** it, and the docs tell you to copy it into `/etc/udev/rules.d/`. [V] (`src/meson.build` has no rules install; `docs/reference/aravis/usb.md`)
- **Debian/Ubuntu packages don't install it either.** The 0.8.36-2 packaging has no `*.udev` file, and the `.install` files don't list it. [V] (sources.debian.org)
- Contents at 0.8.36 [V]: one line per vendor, including the IDS vendor ID **1409**:

    ```
    # IDS Imaging Development Systems GmbH
    SUBSYSTEM=="usb", ATTRS{idVendor}=="1409", MODE:="0666", TAG+="uaccess", TAG+="udev-acl"
    ```

    The other vendors listed are Basler `2676`, TIS `199e`, Point Grey/FLIR `1e10`, Daheng `2ba2`, Dahua `2e03`, Omron Sentech `1421` and Hikrobot `2bdf`.

- The docs also give a generic rule for all USB3 Vision devices [V]:

    ```
    SUBSYSTEM=="usb", ATTRS{bDeviceClass}=="ef", ATTRS{bDeviceSubClass}=="02", ATTRS{bDeviceProtocol}=="01", ENV{ID_USB_INTERFACES}=="*:ef0500:*", MODE="0666"
    ```

- The package ships its own rules file instead. `el-devices setup install-rules` writes it to `/etc/udev/rules.d/70-educelab-devices.rules`. It matches the same vendor IDs as `aravis.rules`, plus Acroname, Nikon and the Brother PT-1950/1960. Setup steps: [Fedora](../setup/fedora.md#machine-prep), [Ubuntu](../setup/ubuntu.md#machine-prep).
- IDS peak ships its own rule and an `ids_install_udev_rule.sh` in `share/ids-peak/scripts`. [V] (IDS peak Linux readme)
- **A missing rule hides cameras silently.** Aravis skips a USB device it can't open and logs only `Failed to open USB device` (`arvuvinterface.c`). On Fedora with Aravis built from source, `arv-tool-0.8` listed the IDS camera, which IDS peak's rule covers, but none of the FLIR cameras. Installing `aravis.rules` made them appear. [V 2026-10-23]

### usbfs memory

- The Linux kernel's default `usbfs_memory_mb` is **16 MB**. Aravis' USB stream code comments: "The kernel USB memory buffer limit has been reached (default 16MBytes) ... `sudo modprobe usbcore usbfs_memory_mb=1000`". [V] (`src/arvuvstream.c`)
- IDS gives the same advice for high-resolution cameras: `echo 1000 > /sys/module/usbcore/parameters/usbfs_memory_mb`, made persistent with `ids_set_usb_mem_size.sh`. [V] (IDS peak 26.06 Linux readme)
- A 20 MP Mono8 frame is about 20 MB, which is already larger than 16 MB. **Set it to 1000** (or 0 for unlimited). On Fedora at the default, the CM3-U3-50S5M three-camera test got only incomplete frames, and 1000 fixed it ([2026-10-23](#2026-10-23-linux-fedora-aravis)). [V]
- `el-devices setup install-rules` sets it now and at every boot, through `/etc/tmpfiles.d/educelab-devices-usbfs.conf` ([Fedora](../setup/fedora.md#machine-prep), [Ubuntu](../setup/ubuntu.md#machine-prep)). A kernel command-line option or `/etc/modprobe.d` would also work. [I]
- Aravis' maximum USB transfer size is 1 MiB per transfer (`ARV_UV_STREAM_MAXIMUM_TRANSFER_SIZE`). It is configurable from 0.9.0. [V]

---

## 3. Aravis Python API essentials (0.8.x, through GI)

Each C function `arv_<class>_<method>` becomes `Aravis.<Class>.<method>`. Functions that take `GError **` raise **`gi.repository.GLib.Error`**. [V for headers; GI mapping is standard]

### Discovery (module-level functions, `arvsystem.h`) [V]
```python
Aravis.update_device_list()
n = Aravis.get_n_devices()
for i in range(n):
    Aravis.get_device_id(i), Aravis.get_device_vendor(i), Aravis.get_device_model(i)
    Aravis.get_device_serial_nbr(i), Aravis.get_device_protocol(i)  # "USB3Vision"
    (
        Aravis.get_device_physical_id(i),
        Aravis.get_device_address(i),
        Aravis.get_device_manufacturer_info(i),
    )
Aravis.enable_interface(
    "Fake"
)  # fake camera for tests; also disable_interface/select_interface
Aravis.shutdown()
```

- For USB3 Vision, the camera ID passed to `Aravis.Camera.new(name)` is `<vendor_alias>-<serial>` or `<vendor>-<serial>`. Passing `None` opens the first camera. [V] (doc comment on `arv_camera_new`)
- `update_device_list` takes a global system mutex. [V]

### Camera and device [V]
```python
cam = Aravis.Camera.new(device_id)            # raises GLib.Error if not found
dev = cam.get_device()                        # Aravis.Device: generic GenICam feature access
cam.get_device_serial_number(); cam.get_vendor_name(); cam.get_model_name()
cam.is_uv_device(); cam.uv_set_bandwidth(..); cam.uv_get_bandwidth_bounds(); cam.uv_set_usb_mode(mode)
cam.set_exposure_time(us); cam.get_exposure_time_bounds()  # -> (min, max)
cam.set_gain(db); cam.get_gain_bounds(); cam.set_frame_rate(..); cam.get_frame_rate_bounds()
cam.set_trigger("Software"/"Line1"); cam.software_trigger(); cam.clear_triggers()
cam.set_pixel_format_from_string("Mono12"); cam.dup_available_pixel_formats_as_strings()
cam.get_payload(); cam.start_acquisition(); cam.stop_acquisition(); cam.abort_acquisition()
cam.acquisition(timeout_us)                    # one-shot convenience
```
Device feature API (`arvdevice.h`):
```python
dev.get_float_feature_value(name)
dev.set_float_feature_value(name, v)
dev.get_float_feature_bounds(name)  # -> (min, max)
dev.get_float_feature_increment(name)
dev.get_integer_feature_value / set_integer_feature_value / get_integer_feature_bounds / get_integer_feature_increment
dev.get_boolean_feature_value / set_boolean_feature_value
dev.get_string_feature_value / set_string_feature_value  # also enumerations, by entry name
dev.dup_available_enumeration_feature_values_as_strings(name)  # list[str]
dev.dup_available_enumeration_feature_values_as_display_names(name)
dev.is_enumeration_entry_available(name, entry)
dev.execute_command(name)
dev.is_feature_available(name)  # raises on error; also is_feature_implemented
dev.get_feature_access_mode(name)  # -> Aravis.GcAccessMode: UNDEFINED=-1, RO, WO, RW
dev.get_feature_representation(name)
dev.get_feature_value(name) / set_feature_value(
    name, v
)  # generic GValue accessors (0.8.32+)
dev.get_feature(name)  # ArvGcNode for deeper inspection
dev.set_range_check_policy(Aravis.RangeCheckPolicy.ENABLE)
dev.set_access_check_policy(Aravis.AccessCheckPolicy.ENABLE)
dev.set_register_cache_policy(...)
```

- In 0.8 the enum helpers are named **`dup_available_enumeration_feature_values_as_strings`**, not `get_...`. [V] (`arvdevice.h`)
- **Watch out [V]:** `ARV_RANGE_CHECK_POLICY_DEFAULT` and `ARV_ACCESS_CHECK_POLICY_DEFAULT` are both `DISABLE`. By default, Aravis does **not** check min/max or access mode on writes. A value out of range goes straight to the device, which may reject or clamp it. If the contract needs a `ValueError` on out-of-range input, enable both policies or validate against the bounds yourself.

### Stream and buffers [V]
```python
stream = cam.create_stream(None, None)  # optional callback(user_data, cb_type, buffer)
payload = cam.get_payload()
for _ in range(n):
    stream.push_buffer(Aravis.Buffer.new_allocate(payload))
cam.start_acquisition()
buf = stream.timeout_pop_buffer(timeout_us)  # µs! returns None on timeout
# also: stream.pop_buffer() (blocking), stream.try_pop_buffer() (non-blocking)
if buf is not None:
    st = buf.get_status()  # Aravis.BufferStatus
    data = buf.get_data()  # bytes (copy) of the payload
    # or buf.get_image_data(), get_image_width/height/x/y, get_image_pixel_format()
    buf.get_frame_id()
    buf.get_timestamp()
    buf.get_system_timestamp()
    stream.push_buffer(buf)  # recycle
stream.get_n_buffers()  # -> (n_input, n_output)
stream.get_statistics()  # -> (completed, failures, underruns)
stream.get_info_uint64_by_name("n_underruns")
```

- `timeout_pop_buffer` takes **microseconds** and returns NULL (`None`) on timeout instead of raising. It is a thin wrapper around `g_async_queue_timeout_pop`. [V] (`arvstream.c`)
- **`ArvBufferStatus` values** [V]: `UNKNOWN=-1, SUCCESS=0, CLEARED, TIMEOUT, MISSING_PACKETS, WRONG_PACKET_ID, SIZE_MISMATCH, FILLING, ABORTED, PAYLOAD_NOT_SUPPORTED`.
- **Timestamps** [V]: `get_timestamp()` is the camera timestamp in ns (from the device's tick counter). `get_system_timestamp()` is the host time in ns when the buffer was filled.

    - Issue #887 reports a camera timestamp of 0 on one device. The maintainer says the pop variants don't differ, so a 0 is device-specific. Fall back to the system timestamp. [V] (https://github.com/AravisProject/aravis/issues/887)
- `ArvStreamCallbackType` [V]: `INIT, EXIT, START_BUFFER, BUFFER_DONE`. The callback runs on the stream's **internal thread**.
- With the 0.8 GI bindings, `get_data()` returns a Python `bytes` copy. Wrapping it with `numpy.frombuffer(data, dtype)` costs one copy per frame. [I]

### Errors [V]

- Errors come back as `GLib.Error` with `.domain` (a quark string), `.code` and `.message`.

    - `arv-device-error-quark` maps to `Aravis.DeviceError`: `WRONG_FEATURE, FEATURE_NOT_FOUND, NOT_CONNECTED, PROTOCOL_ERROR, TRANSFER_ERROR, TIMEOUT, NOT_FOUND, INVALID_PARAMETER, GENICAM_NOT_FOUND, NO_STREAM_CHANNEL, NOT_CONTROLLER, UNKNOWN`.
    - `arv-gc-error-quark` maps to `Aravis.GcError`: `PROPERTY_NOT_DEFINED, PVALUE_NOT_DEFINED, INVALID_PVALUE, EMPTY_ENUMERATION, OUT_OF_RANGE, NO_DEVICE_SET, NO_EVENT_IMPLEMENTATION, NODE_NOT_FOUND, ENUM_ENTRY_NOT_FOUND, INVALID_LENGTH, READ_ONLY, SET_FROM_STRING_UNDEFINED, GET_AS_STRING_UNDEFINED, INVALID_BIT_RANGE, INVALID_SYNTAX`.
    - Other domains exist: `arv-chunk-parser-error-quark`, `arv-dom-document-error-quark` and `arv-xml-schema-error-quark`.
- Match errors with `e.matches(Aravis.DeviceError.quark(), Aravis.DeviceError.TIMEOUT)`, or compare `e.domain == 'arv-device-error-quark'`. [I, standard PyGObject]
- The device emits a **`control-lost`** signal when it disconnects, for example `dev.connect('control-lost', cb)`. [I; exists in `arvdevice.c` signals]
- In the 0.8 Python examples, "no camera" sometimes shows up as `TypeError`, for example `Aravis.Camera(name=...)` failing construction. Catch both `GLib.Error` and `TypeError`. [V] (`tests/python/arv-feature-test.py`)

### "Newest only" idiom

- **ArvStream has no StreamBufferHandlingMode** [V]. The model is two `GAsyncQueue`s: an input queue of empty buffers and an output queue of filled ones. When the input queue is empty, the frame is dropped and `n_underruns` goes up. [V] (`arvuvstream.c`)
- Idioms [I]:

    1. **Drain to newest:** `buf = timeout_pop_buffer(t)`, then loop `nxt = try_pop_buffer()`. For each `nxt`, push `buf` back and keep `nxt`. You end with the newest frame and every older one recycled.
    2. **Single-frame acquisitions:** this suits a scanner that triggers per capture. Use software or hardware trigger mode, `push` N buffers, call `software_trigger()`, then `timeout_pop_buffer`. There are never stale frames. Or call `cam.acquisition(timeout)` for one shot.
    3. Keep **2–3 buffers**, since each 20 MP Mono8 buffer is about 20 MB.

### Thread safety [V] (`docs/reference/aravis/thread-safety.md`)

- "Aravis is not thread safe ... one can not use the same object simultaneously from different threads, without using mutexes. But it is perfectly fine to use different aravis objects in different threads, with the exception of ArvInterface instances."
- Callbacks and signals run on the internal stream thread. In that context, **only** `push_buffer`, `pop_buffer`, `try_pop_buffer` and `timeout_pop_buffer` are safe. These four are thread safe anywhere. A blocking `Device` API in the driver should therefore hold its own lock around all `ArvDevice` and `ArvCamera` calls.
- PyGObject releases the GIL during C calls into introspected libraries. [I, standard PyGObject behaviour]

---

## 4. IDS peak GenTL producer

- **Current version:** IDS switched to year.month numbering. **IDS peak 26.06** is current, with the U3V Transport Layer at **2.0.0.0**. The previous release was 2.21 (U3V TL 1.22.0.0). [V] (https://en.ids-imaging.com/files/downloads/ids-peak/readme/ids-peak-linux-readme-26.06_EN.html and the `-windows-` equivalent)
- **Platforms:** Windows 10/11 64-bit, and Linux x86-64 and arm64 (tested on Ubuntu 26.04 and 25.10, Debian 12 and 13, Jetson and Raspberry Pi OS). There is **no macOS build**. [V]

### Linux
Setup steps: [Fedora](../setup/fedora.md#gentl) (archive), [Ubuntu](../setup/ubuntu.md#gentl).

- There are two routes: the IDS apt repo, or the `ids-peak_<ver>_<arch>.tgz` archive. The repo needs IDS webstore credentials in `/etc/apt/auth.conf.d/`. Its source line is `deb [signed-by=/etc/apt/keyrings/ids-archive-keyring.gpg] https://repo.ids-imaging.com/ubuntu noble main`, and the package is `ids-peak`. [V] (26.06 readme)
- **CTI files** are `ids_u3vgentl.cti`, `ids_gevgentl.cti` and, with the uEye TL, `ids_ueyegentl.cti`. In 26.06 the archive layout is `<root>/lib/<arch>/ids-peak/cti/`. Older archives used `lib/ids/cti`. [V] (readme file tree)
- The Debian package "has the same structure" under `/usr`. Community reports give `/usr/lib/ids/cti` (CVB forum, ids-peak 2.17; several GitHub repos). [I] Confirm with `dpkg -L ids-peak-u3v-gentl 2>/dev/null | grep cti` or `find /usr -name 'ids_u3vgentl.cti'`.
- **`GENICAM_GENTL64_PATH`:** for the archive, IDS's start scripts and CMake-generated scripts set it to the `cti` dir. [V]

    - For your own programs, the readme tells you to set it yourself: `GENICAM_GENTL64_PATH=$GENICAM_GENTL64_PATH:/opt/ids_peak_<ver>_<arch>/lib/<arch>/ids-peak/cti`.
    - One user reports the Debian package updating it to `/usr/lib/ids/cti`. [I] (https://forum.commonvisionblox.com/t/camera-access-chunk-data-access-with-ids-camera/2437)
    - The archive's `cti` folder also holds IDS's proxy producer, which broke opening on Fedora. Name `ids_u3vgentl.cti` itself instead ([IDS's proxy producer](#2026-10-22-linux-fedora-on-asahi-arm64-gentl-and-aravis)). [V]
- The archive also needs `LD_LIBRARY_PATH` for IDS libs. Scripts in `share/ids-peak/scripts` cover the udev rule (`ids_install_udev_rule.sh`) and usbfs (`ids_set_usb_mem_size.sh`). [V]

### Windows
Setup steps: [Windows](../setup/windows.md#gentl). IDS's producer ran on Windows on 2026-10-23 ([ids-u3-36p0xcp.md](ids-u3-36p0xcp.md#last-run)).

- The installer offers runtime, standard and extended setups. All of them include "USB3 Vision camera drivers" and the **U3VK** transport layer, described as "GenTL Producer for IDS USB3 Vision cameras ... **including a driver** to improve USB performance". [V] (26.06 Windows readme)
- **CTI path:** `C:\Program Files\IDS\ids_peak\ids_u3vgentl\64\ids_u3vgentlk.cti`. [V] IDS's own `ids-imaging/ids-peak-examples` repo prints this key (csharp/Reconnect/README.md), and it matches other users' DLL dumps.
- The installer adds the producer dir to `GENICAM_GENTL64_PATH`. [I] This is the GenTL convention, and the readme says the Proxy Producer "registers ... by adding its path to GENICAM_GENTL64_PATH". The notes don't record how the Windows rig's variable was set.

### Non-IDS cameras on IDS's producer

- **No.** The IDS peak 2.0 release notes state that IDS peak "does not allow the use of third party cameras in combination with IDS transport layers". They also say third-party TLs aren't shown, because vendors lock functions or interpret GenTL differently. IDS peak 1.3 was the last version where third-party products could be used. [V via search-result excerpts of en.ids-imaging.com and ids-imaging.us release notes 1.3 and 2.0; the pages are behind Cloudflare and couldn't be fetched directly]
- The readme repeatedly says "GenTL Producer **for IDS** USB3 Vision cameras". [V]
- **Consequence:** a FLIR or other non-IDS U3V camera needs that vendor's own producer under the GenTL backend (Spinnaker's `FLIR_GenTL*.cti`, pylon's `ProducerU3V.cti`, and so on), or Aravis.

### Windows USB driver exclusivity

- U3VK installs an IDS kernel driver bound to IDS cameras (USB VID 1409). [V that a driver is installed; I that it binds by VID]
- On Windows only one driver can bind a USB device at a time. While IDS's driver owns the camera, a WinUSB/libusb-based stack can't open it, and neither can another vendor's driver-based producer.

    - That covers Aravis on MSYS2, and Spinnaker/pylon producers if they even accepted the camera.
    - Switching means rebinding the driver in Device Manager or Zadig. [I, general Windows USB driver model; IDS documents no shared-driver mode]
- Other vendors' producers that do open third-party U3V cameras (for example Stemmer CVB, MVTec) use their own driver installers for the same reason. [I]

### IDS-specific operational notes [V] (readmes)

- uEye XCP/XLE/XLS models **don't work on USB 2.0 at all**.
- **ASMedia USB controllers** have known issues with XCP. The workaround is to set DataStream node `U3vStreamChannelTransferRequestCount = 1` (default 6).
- If usbfs memory can't be raised, set `U3VStreamChannelTransferRequestMode = Manual` and lower `U3VStreamChannelTransferRequestCount`. These are data-stream (GenTL DS) nodes. You can reach them through the GenTL DS nodemap but not through Aravis.

---

## 5. Harvesters vs. `genicam` directly

### Facts

- **`harvesters`** [V] (PyPI; GitHub):

    - Latest release is **1.4.3** (2024-05-16), a pure-Python `py3-none-any` wheel under Apache-2.0. It requires `genicam>=1.2` and `numpy`, with no `requires-python`.
    - The last commit on `master` was 2024-05-08, so there has been **no release or commit for about 2.5 years**. The repo isn't archived and issues keep arriving (open issues up to #508, August 2026), but the maintainer rarely answers.
    - Notable open issues:

        - **#508** (2026-08): `ImageAcquirer.fetch()`/`try_fetch()` **holds the GIL while waiting** and starves other threads. PySpin's equivalent call doesn't.
        - #507: `__version__` reports 1.4.2.
        - #502: memory growth on create/destroy cycles with some producers.
        - #487: SIGSEGV on Basler U3V producer init/deinit.
        - #475: `Harvester.update()` breaks existing connections.
- **`genicam`** (EMVA "official Python binding of GenICam", GenICam licence `LicenseRef-GenICam-1.6`) [V] (PyPI JSON):

    - Latest is **1.6.0** (2026-09-01). Earlier: 1.5.1 (2025-11), 1.5.0 (2025-08), 1.4.0 (2024-05).
    - Wheels exist for **cp310, cp311, cp312, cp313 and cp314** on **win_amd64, manylinux2014_x86_64, manylinux2014_aarch64, manylinux2014_armv7l and macosx_13_0_arm64**. There is no sdist, no musllinux build and no free-threaded build.
    - That covers the 3.11–3.14 CI matrix on all three OSes. The macOS arm64 wheel is new; issue #497 asked for it. CI on Intel macOS runners would have no wheel. [I] (no macosx x86_64 wheel listed)
    - Its own docs say the `gentl` sub-module is "**[TO BE DOCUMENTED]**". The only documentation is Harvesters' source and the GenTL standard.
- **`genicam.gentl` API**, introspected from genicam 1.6.0 on this Mac [V]:

    - `GenTLProducer.create_producer()`, then `.open(cti_path)`, then `.create_system()`, which gives a `System` with `.open()`, `.update_interface_info_list(timeout_ms)` and `.interface_info_list`.
    - Each interface info gives `.create_interface()`, then `Interface.open()`, `.update_device_info_list(timeout_ms)` and `.device_info_list`.
    - `DeviceInfo` has `.vendor .model .serial_number .id_ .user_defined_name .access_status .create_device()`.
    - `Device` has `.open(DEVICE_ACCESS_FLAGS_LIST.DEVICE_ACCESS_EXCLUSIVE|CONTROL|READONLY)`, `.remote_port` (camera features), `.local_port` (TL device module), `.data_stream_ids`, `.create_data_stream()`, `.register_event()` and `.timestamp_frequency`.
    - `DataStream` has `.open(id)`, `.port` (DS nodemap, for StreamBufferHandlingMode and the IDS U3V nodes), `.payload_size`, `.defines_payload_size()`, `.buffer_announce_min`, `.announce_buffer(BufferToken(bytearray, ctx))`, `.queue_buffer(buf)`, `.start_acquisition(ACQ_START_FLAGS_LIST.ACQ_START_FLAGS_DEFAULT, -1)`, `.stop_acquisition(ACQ_STOP_FLAGS_LIST.ACQ_STOP_FLAGS_KILL)`, `.flush_buffer_queue(ACQ_QUEUE_TYPE_LIST.ACQ_QUEUE_ALL_DISCARD | ACQ_QUEUE_OUTPUT_DISCARD | ...)`, `.revoke_buffer()`, `.num_underrun`, `.num_delivered` and `.register_event(EVENT_TYPE_LIST.EVENT_NEW_BUFFER)`.
    - `EventManagerNewBuffer(event_token)` has `.update_event_data(timeout_ms)`, which raises `TimeoutException`, and `.buffer`, `.flush_event_queue()` and `.kill()`.
    - `Buffer` has `.raw_buffer .is_complete() .frame_id .timestamp_ns .timestamp .width .height .pixel_format .data_size .payload_type .parts`.
    - Exceptions are a `GenericException` hierarchy, including `TimeoutException`, `ResourceInUseException`, `NotAvailableException`, `AccessDeniedException`, `IoException` and `InvalidParameterException`, among others.
- **Feature access with genicam directly** [V] (Harvesters core.py):

    1. Read `port.url_info_list[0].url`.
    2. Parse `local:///file.zip;ADDR;SIZE` (hex). The URL can also be `file:` or `http:`.
    3. Read the XML or zip with `port.read(addr, size)`.
    4. Load it with `NodeMap().load_xml_from_zip_file/_from_file/_from_string`.
    5. Write a small `genapi.AbstractPort` subclass whose `read` and `write` forward to `gentl.Port`. Harvesters' `ConcretePort` is about 30 lines.
    6. Call `node_map.connect(concrete_port, port.name)`.
    Features are then reached as `node_map.ExposureTime.value`, `.min`, `.max` and `.inc`, with `.symbolics` for enum entries, `execute()` for commands and `get_access_mode()`.

### How hard is genicam directly?
Moderate. The code Harvesters actually uses for one-camera acquisition comes to about 250–400 lines. It covers:

- producer → system → interface → device enumeration
- device open
- XML retrieval and NodeMap wiring, covering `local:`, zipped and `file:` URLs
- announce, queue and start
- an event-wait loop
- cleanup in the correct reverse order: stop, flush, revoke, close stream, close device, close interface, close system, close producer

The hard part is the missing documentation. You learn the API from Harvesters' source and the GenTL spec. [I]

### Recommendation: **use `genicam` directly and don't depend on Harvesters**

1. **Maintenance:** Harvesters hasn't released or committed since May 2024 and has unanswered crash and leak reports. EMVA actively releases `genicam` (1.5.0, 1.5.1, 1.6.0 in the last 14 months), with wheels for cp311–cp314 on all three CI OSes.
2. **Fit with the project's design** (ADR 0001, blocking and framework-free): Harvesters adds its own background threads, callbacks, a `with ia.fetch()` ownership model and `update()` quirks (#475). They would have to be undone to fit the `Device` contract. Driving GenTL directly gives exact control over buffer count, newest-only behaviour (DS `StreamBufferHandlingMode` when the producer exposes it, or `flush_buffer_queue(ACQ_QUEUE_OUTPUT_DISCARD)` before a trigger), open and close order, and exclusive access.
3. **Fewer dependencies:** one compiled wheel (`genicam`) instead of `genicam` plus Harvesters' pinned behaviour. Harvesters only adds numpy, which is already a dependency.
4. **IDS-specific nodes:** the DS-module nodes IDS documents, such as `U3vStreamChannelTransferRequestCount`, need the DS port nodemap. Genicam gives direct access to it. Harvesters exposes it only indirectly.
5. **Risk to plan for:** the GIL problem in #508 most likely sits in the `genicam` binding's `update_event_data` rather than in Harvesters' Python code [I]. Wait on events with **short timeouts in a loop** (for example 50–100 ms) so other threads get scheduled, and test it.

    - Use Harvesters' `core.py` (Apache-2.0) as the reference implementation, and credit it if any code is adapted. A thin optional "Harvesters-compatible" path isn't worth keeping.
    - Declare `genicam` as an extra (for example `[gentl]`) and import it lazily, as the project's conventions require.
    - `genicam`'s licence is the GenICam licence, not OSI. Check that it's compatible with distributing under AGPLv3 as an optional dependency (installing it is the user's choice). [I]

---

## 6. USB3 Vision GenTL producers on macOS (quick check)

- **IDS peak has no macOS release** (Windows and Linux only). [V]
- **Basler pylon for macOS:** pylon 6.1.2 release notes added "a GenTL producer ... that allows using Basler cameras (GigE or USB 3.0)", and mention ProducerU3V.cti/ProducerGEV.cti fixes. pylon 26.06 supports macOS Sonoma or newer. It is **Basler-cameras-only** and wouldn't open the IDS camera. [V for existence from search excerpts of Basler release notes and the pypylon PyPI page; I for exclusivity]
- **Aravis 0.9.0** (dev series) added an "experimental" GenTL producer and consumer. It is development only and unsuitable for the stable driver. [V] (Aravis NEWS.md)
- No other vendor (Stemmer CVB, MVTec, Euresys, Balluff/MATRIX VISION) is known to ship a third-party-capable USB3 Vision GenTL producer for macOS. [I]
- FLIR's Spinnaker does ship a producer for its own cameras (see Hardware runs, GenTL on macOS). [V]
- On macOS, **Aravis 0.8 is the only practical backend** for the IDS camera.

---

## Sources

- Aravis 0.8.36 source (headers, `docs/reference/aravis/{usb,thread-safety,building}.md`, `src/aravis.rules`, `src/arvuvstream.c`, `tests/python/*.py`): https://github.com/AravisProject/aravis/tree/0.8.36
- Aravis NEWS on main: https://github.com/AravisProject/aravis/blob/main/NEWS.md ; issues #887, #492, #999, #1092
- Homebrew formulae: https://github.com/Homebrew/homebrew-core/blob/HEAD/Formula/a/aravis.rb , .../p/pygobject3.rb , .../g/glib.rb ; https://formulae.brew.sh/api/formula/aravis.json
- PyGObject: https://pypi.org/project/PyGObject/ ; https://pygobject.gnome.org/getting_started.html ; pygobject-3.58.1 `meson.build`
- pycairo: https://pypi.org/project/pycairo/
- Ubuntu/Launchpad: https://launchpad.net/ubuntu/+source/aravis ; Debian packaging: https://sources.debian.org/src/aravis/0.8.36-2/debian/
- IDS peak readmes: https://en.ids-imaging.com/files/downloads/ids-peak/readme/ids-peak-linux-readme-26.06_EN.html , https://en.ids-imaging.com/files/downloads/ids-peak/readme/ids-peak-windows-readme-26.06_EN.html (also 2.21)
- IDS peak 2.0 / 1.3 release notes (third-party policy): https://en.ids-imaging.com/release-note/items/release-notes-ids-peak-2-0.html , https://en.ids-imaging.com/release-note/items/release-notes-ids-peak-1-3.html
- IDS examples (Windows cti path): https://github.com/ids-imaging/ids-peak-examples (csharp/Reconnect/README.md)
- CVB forum (Linux cti path report): https://forum.commonvisionblox.com/t/camera-access-chunk-data-access-with-ids-camera/2437
- Harvesters: https://pypi.org/project/harvesters/ ; https://github.com/genicam/harvesters (issues #475, #487, #497, #502, #503, #507, #508)
- genicam: https://pypi.org/project/genicam/
- Basler pylon macOS: https://www2.baslerweb.com/media/downloads/documents/release_notes/ReleaseNotes~6.txt ; https://pypi.org/project/pypylon/
