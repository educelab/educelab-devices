"""``el-devices genicam``, against the fake Aravis and ``genicam`` libraries."""

import builtins
import re
import sys
import zlib

import numpy as np
import pytest

from educelab.devices.app.cli import main
from educelab.devices.cameras import aravis, gentl
from educelab.devices.cameras._genicam import BufferStatus, GenICamCamera
from educelab.devices.errors import DeviceError
from fakes.aravis import FakeRepository
from fakes.genicam import FakeCamera, FrameSpec
from fakes.gentl import PRODUCER, FakeGenicam

MONO = "4108000001"
COLOR = "4108000002"


def cameras(**options):
    return [
        FakeCamera(MONO, "U3-36P0XCP-M", **options),
        FakeCamera(COLOR, "U3-36P0XCP-C", color=True, **options),
    ]


@pytest.fixture(autouse=True)
def quick_drain(monkeypatch):
    # A fake stream stops receiving the moment its camera stops sending.
    monkeypatch.setattr(aravis, "_DRAIN_QUIET_S", 0.0)


@pytest.fixture
def repository(monkeypatch):
    repository = FakeRepository(cameras())
    monkeypatch.setattr(aravis, "load_aravis", lambda: repository)
    return repository


@pytest.fixture
def genicam(monkeypatch):
    genicam = FakeGenicam(cameras())
    monkeypatch.setattr(gentl, "load_genicam", lambda: genicam)
    monkeypatch.setattr(gentl, "find_producers", lambda: [PRODUCER])
    return genicam


@pytest.fixture(params=["aravis", "gentl"])
def backend(request):
    request.getfixturevalue("repository" if request.param == "aravis" else "genicam")
    return request.param


def sims(backend, request):
    library = request.getfixturevalue(
        "repository" if backend == "aravis" else "genicam"
    )
    return library.cameras


def test_backend_is_required():
    with pytest.raises(SystemExit):
        main(["genicam"])


def test_lists_cameras_without_opening_them(backend, capsys, request):
    assert main(["genicam", "--backend", backend, "--frames", "0"]) == 0
    out = capsys.readouterr().out
    assert f"{MONO}  U3-36P0XCP-M" in out
    assert f"{COLOR}  U3-36P0XCP-C" in out
    assert all(not sim.opened for sim in sims(backend, request))


def test_benchmarks_every_camera_at_once(backend, capsys, request):
    assert main(["genicam", "--backend", backend, "--frames", "3"]) == 0
    out = capsys.readouterr().out
    assert "Capturing 3 frame(s) from 2 camera(s) at once" in out
    assert f"{MONO}: IDS Imaging U3-36P0XCP-M, firmware" in out
    assert f"{MONO}: 3/3 captured" in out
    assert f"{COLOR}: 3/3 captured" in out
    assert "timestamp offset" in out
    assert "frames/s" in out
    assert all(not sim.opened for sim in sims(backend, request))


def test_reports_each_cameras_link_speed(monkeypatch, capsys):
    usb2 = FakeCamera(COLOR, without=["DeviceLinkSpeed"], usb_speed="HighSpeed")
    monkeypatch.setattr(
        aravis, "load_aravis", lambda: FakeRepository([FakeCamera(MONO), usb2])
    )
    assert main(["genicam", "--backend", "aravis", "--frames", "1"]) == 0
    out = capsys.readouterr().out
    lines = {
        line.split(":")[0]: line for line in out.splitlines() if "firmware" in line
    }
    assert "link 625 MB/s, throughput limit" in lines[MONO]
    assert "link 60 MB/s, throughput limit" in lines[COLOR]


def test_reports_each_cameras_counters_after_the_run(genicam, capsys):
    assert main(["genicam", "--backend", "gentl", "--frames", "3"]) == 0
    out = capsys.readouterr().out
    report = out.split(f"{MONO}: 3/3 captured")[1].split(f"{COLOR}:")[0]
    assert "counters: frames_started " in report
    assert "transmit_failures 0" in report
    assert re.search(r"host received ~[\d.]+ frames/s", report)


