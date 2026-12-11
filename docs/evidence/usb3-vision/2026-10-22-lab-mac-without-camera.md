# 2026-10-22: Aravis and genicam checked on a lab Mac, without a camera

What the libraries do, checked against the real modules with no camera attached.

## Setup

This section covers Aravis 0.8.36 (Homebrew), PyGObject 3.58.1 and pycairo 1.29.2 built into the project venv (Python 3.15, macOS 27, arm64), 2026-10-22. [V] for everything here, on that machine.

## Results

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

The GenTL hardware run on FLIR's producer checked the stream lifecycle, `TLParamsLocked` and `timestamp_ns` ([GenTL on macOS](2026-10-22-macos-gentl.md)). On IDS's producer, busy detection worked (Linux, 2026-10-22; [ids-u3-36p0xcp.md](../ids-u3-36p0xcp/2026-10-22-linux-asahi.md#gentl-on-linux)). Not recorded for IDS's producer:

- the `StreamBufferHandlingMode` node on IDS's data stream
- `TLParamsLocked` on the IDS camera
- which exception a camera held by another process raises (the IDS page says only that the driver reports `DeviceBusy`)
