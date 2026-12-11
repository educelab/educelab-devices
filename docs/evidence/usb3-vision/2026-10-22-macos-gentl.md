# 2026-10-22: GenTL on macOS, through Spinnaker's producer

The first GenTL hardware runs, on FLIR's producer.

## Setup

- Host: the lab Mac (macOS 27, Apple Silicon), Spinnaker SDK 4.4.0.246 and its GenTL producer.
- Camera: CM3-U3-50S5M `20298452`, Python 3.12, genicam 1.6.0.

## Background

Spinnaker installs a GenTL producer on macOS, in `/usr/local/lib/spinnaker-gentl`, and sets `GENICAM_GENTL64_PATH` to it. Through it, `genicam` lists the five CM3-U3-50S5M cameras by FLIR serial number, with addresses like `USB\VID_1E10&SRL_0135D4E2`. [V] So a macOS GenTL producer does exist, for FLIR cameras. The finding that there's no macOS producer ([research notes, section 6](2026-10-21-research-notes.md#6-usb3-vision-gentl-producers-on-macos-quick-check)) holds only for IDS cameras.

## Results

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