def test_reports_what_the_counters_did_during_the_run(genicam, capsys):
    sim = genicam.cameras[0]
    next_frame = sim.next_frame

    def recover_once_then_send():
        if sim.frames_grabbed == 1:
            sim.set("USB3LinkRecoveryCount", sim.get("USB3LinkRecoveryCount") + 1)
        return next_frame()

    sim.next_frame = recover_once_then_send
    args = ["--serial", MONO, "--frames", "3"]
    assert main(["genicam", "--backend", "gentl", *args]) == 0
    out = capsys.readouterr().out
    during = next(line for line in out.splitlines() if "during the run" in line)
    assert "link_recoveries +1" in during
    assert "frames_delivered +" in during
    assert "buffers_" not in during


def test_a_camera_without_stream_counters_shows_its_own(repository, capsys):
    assert main(["genicam", "--backend", "aravis", "--frames", "1"]) == 0
    out = capsys.readouterr().out
    assert "counters: transmit_failures 0, link_recoveries 0" in out
    assert "host received" not in out


def test_a_cameras_first_failure_shows_its_counters_then(genicam, capsys):
    genicam.cameras[0].buffer_count = 0  # every grab times out
    args = ["--serial", MONO, "--frames", "3"]
    assert main(["genicam", "--backend", "gentl", *args]) == 1
    out = capsys.readouterr().out
    assert out.count(f"{MONO}: first failure, at capture 1") == 1
    line = next(line for line in out.splitlines() if "first failure" in line)
    assert "StreamStalled" in line and line.count("buffers_queued") == 1
    assert out.count("failed:") == 3


def test_a_first_failure_other_than_a_stall_shows_the_counters(
    genicam, capsys, monkeypatch
):
    def broken(*args):
        raise DeviceError("unreadable")

    monkeypatch.setattr(GenICamCamera, "_take", broken)
    args = ["--serial", MONO, "--frames", "1"]
    assert main(["genicam", "--backend", "gentl", *args]) == 1
    line = next(
        line for line in capsys.readouterr().out.splitlines() if "first failure" in line
    )
    assert "counters: " in line and "buffers_queued" in line


def test_reports_bit_depth_and_timestamp_source(monkeypatch, capsys):
    repository = FakeRepository([FakeCamera(MONO, formats=["Mono8", "Mono10g40IDS"])])
    monkeypatch.setattr(aravis, "load_aravis", lambda: repository)
    args = ["--frames", "1", "--pixel-format", "Mono10g40IDS"]
    assert main(["genicam", "--backend", "aravis", *args]) == 0
    out = capsys.readouterr().out
    assert "10-bit pixels" in out
    assert "from the latch" in out


def test_saved_10_bit_frames_record_their_depth(monkeypatch, tmp_path):
    sim = FakeCamera(MONO, formats=["Mono8", "Mono10g40IDS"])
    sim.queue_frames(FrameSpec(status=BufferStatus.MISSING_TRAILER))
    monkeypatch.setattr(aravis, "load_aravis", lambda: FakeRepository([sim]))
    args = ["--frames", "1", "--pixel-format", "Mono10g40IDS"]
    main(
        [
            "genicam",
            "--backend",
            "aravis",
            *args,
            "--save-missing-trailer",
            str(tmp_path),
        ]
    )
    data = next(tmp_path.iterdir()).read_bytes()
    assert data[data.index(b"sBIT") + 4] == 10
    assert data.index(b"sBIT") < data.index(b"IDAT")
    # Shifted up to fill 16 bits, as sBIT means: the low 6 bits are empty.
    start = data.index(b"IDAT") + 4
    length = int.from_bytes(data[start - 8 : start - 4], "big")
    rows = zlib.decompress(data[start : start + length])
    pixels = np.frombuffer(rows, ">u2", offset=1, count=sim.width)
    assert pixels.any() and not (pixels & 0x3F).any()


def test_a_camera_without_a_latch_is_timed_by_arrival(monkeypatch, capsys):
    repository = FakeRepository([FakeCamera(MONO, without={"TimestampLatch"})])
    monkeypatch.setattr(aravis, "load_aravis", lambda: repository)
    assert main(["genicam", "--backend", "aravis", "--frames", "2"]) == 0
    out = capsys.readouterr().out
    assert "from frame arrivals" in out
    assert f"{MONO}: 2/2 captured" in out


def test_a_camera_that_cant_be_timed_is_benchmarked_without_not_before(
    monkeypatch, capsys
):
    # GenTL reports no arrival times, so a latchless camera has no offset.
    genicam = FakeGenicam([FakeCamera(MONO, without={"TimestampLatch"})])
    monkeypatch.setattr(gentl, "load_genicam", lambda: genicam)
    monkeypatch.setattr(gentl, "find_producers", lambda: [PRODUCER])
    assert main(["genicam", "--backend", "gentl", "--frames", "2"]) == 0
    out = capsys.readouterr().out
    assert f"{MONO}: 2/2 captured" in out
    assert "frames can't be timed" in out
    assert "exposure start" not in out


def test_a_camera_without_auto_exposure_takes_an_exposure(monkeypatch, capsys):
    repository = FakeRepository([FakeCamera(MONO, without={"ExposureAuto"})])
    monkeypatch.setattr(aravis, "load_aravis", lambda: repository)
    args = ["--frames", "1", "--exposure", "0.002"]
    assert main(["genicam", "--backend", "aravis", *args]) == 0
    assert "exposure 2 ms" in capsys.readouterr().out


def test_reports_frames_dated_by_their_trigger(monkeypatch, capsys):
    sim = FakeCamera(MONO, without={"TimestampLatch"}, ready_after=0.0)
    repository = FakeRepository([sim])
    monkeypatch.setattr(aravis, "load_aravis", lambda: repository)
    args = ["--frames", "2", "--trigger", "software"]
    assert main(["genicam", "--backend", "aravis", *args]) == 0
    out = capsys.readouterr().out
    assert "2 frame(s) dated by their trigger" in out
    assert "dropped 0 stale" in out


def test_reports_dropped_frames(repository, capsys):
    sim = repository.cameras[0]
    sim.queue_frames(FrameSpec(timestamp_ns=sim.device_time_ns() - 10**9))
    main(["genicam", "--backend", "aravis", "--serial", MONO, "--frames", "1"])
    assert "dropped 1 stale, 0 incomplete" in capsys.readouterr().out


def test_software_trigger(backend, capsys):
    args = ["--frames", "2", "--trigger", "software"]
    assert main(["genicam", "--backend", backend, *args]) == 0
    out = capsys.readouterr().out
    assert out.count("trigger Software") == 2
    assert out.count("2/2 captured") == 2


def test_unknown_serial_fails(backend, capsys):
    assert main(["genicam", "--backend", backend, "--serial", "99999999"]) == 1
    assert "99999999" in capsys.readouterr().err


def test_a_camera_two_producers_list_is_used_once(monkeypatch, capsys):
    genicam = FakeGenicam(cameras())
    monkeypatch.setattr(gentl, "load_genicam", lambda: genicam)
    monkeypatch.setattr(gentl, "find_producers", lambda: [PRODUCER, PRODUCER])
    assert main(["genicam", "--backend", "gentl", "--frames", "1"]) == 0
    out = capsys.readouterr().out
    assert "Capturing 1 frame(s) from 2 camera(s)" in out


def test_without_aravis_points_to_the_install_steps(monkeypatch, capsys):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "gi" or name.startswith("gi."):
            raise ImportError("No module named 'gi'")
        return real_import(name, *args, **kwargs)

    monkeypatch.delitem(sys.modules, "gi", raising=False)
    monkeypatch.setattr(builtins, "__import__", fake_import)
    assert main(["genicam", "--backend", "aravis"]) == 1
    assert "educelab-devices/setup/" in capsys.readouterr().err


def test_without_a_producer_says_so(monkeypatch, capsys):
    monkeypatch.setattr(gentl, "load_genicam", lambda: FakeGenicam([]))
    monkeypatch.setattr(gentl, "find_producers", list)
    assert main(["genicam", "--backend", "gentl"]) == 1
    assert "GENICAM_GENTL64_PATH" in capsys.readouterr().err


def test_bandwidth_counts_packed_pixels_as_sent(monkeypatch, capsys):
    from educelab.devices.app import _capture

    rates = []
    original = _capture._streaming_rate
    monkeypatch.setattr(
        _capture,
        "_streaming_rate",
        lambda stamps, frame_bytes: (
            rates.append(frame_bytes) or original(stamps, frame_bytes)
        ),
    )
    sim = FakeCamera(MONO, formats=["Mono8", "Mono10g40IDS"])
    repository = FakeRepository([sim])
    monkeypatch.setattr(aravis, "load_aravis", lambda: repository)
    args = ["--frames", "2", "--pixel-format", "Mono10g40IDS"]
    assert main(["genicam", "--backend", "aravis", *args]) == 0
    assert rates == [sim.width * sim.height * 10 // 8]


def test_producer_picks_the_gentl_producer(monkeypatch, capsys):
    genicam = FakeGenicam(cameras(), producers=[PRODUCER, "/opt/other.cti"])
    monkeypatch.setattr(gentl, "load_genicam", lambda: genicam)
    monkeypatch.setattr(gentl, "find_producers", lambda: [PRODUCER, "/opt/other.cti"])
    args = ["--backend", "gentl", "--producer", "/opt/other.cti", "--frames", "1"]
    assert main(["genicam", *args]) == 0
    assert set(genicam.producers_opened) == {"/opt/other.cti"}


def test_producer_needs_the_gentl_backend(repository, capsys):
    args = ["--backend", "aravis", "--producer", PRODUCER, "--frames", "0"]
    assert main(["genicam", *args]) == 1
    assert "--producer" in capsys.readouterr().err


def test_gain_is_rounded_to_one_the_camera_keeps(monkeypatch, capsys):
    vendor = "IDS Imaging Development Systems GmbH"
    sim = FakeCamera(MONO, vendor=vendor, auto=False, ids_nodes=True)
    monkeypatch.setattr(aravis, "load_aravis", lambda: FakeRepository([sim]))
    assert main(["genicam", "--backend", "aravis", "--frames", "1", "--gain", "6"]) == 0
    assert sim.get("Gain") == 2.0
    assert "gain 6.021 dB" in capsys.readouterr().out


@pytest.mark.parametrize("gain", ["30", "-5"])
def test_a_gain_past_the_cameras_choices_is_refused(monkeypatch, capsys, gain):
    vendor = "IDS Imaging Development Systems GmbH"
    sim = FakeCamera(MONO, vendor=vendor, auto=False, ids_nodes=True)
    monkeypatch.setattr(aravis, "load_aravis", lambda: FakeRepository([sim]))
    args = ["--frames", "1", "--gain", gain]
    assert main(["genicam", "--backend", "aravis", *args]) == 1
    assert "outside 0 to 18.06 dB" in capsys.readouterr().err
    assert sim.get("Gain") == 1.0


def test_previews_each_camera_after_the_captures(backend, capsys):
    args = ["--frames", "1", "--preview", "3", "--region", "0.25,0.25,0.5,0.5"]
    assert main(["genicam", "--backend", backend, *args]) == 0
    out = capsys.readouterr().out
    # The 6 rows don't split at a quarter, so the region rounds inward.
    assert "preview: 4x2 Mono8, region 0.25,0.3333,0.5,0.3333" in out
    assert out.count("region 0.25,0.3333,0.5,0.3333") == 2
    assert out.count("3 frame(s)") == 2


def test_a_preview_region_off_the_sensor_fails(backend, capsys):
    args = ["--frames", "1", "--preview", "--region", "0.9,0.9,0.5,0.5"]
    assert main(["genicam", "--backend", backend, *args]) == 1
    assert "region" in capsys.readouterr().err
