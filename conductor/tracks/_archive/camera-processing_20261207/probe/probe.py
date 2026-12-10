"""Black level, processing and chunk probe for GenICam cameras
(camera-processing_20261207, Task 1.1).

    venv/bin/python conductor/tracks/_archive/camera-processing_20261207/probe/probe.py CHECK \
        [--backend aravis|spinnaker|gentl] [--serial S ...] [--formats F ...]

Checks, from the track's plan:

    nodes       every black level, processing, chunk and sensor-size node, with
                its access, value and range in each pixel format, and the nodes
                each one refers to in the camera's XML (saved as <serial>.xml)
    black       (a) dark frames with the cap on at several BlackLevel values in
                each format, beside every BlackLevel node and chunk BlackLevel;
                exposure and gain at the opening BlackLevel; then, cap off, a
                shortest-exposure frame under room light
    processing  (b) processing nodes in each format, whether a pixel format
                change resets them, couplings to their switches and auto modes,
                the SaturationEnabled drift, Mono8 sharpening, and read cost
    chunks      (c) chunk nodes, whether ChunkModeActive writes while acquiring,
                what each backend reads from each frame, the exposure each frame
                reports after a write, and what chunk mode costs
    all         nodes, processing, chunks, then black
    dark        cap on: the offset against gain, past 100 ms, with clamping
                off, under BlackLevelAuto, and binned
    followup    cap off: Mono8 sharpening, exposure across a format change, and
                whether chunk mode outlives a close
    restore     nothing; with --baseline DIR, puts the cameras back as an
                earlier run found them

Every camera listed (or attached) opens, and each check runs on each in turn.
The black check asks for the caps to go on, then off; --yes skips the prompts.
Processing and chunks want a dim, still scene. Results go to
probe/results/<time>-<check>/, with a summary printed as it runs. Nodes the
probe writes, and any other node that moved, are put back as found at the end.
"""

import argparse
import json
import math
import re
import struct
import sys
import time
import traceback
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from educelab.devices.errors import DeviceError

HERE = Path(__file__).resolve().parent

# Nodes the probe reads, by name. Case-insensitive, anywhere in the name.
FAMILIES = re.compile(
    r"black|dark|clamp|pedestal|optical|masked|saturation|gamma|hue|sharp|lut|"
    r"defect|denoise|colortransformation|dynamicrange|adcbitdepth|chunk|"
    r"^sensor(width|height)|^(width|height)max$|^payloadsize$|"
    r"devicelinkcurrentthroughput|videomode|binning|decimation|temperature|"
    r"^(width|height|offsetx|offsety)$",
    re.IGNORECASE,
)
# Writable processing nodes the reset and coupling tests may change.
PROCESSING = re.compile(
    r"saturation|gamma|hue|sharp|lut|defect|denoise|colortransformation",
    re.IGNORECASE,
)
# Selector-driven tables, left alone apart from a few reads.
TABLES = ("LUTValue", "LUTIndex", "LUTSelector", "ColorTransformationValue")
FLOAT_TAGS = {"Float", "FloatReg", "Converter", "SwissKnife"}
INT_TAGS = {"Integer", "IntReg", "MaskedIntReg", "IntConverter", "IntSwissKnife"}
KIND_OF_TAG = {
    **dict.fromkeys(FLOAT_TAGS, "float"),
    **dict.fromkeys(INT_TAGS, "int"),
    "Enumeration": "enum",
    "Boolean": "bool",
    "StringReg": "string",
    "String": "string",
    "Command": "command",
}
# SFNC and FLIR names, for when the node map can't be listed.
FALLBACK_NODES = (
    "BlackLevel",
    "BlackLevelRaw",
    "BlackLevelAuto",
    "BlackLevelSelector",
    "BlackLevelEnabled",
    "BlackLevelClampingEnable",
    "Saturation",
    "SaturationEnabled",
    "SaturationAuto",
    "Gamma",
    "GammaEnabled",
    "Hue",
    "HueEnabled",
    "HueAuto",
    "Sharpness",
    "SharpnessEnabled",
    "SharpnessAuto",
    "LUTEnable",
    "LUTSelector",
    "LUTIndex",
    "LUTValue",
    "pgrDefectPixelCorrectionEnable",
    "ChunkModeActive",
    "ChunkSelector",
    "ChunkEnable",
    "ChunkExposureTime",
    "ChunkGain",
    "ChunkBlackLevel",
    "ChunkTimestamp",
    "ChunkFrameID",
    "PixelDynamicRangeMin",
    "PixelDynamicRangeMax",
    "SensorWidth",
    "SensorHeight",
    "WidthMax",
    "HeightMax",
    "PayloadSize",
    "DeviceLinkCurrentThroughput",
)
# Chunks the track wants (spec, Out of Scope), in ChunkSelector's names.
# Raw registers and internals behind the features. The checks never write
# these: a CM3 masks bits in them (it reports sharpening off in Bayer formats),
# and a defect-correction register written once changes the correction type.
RAW = re.compile(
    r"Reg$|_Int$|_int$|_Inq|_Bit$|_Ctrl|Control$|Converter$|Address$|_Imp$|_Convert"
)
# Nodes restore leaves alone: those, live readings, the stream lock, and chunk
# enables, which go back per selector entry.
UNRESTORED = re.compile(
    RAW.pattern + r"|Current|Temperature|PayloadSize|TLParamsLocked"
    r"|^Chunk(?!ModeActive$|Selector$)"
)
# The dark check: gains per format, long exposures, and the formats it runs in.
DARK_GAIN_STEPS = 7
LONG_EXPOSURES_S = (0.1, 0.5, 1.0, 1.5, 2.0, 3.0)
DARK_FORMATS = ("Mono8", "Mono10g40IDS", "Mono12p", "Mono16", "BayerRG16")
AUTO_FRAMES = 8
LINK_MB_S = 400  # what one USB 3 link carries cleanly (usb3-vision.md)
WANTED_CHUNKS = ("ExposureTime", "Gain", "BlackLevel", "Timestamp")

FRAMES = 4  # frames averaged per reading
SETTLE_FRAMES = 2  # frames thrown away after a write
EDGE = 4  # rows and columns at each edge, for masked pixels
BLACK_STEPS = 5  # BlackLevel values across its range, beside the opening one
DARK_EXPOSURES_S = (0.01, 0.1)  # beside the shortest
TRIALS = 12  # exposure writes in the chunk check (#56 misdated 5 of 12)
TRIAL_EXPOSURES_S = (0.2, 0.002)
FRAMES_AFTER_WRITE = 4
RATE_FRAMES = 30
COST_READS = 10


# --- Logging --------------------------------------------------------------------


class Log:
    """JSON lines for each check, and a printed summary."""

    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.check = "setup"
        self._file = None
        self.open("setup")

    def open(self, check: str) -> None:
        if self._file is not None:
            self._file.close()
        self.check = check
        self._file = (self.root / f"{check}.jsonl").open("a")

    def write(self, kind: str, **record) -> None:
        record = {"t": time.time(), "check": self.check, "kind": kind, **record}
        self._file.write(json.dumps(record, default=_jsonable) + "\n")
        self._file.flush()

    def say(self, text: str) -> None:
        print(text, flush=True)
        with (self.root / "summary.txt").open("a") as f:
            f.write(text + "\n")
        self.write("say", text=text)


def _jsonable(value):
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, bytes | bytearray | memoryview):
        return bytes(value).hex()
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def ask(args, text: str) -> None:
    if args.yes:
        print(f"(--yes) {text}", flush=True)
        return
    input(f"\n>>> {text} Press Enter when ready. ")


# --- Frames ------------------------------------------------------------------------


def planes(px: np.ndarray, color_filter: str | None) -> dict[str, np.ndarray]:
    """The image split by channel, or by mosaic site for Bayer frames."""
    if px.ndim == 3:
        return {f"c{i}": px[..., i] for i in range(px.shape[2])}
    if color_filter:
        # Sites by row and column: BayerRG's 00 is red, 11 blue.
        return {f"{r}{c}": px[r::2, c::2] for r in (0, 1) for c in (0, 1)}
    return {"all": px}


def luminance(px: np.ndarray) -> np.ndarray:
    return px.mean(axis=2) if px.ndim == 3 else px


def stats(frames) -> dict:
    """Levels of frames of one state: per plane of their average, with spread
    and percentiles from the first frame."""
    meta = frames[0].metadata
    fmt = frames[0].pixel_format
    avg = np.mean([f.pixels.astype(np.float64) for f in frames], axis=0)
    one = frames[0].pixels.astype(np.float64)
    split_avg = planes(avg, meta.get("color_filter"))
    split_one = planes(one, meta.get("color_filter"))
    out = {
        "format": fmt,
        "frames": len(frames),
        "shape": list(avg.shape),
        "full_scale": meta.get("full_scale"),
        "color_filter": meta.get("color_filter"),
        "exposure_meta": meta.get("exposure_time"),
        "gain_meta": meta.get("gain"),
        "frame_ids": [f.metadata.get("frame_id") for f in frames],
        "planes": {},
    }
    for name, p in split_avg.items():
        q = split_one[name]
        out["planes"][name] = {
            "mean": float(p.mean()),
            "median": float(np.median(q)),
            "std": float(q.std()),
            "p0.1": float(np.percentile(q, 0.1)),
            "p99.9": float(np.percentile(q, 99.9)),
            "min": float(q.min()),
            "max": float(q.max()),
        }
    if frames[0].pixels.dtype == np.uint16:
        # Which low bits are ever set: a left-aligned 12-bit format leaves 4 clear.
        out["low_bits"] = int(np.bitwise_or.reduce(frames[0].pixels.ravel() & 0xFF))
    lum = luminance(avg)
    interior = float(np.median(lum[EDGE:-EDGE, EDGE:-EDGE]))
    out["edges"] = {
        "interior_median": interior,
        "top": float(lum[:EDGE].mean()),
        "bottom": float(lum[-EDGE:].mean()),
        "left": float(lum[:, :EDGE].mean()),
        "right": float(lum[:, -EDGE:].mean()),
    }
    return out


def headline(s: dict) -> str:
    """One line for a stats record: the mean of each plane, and the median."""
    parts = [
        f"{n} {p['mean']:.1f}/{p['median']:.0f}±{p['std']:.1f}"
        for n, p in s["planes"].items()
    ]
    return " ".join(parts)


def sharpness_index(px: np.ndarray) -> float:
    """Mean |4-neighbour Laplacian| over the mean level: higher is sharper."""
    p = luminance(px.astype(np.float64))
    lap = 4 * p[1:-1, 1:-1] - p[:-2, 1:-1] - p[2:, 1:-1] - p[1:-1, :-2] - p[1:-1, 2:]
    level = p.mean()
    return float(np.abs(lap).mean() / level) if level > 0 else math.nan


# --- Chunks -----------------------------------------------------------------------


def parse_u3v_chunks(data: bytes) -> list[dict]:
    """Walk a U3V chunk payload from the end: each chunk's data is followed by
    its ID and length, little-endian. Stops at the first layout that doesn't fit."""
    found = []
    pos = len(data)
    while pos >= 8 and len(found) < 32:
        chunk_id, length = struct.unpack_from("<II", data, pos - 8)
        start = pos - 8 - length
        if length == 0 and chunk_id == 0:
            break
        if start < 0:
            found.append({"id": hex(chunk_id), "length": length, "error": "overruns"})
            break
        body = data[start : pos - 8]
        entry = {"id": hex(chunk_id), "length": length}
        if length == 8:
            entry["f64"] = struct.unpack("<d", body)[0]
            entry["i64"] = struct.unpack("<q", body)[0]
        elif length == 4:
            entry["f32"] = struct.unpack("<f", body)[0]
            entry["i32"] = struct.unpack("<i", body)[0]
        elif length <= 64:
            entry["hex"] = body.hex()
        found.append(entry)
        pos = start
    return found


class ChunkReader:
    """Reads a frame's chunks through one backend's own API, and by walking the
    raw payload where the backend gives it."""

    def __init__(self, cam: "Cam") -> None:
        self.cam = cam
        self.backend = cam.backend
        self.names: list[str] = []  # ChunkSelector entries to read
        self._parser = None
        self._adapter = None
        self._adapter_failed: str | None = None

    def read(self, buffer) -> dict:
        try:
            return getattr(self, f"_read_{self.backend}")(buffer)
        except Exception as exc:  # noqa: BLE001 - a probe records what fails
            return {"error": f"{type(exc).__name__}: {exc}"}

    def _node_values(self) -> dict:
        found = {}
        for name in self.names:
            node = f"Chunk{name}"
            found[node] = self.cam.read(node)
        return found

    def _read_spinnaker(self, buffer) -> dict:
        image = buffer._image
        out = {
            "has_chunk_data": bool(image.HasChunkData()),
            "payload_type": str(image.GetPayloadType()),
            "valid_payload": int(image.GetValidPayloadSize()),
        }
        if out["has_chunk_data"]:
            data = image.GetChunkData()
            api = {}
            for name in self.names:
                getter = getattr(data, f"Get{name}", None)
                if getter is None:
                    continue
                try:
                    api[name] = getter()
                except Exception as exc:  # noqa: BLE001
                    api[name] = f"error: {exc}"
            out["api"] = api
        out["nodes"] = self._node_values()
        return out

    def _read_aravis(self, buffer) -> dict:
        buf = buffer._buffer
        conn = self.cam.conn
        out = {
            "has_chunks": bool(buf.has_chunks()),
            "payload_type": str(buf.get_payload_type()),
        }
        data = bytes(buf.get_data())
        out["data_bytes"] = len(data)
        if out["has_chunks"]:
            if self._parser is None:
                self._parser = conn._camera.create_chunk_parser()
            api = {}
            for name in self.names:
                node = f"Chunk{name}"
                kind = self.cam.kinds.get(node, "float")
                try:
                    if kind == "int":
                        api[name] = self._parser.get_integer_value(buf, node)
                    else:
                        api[name] = self._parser.get_float_value(buf, node)
                except Exception as exc:  # noqa: BLE001
                    api[name] = f"error: {exc}"
            out["api"] = api
            out["raw"] = parse_u3v_chunks(data)
        return out

    def _read_gentl(self, buffer) -> dict:
        buf = buffer._buffer
        out = {}
        for attr in (
            "payload_type",
            "is_containing_chunk_data",
            "num_chunks",
            "delivered_chunk_payload_size",
            "chunk_layout_id",
            "size_filled",
        ):
            try:
                value = getattr(buf, attr)
                out[attr] = value() if callable(value) else value
            except Exception as exc:  # noqa: BLE001
                out[attr] = f"error: {exc}"
        raw = bytes(buf.raw_buffer)
        filled = out.get("size_filled")
        size = out.get("delivered_chunk_payload_size")
        used = next(
            (n for n in (size, filled) if isinstance(n, int) and n > 0), len(raw)
        )
        out["raw"] = parse_u3v_chunks(raw[:used])
        if self._adapter is None and self._adapter_failed is None:
            try:
                from genicam.genapi import ChunkAdapterU3V

                self._adapter = ChunkAdapterU3V(self.cam.conn._nodes)
            except Exception as exc:  # noqa: BLE001
                self._adapter_failed = f"{type(exc).__name__}: {exc}"
        if self._adapter is not None:
            try:
                self._adapter.attach_buffer(raw, used)
                out["nodes"] = self._node_values()
            except Exception as exc:  # noqa: BLE001
                out["adapter"] = f"error: {exc}"
            finally:
                try:
                    self._adapter.detach_buffer()
                except Exception:  # noqa: BLE001, S110
                    pass
        else:
            out["adapter"] = self._adapter_failed
        return out


# --- One camera ----------------------------------------------------------------------


@dataclass(eq=False)
class Cam:
    camera: object
    name: str
    log: Log
    backend: str
    kinds: dict[str, str] = field(default_factory=dict)
    refs: dict[str, list[str]] = field(default_factory=dict)
    # Every node the probe reads, in every format, before it writes any: what
    # restore() puts back, since some nodes exist only in some formats.
    baseline: dict[tuple[str, str], object] = field(default_factory=dict)
    touched: list[str] = field(default_factory=list)  # nodes written
    opened: dict = field(default_factory=dict)  # library settings at open
    chunk_enables: dict[str, bool] | None = None  # ChunkEnable per entry at open
    chunks: dict[int, dict] = field(default_factory=dict)  # by frame ID
    reader: ChunkReader | None = None
    share: float | None = None  # MB/s of a shared USB link, when several are open

    @property
    def conn(self):
        return self.camera._connection

    @property
    def model(self) -> str:
        return self.camera.info.model

    def __repr__(self) -> str:
        return self.name

    # Nodes

    def kind(self, name: str) -> str | None:
        if name in self.kinds:
            return self.kinds[name]
        conn = self.conn
        if not conn.has(name):
            return None
        found = None
        try:
            if conn.enum_entries(name):
                found = "enum"
        except (DeviceError, TypeError, ValueError, AttributeError):
            pass
        for kind, probe in (("float", conn.float_range), ("int", conn.int_range)):
            if found:
                break
            try:
                probe(name)
                found = kind
            except (DeviceError, TypeError, ValueError):
                continue
        self.kinds[name] = found or "bool"
        return self.kinds[name]

    def access(self, name: str) -> str:
        conn = self.conn
        if not conn.has(name):
            return "absent"
        r, w = conn.is_readable(name), conn.is_writable(name)
        return {(True, True): "RW", (True, False): "RO", (False, True): "WO"}.get(
            (r, w), "NA"
        )

    def read(self, name: str):
        conn = self.conn
        kind = self.kind(name)
        if kind in (None, "command") or not conn.is_readable(name):
            return None
        getter = {
            "enum": conn.get_enum,
            "float": conn.get_float,
            "int": conn.get_int,
            "bool": conn.get_bool,
            "string": conn.get_string,
        }[kind]
        try:
            return getter(name)
        except DeviceError as exc:
            return f"error: {exc}"

    def range(self, name: str):
        conn = self.conn
        if not conn.is_readable(name):
            return None
        try:
            kind = self.kind(name)
            if kind == "float":
                return list(conn.float_range(name))
            if kind == "int":
                return list(conn.int_range(name))
            if kind == "enum":
                return list(conn.enum_entries(name))
        except DeviceError as exc:
            return f"error: {exc}"
        return None

    def describe(self, name: str) -> dict:
        return {
            "access": self.access(name),
            "value": self.read(name),
            "range": self.range(name),
        }

    def write(self, name: str, value) -> str:
        """Write a node live, or with acquisition paused if it isn't writable
        while acquiring. Returns how, or why not."""
        if name not in self.touched:
            self.touched.append(name)
        setter = {
            "enum": self.conn.set_enum,
            "float": self.conn.set_float,
            "int": self.conn.set_int,
            "bool": self.conn.set_bool,
        }.get(self.kind(name))
        if setter is None:
            return f"can't write a {self.kind(name)} node"
        try:
            if self.conn.is_writable(name):
                setter(name, value)
                return "live"
            with self.paused():
                if not self.conn.is_writable(name):
                    return "not writable, even stopped"
                setter(name, value)
            return "paused"
        except DeviceError as exc:
            return f"refused: {exc}"

    @contextmanager
    def paused(self):
        with self.camera._lock, self.camera._acquisition_paused():
            yield

    # Settings, through the library

    def setting(self, name: str):
        try:
            return self.camera.setting(name)
        except KeyError:
            return None

    def set(self, name: str, value) -> None:
        self.camera.set_setting(name, value)

    def formats(self) -> list[str]:
        found = self.setting("pixel_format")
        return list(found.choices or ()) if found else []

    def set_format(self, fmt: str) -> None:
        if self.setting("pixel_format").value != fmt:
            self.set("pixel_format", fmt)
            self.cap()

    def cap(self) -> None:
        """Hold the throughput limit to this camera's share of the link. A
        CM3's format change puts its limit back to the format's maximum."""
        limit = self.setting("throughput_limit")
        if self.share is None or limit is None:
            return
        self.set("throughput_limit", min(max(self.share, limit.minimum), limit.maximum))

    def shortest_exposure(self) -> float:
        return self.setting("exposure_time").minimum

    def lowest_gain(self) -> float:
        gain = self.setting("gain")
        return min(gain.choices) if gain.choices else gain.minimum

    def highest_gain(self) -> float:
        gain = self.setting("gain")
        return max(gain.choices) if gain.choices else gain.maximum

    def manual(self) -> None:
        """Auto exposure and gain off, so readings hold still."""
        for auto in ("ExposureAuto", "GainAuto"):
            found = self.setting(auto)
            if found is not None and found.value not in (None, "Off"):
                self.set(auto, "Off")

    # Frames

    def frames(self, n: int = FRAMES) -> list:
        """Frames that began after now, the first few thrown away, since the
        frame after a write can still have the old settings."""
        for _ in range(SETTLE_FRAMES):
            self.camera.capture_frame(not_before=datetime.now(UTC))
        return [
            self.camera.capture_frame(not_before=datetime.now(UTC)) for _ in range(n)
        ]

    def chunk_of(self, frame) -> dict | None:
        return self.chunks.get(frame.metadata.get("frame_id"))

    def watch_chunks(self, names: list[str]) -> None:
        """Read the chunks of every buffer the core grabs, before it releases it."""
        if self.reader is None:
            self.reader = ChunkReader(self)
            conn = self.conn
            grab = conn.grab

            def grab_and_read(timeout):
                buffer = grab(timeout)
                try:
                    frame_id = buffer.frame_id()
                except DeviceError:
                    frame_id = None
                if self.reader.names:
                    self.chunks[frame_id] = self.reader.read(buffer)
                    if len(self.chunks) > 256:
                        self.chunks.pop(next(iter(self.chunks)))
                return buffer

            conn.grab = grab_and_read
        self.reader.names = list(names)

    def take_baseline(self) -> None:
        """Read every node the probe might write, in every format."""
        self.baseline = self.walk()

    def walk(self) -> dict:
        """Every family node in every format, from the opening format and in
        the same order each time: a format change moves some values."""
        found = {}
        names = family(self)
        for fmt in self.formats():
            self.set_format(fmt)
            for name in names:
                value = self.read(name)
                if value is not None and not str(value).startswith("error"):
                    found[(fmt, name)] = value
        self.set_format(self.opened["pixel_format"])
        return found

    def opening_value(self, name: str):
        """A node's value as found, in the format the camera opened in."""
        return self.baseline.get((self.opened["pixel_format"], name))

    def restore(self) -> list[str]:
        """Write back every feature that differs from its baseline, in each
        format and twice over, since a value can depend on a switch put back
        after it; the opening format last. Returns what still differs there."""
        if self.chunk_enables:
            for entry, enabled in self.chunk_enables.items():
                if self.write("ChunkSelector", entry) in ("live", "paused"):
                    self.write("ChunkEnable", enabled)
        opening = self.opened["pixel_format"]
        formats = [f for f in self.formats() if f != opening] + [opening]
        for fmt in formats:
            self.set_format(fmt)
            for _ in range(2):
                for name, value in self.stale(fmt):
                    self.put_back(name, value)
        return self.residue()

    def residue(self) -> list[str]:
        """Walk the formats again and list every feature, in any format, that
        differs from the baseline. Raw differences go to the log only."""
        found = self.walk()
        moved = {
            f"{f} {n}": (found.get((f, n)), v)
            for (f, n), v in self.baseline.items()
            if found.get((f, n)) != v
        }
        self.log.write("residue", camera=self.name, moved=moved)
        auto = {
            n[: -len("Auto")]
            for (_, n), v in self.baseline.items()
            if n.endswith("Auto") and v != "Off"
        }
        return [
            f"{f} {n}: {found.get((f, n))!r}, was {v!r}"
            for (f, n), v in self.baseline.items()
            if not UNRESTORED.search(n) and n not in auto and found.get((f, n)) != v
        ]

    def stale(self, fmt: str) -> list[tuple[str, object]]:
        """Features in the current format that differ from their baseline in
        fmt. Leaves out raw registers, which the firmware masks (a CM3 reports
        sharpening off in Bayer formats, and writing that back turns it off),
        values an auto mode was choosing, and nodes that move by themselves."""
        base = {n: v for (f, n), v in self.baseline.items() if f == fmt}
        return [
            (name, value)
            for name, value in base.items()
            if not UNRESTORED.search(name)
            # The IDS's BlackLevelAuto reads ContinuousWithOffset, read-only,
            # while BlackLevel stays writable: only a locked value is the auto's.
            and (base.get(f"{name}Auto") in (None, "Off") or self.access(name) == "RW")
            and self.read(name) != value
        ]

    def put_back(self, name: str, value) -> None:
        """Write a node, turning on its switch for the write if it's off."""
        if self.write(name, value) in ("live", "paused"):
            return
        for switch, on in ((f"{name}Enabled", True), (f"{name}Auto", "Off")):
            found = self.read(switch)
            if found is None or found == on or str(found).startswith("error"):
                continue
            if self.write(switch, on) in ("live", "paused"):
                self.write(name, value)
                self.write(switch, found)
                return


# --- Node maps ------------------------------------------------------------------


def camera_xml(cam: Cam) -> str | None:
    """The camera's GenICam XML, where the backend can fetch it."""
    conn = cam.conn
    if cam.backend == "aravis":
        xml = conn._device.get_genicam_xml()
        xml = xml[0] if isinstance(xml, tuple) else xml
        if isinstance(xml, bytes):
            # Aravis sometimes hands back bytes past the end of the document.
            end = xml.rfind(b"</RegisterDescription>")
            xml = xml[: end + len(b"</RegisterDescription>")] if end >= 0 else xml
            return xml.decode("utf-8", errors="replace")
        return str(xml)
    if cam.backend == "gentl":
        return gentl_xml(conn)
    return None


def gentl_xml(conn) -> str | None:
    """As gentl._node_map fetches it, without connecting a node map."""
    import io
    import zipfile

    port = conn._device.remote_port
    urls = port.url_info_list
    if not urls:
        return None
    url = str(urls[0].url)
    scheme, rest = url.split(":", 1)
    if scheme.lower() != "local":
        return None
    file_name, address, size = rest.split(";")
    data = bytes(port.read(int(address, 16), int(size.split("?")[0], 16))[1])
    if file_name.lower().endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            member = next(n for n in archive.namelist() if n.lower().endswith(".xml"))
            data = archive.read(member)
    else:
        data = data.split(b"\0", 1)[0]
    return data.decode("utf-8")


def xml_nodes(xml: str) -> tuple[dict[str, str], dict[str, list[str]]]:
    """Every named node's kind, and the nodes each refers to (pValue, pMin...)."""
    kinds: dict[str, str] = {}
    refs: dict[str, list[str]] = {}
    for elem in ET.fromstring(xml).iter():
        name = elem.get("Name")
        tag = elem.tag.rsplit("}", 1)[-1]
        if not name or tag not in KIND_OF_TAG or name in kinds:
            continue
        kinds[name] = KIND_OF_TAG[tag]
        refs[name] = [
            child.text.strip()
            for child in elem.iter()
            if child is not elem
            and child.tag.rsplit("}", 1)[-1].startswith("p")
            and child.text
            and child.text.strip()
        ]
    return kinds, refs


def spinnaker_nodes(cam: Cam) -> dict[str, str]:
    pyspin = cam.conn._pyspin
    kinds = {
        pyspin.intfIFloat: "float",
        pyspin.intfIInteger: "int",
        pyspin.intfIEnumeration: "enum",
        pyspin.intfIBoolean: "bool",
        pyspin.intfIString: "string",
        pyspin.intfICommand: "command",
    }
    found = {}
    for node in cam.conn._cam.GetNodeMap().GetNodes():
        kind = kinds.get(node.GetPrincipalInterfaceType())
        if kind:
            found[node.GetName()] = kind
    return found


def load_nodes(cam: Cam, log: Log, save: bool) -> None:
    """Fill cam.kinds and cam.refs from the node map, saving the XML if asked."""
    xml = None
    # Aravis's fetch sometimes decodes junk past the document; it varies by try.
    for _ in range(3):
        try:
            xml = camera_xml(cam)
            break
        except Exception as exc:  # noqa: BLE001
            log.write("note", camera=cam.name, text=f"no XML: {exc}")
    if xml:
        if save:
            (log.root / f"{cam.name}.xml").write_text(xml)
        cam.kinds, cam.refs = xml_nodes(xml)
        return
    if cam.backend == "spinnaker":
        try:
            cam.kinds = spinnaker_nodes(cam)
            return
        except Exception as exc:  # noqa: BLE001
            log.write("note", camera=cam.name, text=f"no node list: {exc}")
    for name in FALLBACK_NODES:
        cam.kind(name)


def family(cam: Cam) -> list[str]:
    """The nodes the probe reads, with what they refer to, present ones only."""
    names = [n for n in cam.kinds if FAMILIES.search(n)]
    for name in list(names):
        names += [r for r in cam.refs.get(name, ()) if r in cam.kinds]
    present = [n for n in dict.fromkeys(names) if cam.conn.has(n)]
    return [n for n in present if cam.kinds.get(n) != "command"]


def black_nodes(cam: Cam) -> list[str]:
    names = [n for n in family(cam) if re.search("black", n, re.IGNORECASE)]
    return [n for n in names if not n.startswith("Chunk")]


def processing_nodes(cam: Cam) -> list[str]:
    return [
        n
        for n in family(cam)
        if PROCESSING.search(n) and not n.startswith("Chunk") and n not in TABLES
    ]


# --- The rig ---------------------------------------------------------------------------


def open_class(args):
    if args.backend == "spinnaker":
        from educelab.devices.cameras.spinnaker import SpinnakerCamera as cls

        return cls, {}
    if args.backend == "gentl":
        from educelab.devices.cameras.gentl import GenTLCamera as cls

        return cls, ({"producer": args.producer} if args.producer else {})
    from educelab.devices.cameras.aravis import AravisCamera as cls

    return cls, {}


def recorded_baseline(root: Path, name: str) -> dict:
    """The baseline an earlier run recorded for a camera."""
    for line in (root / "setup.jsonl").read_text().splitlines():
        record = json.loads(line)
        if record.get("kind") == "baseline" and record.get("camera") == name:
            return {tuple(key): value for key, value in record["baseline"]}
    raise SystemExit(f"no baseline for {name} in {root}")


class Rig:
    def __init__(self, args, log: Log) -> None:
        self.args = args
        self.log = log
        cls, kwargs = open_class(args)
        serials = args.serial or [i.serial_number for i in cls.discover(**kwargs)]
        if not serials:
            raise SystemExit("no cameras found")
        self.cams: list[Cam] = []
        for serial in serials:
            camera = cls(serial, **kwargs)
            camera.open()
            cam = Cam(camera, serial, log, args.backend)
            self.cams.append(cam)
            load_nodes(cam, log, save=args.save_xml)
            for name in (
                "pixel_format",
                "ExposureAuto",
                "GainAuto",
                "exposure_time",
                "gain",
                "throughput_limit",
            ):
                found = cam.setting(name)
                cam.opened[name] = None if found is None else found.value
            cam.take_baseline()
            if args.baseline:
                cam.baseline = recorded_baseline(args.baseline, cam.name)
            log.write("baseline", camera=cam.name, baseline=list(cam.baseline.items()))
            info = camera.info
            log.write("opened", camera=cam.name, info=str(info), kinds=len(cam.kinds))
            log.say(
                f"{cam}: {info.model}, firmware {camera._firmware}, "
                f"{args.backend}, {len(cam.kinds)} nodes, formats "
                f"{', '.join(cam.formats())}"
            )
        self.share_link()

    def formats(self, cam: Cam) -> list[str]:
        have = cam.formats()
        return (
            [f for f in self.args.formats if f in have] if self.args.formats else have
        )

    def share_link(self) -> None:
        """Several cameras streaming on one USB link overrun it uncapped (the
        IDS then gets only size-mismatch frames), so split about 400 MB/s."""
        if len(self.cams) < 2:
            return
        for cam in self.cams:
            cam.share = LINK_MB_S / len(self.cams)
            cam.cap()
            limit = cam.setting("throughput_limit")
            self.log.say(f"{cam}: throughput limit {limit and limit.value} MB/s")

    def close(self) -> None:
        for cam in self.cams:
            try:
                if cam.reader is not None:
                    cam.reader.names = []
                opened = cam.opened
                left = cam.restore()
                for auto, value in (
                    ("ExposureAuto", "exposure_time"),
                    ("GainAuto", "gain"),
                ):
                    if opened[auto] not in (None, "Off"):
                        cam.set(auto, opened[auto])
                    elif opened[value] is not None:
                        cam.set(value, opened[value])
                # Format changes reset a CM3's limit to the format's maximum,
                # which can sit below the value found at open.
                limit, now = (
                    opened.get("throughput_limit"),
                    cam.setting("throughput_limit"),
                )
                if limit is not None and now is not None:
                    cam.set("throughput_limit", min(limit, now.maximum))
                for line in dict.fromkeys(left):
                    self.log.say(f"{cam}: not restored: {line}")
            except Exception as exc:  # noqa: BLE001 - put back what we can
                self.log.say(f"{cam}: not fully restored: {exc}")
            try:
                cam.camera.close()
            except DeviceError as exc:
                self.log.say(f"{cam}: close failed: {exc}")


# --- Checks ---------------------------------------------------------------------------


def check_nodes(rig: Rig) -> None:
    """Every node in the probe's families, in each pixel format."""
    for cam in rig.cams:
        names = family(cam)
        rig.log.write(
            "family",
            camera=cam.name,
            names=names,
            refs={n: cam.refs.get(n) for n in names},
        )
        rig.log.say(f"{cam}: {len(names)} nodes: {', '.join(names)}")
        for fmt in rig.formats(cam):
            cam.set_format(fmt)
            found = {n: cam.describe(n) for n in names}
            found.update(selected_reads(cam))
            rig.log.write("nodes", camera=cam.name, format=fmt, nodes=found)
            shown = {
                n: f"{d['access']} {d['value']!r}"
                for n, d in found.items()
                if isinstance(d, dict) and d.get("access") not in ("absent", "NA")
            }
            rig.log.say(
                f"{cam} {fmt}: " + "; ".join(f"{n} {v}" for n, v in shown.items())
            )


def selected_reads(cam: Cam) -> dict:
    """Values behind selectors: BlackLevel under each BlackLevelSelector entry,
    ChunkEnable under each ChunkSelector entry, and a few LUT entries."""
    out: dict = {}
    for selector, value_nodes in (
        ("BlackLevelSelector", [n for n in black_nodes(cam) if "Selector" not in n]),
        ("ChunkSelector", ["ChunkEnable"]),
        ("LUTSelector", ["LUTEnable"]),
    ):
        if cam.access(selector) != "RW":
            continue
        entries = cam.range(selector) or []
        if not isinstance(entries, list):
            continue
        before = cam.read(selector)
        for entry in entries:
            if cam.write(selector, entry) not in ("live", "paused"):
                continue
            for node in value_nodes:
                if cam.conn.has(node):
                    out[f"{node}[{selector}={entry}]"] = cam.describe(node)
            if selector == "LUTSelector" and cam.access("LUTIndex") == "RW":
                low, high, _ = cam.range("LUTIndex")
                for index in sorted({low, (low + high) // 2, high}):
                    cam.write("LUTIndex", index)
                    out[f"LUTValue[{entry},{index}]"] = cam.read("LUTValue")
        cam.write(selector, before)
    return out


def black_levels(cam: Cam) -> list:
    """The BlackLevel values to sweep: the opening one, and steps across its range."""
    opening = cam.opening_value("BlackLevel")
    found = cam.range("BlackLevel")
    if cam.access("BlackLevel") != "RW" or not isinstance(found, list):
        return [None]
    steps = np.linspace(found[0], found[1], BLACK_STEPS).tolist()
    if cam.kind("BlackLevel") == "int":
        return sorted({round(v) for v in [*steps, opening]})
    return sorted({round(v, 4) for v in [*steps, opening]})


def black_reading(cam: Cam, rig: Rig, **state) -> dict:
    frames = cam.frames()
    s = stats(frames)
    s["nodes"] = {n: cam.read(n) for n in black_nodes(cam)}
    chunk = cam.chunk_of(frames[-1])
    if chunk is not None:
        s["chunk"] = chunk
    s.update(state)
    rig.log.write("reading", camera=cam.name, **s)
    return s


def chunk_black(s: dict):
    chunk = s.get("chunk") or {}
    for key in ("api", "nodes"):
        found = (chunk.get(key) or {}).get(
            "BlackLevel", (chunk.get(key) or {}).get("ChunkBlackLevel")
        )
        if found is not None:
            return found
    return None


def check_black(rig: Rig) -> None:
    """(a) Dark frames at several BlackLevel values in each format, beside every
    source the camera might give; then shortest exposure under room light."""
    ask(rig.args, "Put the cap on every camera (dark frames).")
    room: list[tuple[Cam, str]] = []
    for cam in rig.cams:
        each_camera(rig, cam, "dark frames", lambda c=cam: dark_frames(c, rig, room))
    ask(rig.args, "Take the caps off (room light, as pgs-scan measured it).")
    for cam, fmt in room:
        each_camera(
            rig, cam, f"{fmt} room light", lambda c=cam, f=fmt: room_light(c, rig, f)
        )


def each_camera(rig: Rig, cam: Cam, what: str, run) -> None:
    """Run one camera's part of a check, going on to the next if it fails."""
    try:
        run()
    except Exception as exc:  # noqa: BLE001 - the other cameras still run
        rig.log.say(f"{cam} {what} failed: {type(exc).__name__}: {exc}")
        rig.log.write("error", camera=cam.name, traceback=traceback.format_exc())


def dark_frames(cam: Cam, rig: Rig, room: list[tuple[Cam, str]]) -> None:
    cam.manual()
    if cam.access("ChunkSelector") == "RW":
        entries = cam.range("ChunkSelector") or []
        if "BlackLevel" in entries and enable_chunks(cam, rig, ["BlackLevel"]):
            cam.watch_chunks(["BlackLevel"])
    gain = cam.lowest_gain()
    sweep = black_levels(cam) if cam.conn.has("BlackLevel") else [None]
    opening = cam.opening_value("BlackLevel")
    rig.log.say(f"{cam}: BlackLevel sweep {sweep}, opening {opening}")
    for fmt in rig.formats(cam):
        cam.set_format(fmt)
        shortest = cam.shortest_exposure()  # it differs by format
        cam.set("gain", gain)
        cam.set("exposure_time", shortest)
        for level in sweep:
            how = None if level is None else cam.write("BlackLevel", level)
            s = black_reading(cam, rig, black_level_set=level, write=how)
            rig.log.say(
                f"{cam} {fmt} BlackLevel {level} ({how}): {headline(s)}; "
                f"nodes {s['nodes']}; chunk {chunk_black(s)}"
            )
        if opening is not None and sweep != [None]:
            cam.write("BlackLevel", opening)
        gains = sorted({gain, cam.highest_gain()})
        for exposure in (shortest, *DARK_EXPOSURES_S):
            for g in gains:
                cam.set("exposure_time", exposure)
                cam.set("gain", g)
                s = black_reading(cam, rig, exposure_set=exposure, gain_set=g)
                rig.log.say(
                    f"{cam} {fmt} opening, {exposure * 1e3:g} ms, gain {g:g}: "
                    f"{headline(s)}"
                )
        cam.set("gain", gain)
        room.append((cam, fmt))


def room_light(cam: Cam, rig: Rig, fmt: str) -> None:
    cam.set_format(fmt)
    cam.set("exposure_time", cam.shortest_exposure())
    s = black_reading(cam, rig, room_light=True)
    rig.log.say(f"{cam} {fmt} room light, shortest exposure: {headline(s)}")
    rig.log.say(f"    edges {s['edges']}")


def check_processing(rig: Rig) -> None:
    """(b) The processing nodes: per format, across format changes, coupled to
    their switches, the SaturationEnabled drift, and Mono8 sharpening."""
    for cam in rig.cams:
        cam.manual()
        names = processing_nodes(cam)
        formats = rig.formats(cam)
        rig.log.say(f"{cam}: processing nodes {names}")
        if not names:
            continue
        per_format = {}
        for fmt in formats:
            cam.set_format(fmt)
            per_format[fmt] = {n: cam.describe(n) for n in names}
            rig.log.write("format", camera=cam.name, format=fmt, nodes=per_format[fmt])
        resets(cam, rig, names, formats)
        couplings(cam, rig, names, formats)
        saturation_drift(cam, rig)
        mono8_sharpening(cam, rig)
        read_cost(cam, rig, names, formats)


def changed_value(cam: Cam, name: str):
    """A value other than the current one, inside the node's range."""
    kind, value, found = cam.kind(name), cam.read(name), cam.range(name)
    if kind == "bool" and isinstance(value, bool):
        return not value
    if kind == "enum" and isinstance(found, list):
        return next((e for e in found if e != value), None)
    if kind in ("float", "int") and isinstance(found, list):
        if not isinstance(value, int | float):
            return None
        low, high = found[0], found[1]
        share = 0.3 if value > (low + high) / 2 else 0.7
        target = low + share * (high - low)
        if kind == "int":
            inc = found[2] if len(found) > 2 else 1
            return int(low + round((target - low) / inc) * inc)
        return target
    return None


def resets(cam: Cam, rig: Rig, names: list[str], formats: list[str]) -> None:
    """Whether a pixel_format change puts processing nodes back: change every
    writable one in a processed format, go through each other format, return."""
    home = next((f for f in ("RGB8", "Mono16", "Mono8") if f in formats), formats[0])
    cam.set_format(home)
    # Switches first, so their values become writable.
    ordered = sorted(names, key=lambda n: not n.endswith(("Enabled", "Enable", "Auto")))
    written = {}
    for name in ordered:
        # A node a switch has just exposed has no baseline to go back to.
        if (home, name) not in cam.baseline or RAW.search(name):
            continue
        if cam.access(name) != "RW":
            continue
        if name.endswith("Auto"):
            target = (
                "Off" if "Off" in (cam.range(name) or []) else changed_value(cam, name)
            )
        elif name.endswith(("Enabled", "Enable")):
            target = True
        else:
            target = changed_value(cam, name)
        if target is None:
            continue
        how = cam.write(name, target)
        written[name] = {"target": target, "how": how, "read": cam.read(name)}
    rig.log.write("written", camera=cam.name, format=home, written=written)
    before = {n: cam.read(n) for n in names}
    for fmt in formats:
        if fmt == home:
            continue
        cam.set_format(fmt)
        there = {n: cam.describe(n) for n in names}
        cam.set_format(home)
        back = {n: cam.read(n) for n in names}
        moved = {n: (before[n], back[n]) for n in names if before[n] != back[n]}
        rig.log.write(
            "reset", camera=cam.name, home=home, via=fmt, there=there, moved=moved
        )
        rig.log.say(f"{cam} {home} -> {fmt} -> {home}: moved {moved or 'nothing'}")
        before = back


def couplings(cam: Cam, rig: Rig, names: list[str], formats: list[str]) -> None:
    """For each switch (…Enabled, …Enable, …Auto), the access of the nodes it
    governs with it on and off."""
    for fmt in formats:
        cam.set_format(fmt)
        switches = [
            n
            for n in names
            if n.endswith(("Enabled", "Enable", "Auto")) and cam.access(n) == "RW"
        ]
        for switch in switches:
            stem = re.sub(r"(Enabled|Enable|Auto)$", "", switch)
            governed = [n for n in names if n != switch and n.startswith(stem)]
            if not governed:
                continue
            if cam.kind(switch) == "bool":
                states = [True, False]
            else:
                states = [e for e in cam.range(switch) or [] if e != "Once"]
            before = cam.read(switch)
            if before is None or isinstance(before, str) and before.startswith("error"):
                continue
            found = {}
            for state in states:
                how = cam.write(switch, state)
                found[str(state)] = {
                    "how": how,
                    **{n: f"{cam.access(n)} {cam.read(n)!r}" for n in governed},
                }
            cam.write(switch, before)
            rig.log.write(
                "coupling", camera=cam.name, format=fmt, switch=switch, found=found
            )
            rig.log.say(f"{cam} {fmt} {switch}: {found}")


def saturation_drift(cam: Cam, rig: Rig) -> None:
    """#42: SaturationEnabled off and on left Saturation at 85.94 (raw 880 of
    1024), which SharpnessAuto had also chosen. Toggle it, beside Sharpness."""
    if "RGB8" in cam.formats():
        cam.set_format("RGB8")
    if cam.access("SaturationEnabled") != "RW":
        return
    raw = [r for r in cam.refs.get("Saturation", []) if r in cam.kinds]
    watched = ["Saturation", *raw, "Sharpness", "SharpnessAuto", "SharpnessEnabled"]

    def snap() -> dict:
        return {n: cam.read(n) for n in watched if cam.conn.has(n)}

    cam.write("SaturationEnabled", True)
    cam.write("Saturation", 100.0)
    for sharpness in (None, 512, 2048):
        if sharpness is not None:
            if cam.access("SharpnessAuto") == "RW":
                cam.write("SharpnessAuto", "Off")
            if cam.access("SharpnessEnabled") == "RW":
                cam.write("SharpnessEnabled", True)
            cam.write("Sharpness", sharpness)
        cam.write("Saturation", 100.0)
        steps = [("start", snap())]
        for i in range(3):
            cam.write("SaturationEnabled", False)
            steps.append((f"off {i}", snap()))
            cam.write("SaturationEnabled", True)
            steps.append((f"on {i}", snap()))
        cam.frames(1)
        steps.append(("after frames", snap()))
        rig.log.write("drift", camera=cam.name, sharpness=sharpness, steps=steps)
        rig.log.say(
            f"{cam} SaturationEnabled toggles, Sharpness {sharpness or 'as found'}: "
            + "; ".join(f"{label} {s.get('Saturation')}" for label, s in steps)
        )


def averaged(cam: Cam, n: int = 8) -> np.ndarray:
    return np.mean([f.pixels.astype(np.float64) for f in cam.frames(n)], axis=0)


def mono8_sharpening(cam: Cam, rig: Rig) -> None:
    """Whether Mono8 is sharpened: compare it with Mono16 taken with sharpening
    on and off, shifted down to 8 bits."""
    formats = cam.formats()
    if not {"Mono8", "Mono16"} <= set(formats):
        return
    cam.set_format("Mono16")
    if cam.access("SharpnessEnabled") != "RW":
        rig.log.say(f"{cam}: SharpnessEnabled not writable in Mono16; skipped")
        return
    found = {}
    for on in (True, False):
        cam.write("SharpnessEnabled", on)
        found[f"Mono16 sharpening {'on' if on else 'off'}"] = averaged(cam) / 256
    cam.set_format("Mono8")
    found["Mono8"] = averaged(cam)
    mono8 = found["Mono8"]
    result = {
        name: {
            "sharpness_index": sharpness_index(px),
            "mean_abs_diff_from_mono8": float(np.abs(px - mono8).mean()),
        }
        for name, px in found.items()
    }
    rig.log.write("mono8", camera=cam.name, result=result)
    for name, r in result.items():
        rig.log.say(
            f"{cam} {name}: sharpness index {r['sharpness_index']:.4f}, "
            f"|diff| from Mono8 {r['mean_abs_diff_from_mono8']:.2f}"
        )


def read_cost(cam: Cam, rig: Rig, names: list[str], formats: list[str]) -> None:
    """Seconds to read every readable processing node once, per format."""
    for fmt in formats:
        cam.set_format(fmt)
        readable = [n for n in names if cam.conn.is_readable(n)]
        started = time.perf_counter()
        for _ in range(COST_READS):
            for n in readable:
                cam.read(n)
        each = (time.perf_counter() - started) / COST_READS
        rig.log.write("cost", camera=cam.name, format=fmt, nodes=readable, seconds=each)
        rig.log.say(
            f"{cam} {fmt}: reading {len(readable)} nodes takes {each * 1e3:.1f} ms"
        )


def enable_chunks(cam: Cam, rig: Rig, names: list[str]) -> bool:
    """Chunk mode on, with exactly these chunks enabled where the camera lets
    them be turned off. Returns whether chunk mode is on."""
    if not cam.conn.has("ChunkModeActive"):
        return False
    entries = cam.range("ChunkSelector") or []
    if cam.chunk_enables is None:
        cam.chunk_enables = {}
        for entry in entries:
            cam.write("ChunkSelector", entry)
            found = cam.read("ChunkEnable")
            if isinstance(found, bool):
                cam.chunk_enables[entry] = found
    # Stopped, since chunks change the payload the stream's buffers are sized to.
    with cam.paused():
        how = cam.write("ChunkModeActive", True)
        for entry in entries:
            cam.write("ChunkSelector", entry)
            if cam.access("ChunkEnable") == "RW":
                cam.write("ChunkEnable", entry in names)
    rig.log.write("chunk mode", camera=cam.name, how=how, names=names)
    return cam.read("ChunkModeActive") is True


def free_running_rate(cam: Cam) -> dict:
    """Frames per second free-running, from device timestamps, and the payload."""
    frames = [cam.camera.capture_frame() for _ in range(RATE_FRAMES)]
    ns = [f.metadata["device_timestamp_ns"] for f in frames]
    ids = [f.metadata["frame_id"] for f in frames]
    span = (ns[-1] - ns[0]) / 1e9
    return {
        "fps": (ids[-1] - ids[0]) / span if span > 0 else math.nan,
        "payload": cam.read("PayloadSize"),
        "throughput": cam.read("DeviceLinkCurrentThroughput"),
        "exposure": cam.setting("exposure_time").value,
    }


def check_chunks(rig: Rig) -> None:
    """(c) Chunks: what's offered, whether chunk mode writes while acquiring,
    what each frame carries, the exposure after a write, and the cost."""
    for cam in rig.cams:
        cam.manual()
        if not cam.conn.has("ChunkModeActive"):
            rig.log.say(f"{cam}: no ChunkModeActive through {cam.backend}")
            continue
        entries = cam.range("ChunkSelector") or []
        rig.log.say(f"{cam}: ChunkSelector {entries}")
        rig.log.say(
            f"{cam}: ChunkModeActive {cam.read('ChunkModeActive')!r}, "
            f"{cam.access('ChunkModeActive')} while acquiring"
        )
        with cam.paused():
            stopped = cam.access("ChunkModeActive")
        rig.log.say(f"{cam}: ChunkModeActive {stopped} stopped")
        live_write(cam, rig)
        # Cost and trials run in one format, so on and off compare.
        home = next((f for f in ("Mono16", "RGB8") if f in cam.formats()), None)
        if home:
            cam.set_format(home)
        cam.set("exposure_time", cam.shortest_exposure())
        cost = {"off": free_running_rate(cam)}
        # Every chunk on, to see what each frame carries.
        on = enable_chunks(cam, rig, entries)
        rig.log.say(f"{cam}: chunk mode {'on' if on else 'refused'}")
        if not on:
            continue
        cam.watch_chunks(list(entries))
        for fmt in rig.formats(cam):
            cam.set_format(fmt)
            frames = cam.frames(2)
            chunk = cam.chunk_of(frames[-1])
            meta = frames[-1].metadata
            rig.log.write(
                "frame chunks",
                camera=cam.name,
                format=fmt,
                chunk=chunk,
                exposure_meta=meta.get("exposure_time"),
                gain_meta=meta.get("gain"),
                device_ns=meta.get("device_timestamp_ns"),
                frame_id=meta.get("frame_id"),
                black_nodes={n: cam.read(n) for n in black_nodes(cam)},
            )
            rig.log.say(f"{cam} {fmt}: {json.dumps(chunk, default=_jsonable)[:600]}")
        # Only the wanted ones, for the cost and the trials.
        wanted = [n for n in WANTED_CHUNKS if n in entries]
        enable_chunks(cam, rig, wanted)
        cam.watch_chunks(wanted)
        if home:
            cam.set_format(home)
        cam.set("exposure_time", cam.shortest_exposure())
        cost["on"] = free_running_rate(cam)
        rig.log.write("cost", camera=cam.name, wanted=wanted, cost=cost)
        rig.log.say(f"{cam}: chunk cost, {wanted}: {cost}")
        exposure_trials(cam, rig)
        cam.write("ChunkModeActive", False)


def live_write(cam: Cam, rig: Rig) -> None:
    """Whether ChunkModeActive takes a write while acquiring, and what the
    frames are like after one, before the stream is restarted."""
    if cam.access("ChunkModeActive") != "RW":
        rig.log.say(f"{cam}: ChunkModeActive not writable while acquiring")
        return
    try:
        cam.conn.set_bool("ChunkModeActive", True)
    except DeviceError as exc:
        rig.log.say(f"{cam}: ChunkModeActive write while acquiring refused: {exc}")
        return
    if "ChunkModeActive" not in cam.touched:
        cam.touched.append("ChunkModeActive")
    after = {"payload": cam.read("PayloadSize")}
    try:
        frames = [cam.camera.capture_frame(timeout=5.0) for _ in range(3)]
        after["frames"] = [
            {
                k: f.metadata.get(k)
                for k in ("frame_id", "incomplete_frames", "missing_trailer")
            }
            for f in frames
        ]
    except Exception as exc:  # noqa: BLE001
        after["error"] = f"{type(exc).__name__}: {exc}"
    rig.log.write("live write", camera=cam.name, after=after)
    rig.log.say(f"{cam}: ChunkModeActive written while acquiring; then {after}")
    with cam.paused():
        cam.conn.set_bool("ChunkModeActive", False)


def ms(seconds) -> str:
    return "None" if seconds is None else f"{seconds * 1e3:.4g}"


def exposure_trials(cam: Cam, rig: Rig) -> None:
    """#56: after each exposure write, the exposure the core gives each frame
    against the one its chunk reports."""
    misdated = 0
    for trial in range(TRIALS):
        target = TRIAL_EXPOSURES_S[trial % 2]
        before = cam.setting("exposure_time").value
        cam.set("exposure_time", target)
        written = time.time()
        rows = []
        for _ in range(FRAMES_AFTER_WRITE):
            frame = cam.camera.capture_frame()
            chunk = cam.chunk_of(frame) or {}
            api = chunk.get("api") or chunk.get("nodes") or {}
            reported = api.get("ExposureTime", api.get("ChunkExposureTime"))
            meta = frame.metadata.get("exposure_time")
            rows.append(
                {
                    "frame_id": frame.metadata.get("frame_id"),
                    "meta_s": meta,
                    "chunk_us": reported,
                    "timestamp": frame.timestamp.timestamp() - written,
                    "device_ns": frame.metadata.get("device_timestamp_ns"),
                    "chunk_timestamp": api.get("Timestamp", api.get("ChunkTimestamp")),
                }
            )
        first = rows[0]
        wrong = (
            isinstance(first["chunk_us"], int | float)
            and first["meta_s"] is not None
            and abs(first["chunk_us"] / 1e6 - first["meta_s"]) > 0.01 * first["meta_s"]
        )
        misdated += wrong
        rig.log.write(
            "trial",
            camera=cam.name,
            trial=trial,
            before=before,
            target=target,
            rows=rows,
        )
        rig.log.say(
            f"{cam} trial {trial} {before * 1e3:g} -> {target * 1e3:g} ms: "
            + "; ".join(
                f"#{r['frame_id']} meta {ms(r['meta_s'])} chunk {r['chunk_us']}"
                for r in rows
            )
            + (" MISDATED" if wrong else "")
        )
    rig.log.say(
        f"{cam}: first frame's metadata disagreed with its chunk in {misdated}/{TRIALS}"
    )


def check_dark(rig: Rig) -> None:
    """(a, again) With the caps on: the offset against gain, past 100 ms with
    the temperature, with clamping off, under BlackLevelAuto, and binned."""
    ask(rig.args, "Put the cap on every camera (dark frames).")
    for cam in rig.cams:
        each_camera(rig, cam, "setup", lambda c=cam: dark_setup(c, rig))
        for part in (dark_gains, dark_long, dark_clamp, dark_auto, dark_binning):
            each_camera(rig, cam, part.__name__, lambda c=cam, f=part: f(c, rig))


def dark_setup(cam: Cam, rig: Rig) -> None:
    cam.manual()
    if cam.access("ChunkSelector") == "RW":
        entries = cam.range("ChunkSelector") or []
        if "BlackLevel" in entries and enable_chunks(cam, rig, ["BlackLevel"]):
            cam.watch_chunks(["BlackLevel"])


def dark_formats(cam: Cam, rig: Rig) -> list[str]:
    return [f for f in rig.formats(cam) if f in DARK_FORMATS]


def deepest(cam: Cam, rig: Rig) -> str | None:
    have = dark_formats(cam, rig)
    return next((f for f in ("Mono16", "Mono10g40IDS") if f in have), None)


def gain_steps(cam: Cam) -> list[float]:
    gain = cam.setting("gain")
    if gain.choices:
        found = sorted(gain.choices)
        picks = np.linspace(0, len(found) - 1, DARK_GAIN_STEPS).round().astype(int)
        return sorted({found[i] for i in picks})
    return np.linspace(gain.minimum, gain.maximum, DARK_GAIN_STEPS).tolist()


def second_level(cam: Cam):
    """A BlackLevel well away from the opening one: the top of a percentage
    range (the CM3's ends at 12.48), half of a range in counts."""
    found = cam.range("BlackLevel")
    if cam.access("BlackLevel") != "RW" or not isinstance(found, list):
        return None
    low, high = found[0], found[1]
    return high if high <= 20 else low + (high - low) / 2


def dark_say(cam: Cam, rig: Rig, label: str, s: dict) -> None:
    rig.log.say(
        f"{cam} {label}: {headline(s)}; chunk {chunk_black(s)}; "
        f"{s.get('temperature')} C"
    )


def dark_gains(cam: Cam, rig: Rig) -> None:
    opening = cam.opening_value("BlackLevel")
    for fmt in dark_formats(cam, rig):
        cam.set_format(fmt)
        shortest = cam.shortest_exposure()
        cam.set("exposure_time", shortest)
        for level in dict.fromkeys([opening, second_level(cam)]):
            if level is not None:
                cam.write("BlackLevel", level)
            for g in gain_steps(cam):
                cam.set("gain", g)
                s = black_reading(
                    cam,
                    rig,
                    part="gain",
                    black_level_set=level,
                    gain_set=g,
                    exposure_set=shortest,
                    temperature=cam.read("DeviceTemperature"),
                )
                dark_say(cam, rig, f"{fmt} BlackLevel {level} gain {g:.2f}", s)
        if opening is not None:
            cam.write("BlackLevel", opening)
        cam.set("gain", cam.lowest_gain())


def dark_long(cam: Cam, rig: Rig) -> None:
    fmt = deepest(cam, rig)
    if fmt is None:
        return
    cam.set_format(fmt)
    longest = cam.setting("exposure_time").maximum
    if cam.read("BlackLevel") == 0 and (level := second_level(cam)) is not None:
        cam.write("BlackLevel", level)  # a clipped median can't show drift
    steps = gain_steps(cam)
    for g in sorted({steps[0], steps[len(steps) // 2], steps[-1]}):
        cam.set("gain", g)
        for exposure in [e for e in LONG_EXPOSURES_S if e <= longest]:
            cam.set("exposure_time", exposure)
            s = black_reading(
                cam,
                rig,
                part="long",
                gain_set=g,
                exposure_set=exposure,
                temperature=cam.read("DeviceTemperature"),
            )
            dark_say(cam, rig, f"{fmt} {exposure * 1e3:g} ms gain {g:.2f}", s)
    cam.set("gain", cam.lowest_gain())
    cam.set("exposure_time", cam.shortest_exposure())


def dark_clamp(cam: Cam, rig: Rig) -> None:
    fmt = deepest(cam, rig)
    if fmt is None or cam.access("BlackLevelClampingEnable") != "RW":
        rig.log.say(f"{cam}: no writable BlackLevelClampingEnable; skipped")
        return
    cam.set_format(fmt)
    cam.set("exposure_time", cam.shortest_exposure())
    opening = cam.opening_value("BlackLevel")
    for clamp in (False, True):
        how = cam.write("BlackLevelClampingEnable", clamp)
        for level in dict.fromkeys([0.0, opening]):
            cam.write("BlackLevel", level)
            for g in sorted({cam.lowest_gain(), cam.highest_gain()}):
                cam.set("gain", g)
                s = black_reading(
                    cam,
                    rig,
                    part="clamp",
                    clamp=clamp,
                    write=how,
                    black_level_set=level,
                    gain_set=g,
                )
                dark_say(
                    cam,
                    rig,
                    f"{fmt} clamp {clamp} ({how}) BlackLevel {level} gain {g:.2f}",
                    s,
                )
    cam.write("BlackLevel", opening)
    cam.set("gain", cam.lowest_gain())


def dark_auto(cam: Cam, rig: Rig) -> None:
    """Each BlackLevelAuto entry the camera takes: what the node, its chunk and
    the frames say, frame by frame."""
    fmt = deepest(cam, rig)
    entries = cam.range("BlackLevelAuto")
    if fmt is None or not isinstance(entries, list):
        rig.log.say(f"{cam}: no BlackLevelAuto entries; skipped")
        return
    cam.set_format(fmt)
    cam.set("exposure_time", cam.shortest_exposure())
    found = cam.read("BlackLevelAuto")
    for entry in [e for e in entries if e != found] + [found]:
        how = cam.write("BlackLevelAuto", entry)
        rows = []
        for _ in range(AUTO_FRAMES):
            frame = cam.camera.capture_frame(not_before=datetime.now(UTC))
            chunk = cam.chunk_of(frame) or {}
            rows.append(
                {
                    "median": float(np.median(frame.pixels)),
                    "node": cam.read("BlackLevel"),
                    "auto": cam.read("BlackLevelAuto"),
                    "chunk": chunk_black({"chunk": chunk}),
                }
            )
        rig.log.write("auto", camera=cam.name, entry=entry, write=how, rows=rows)
        rig.log.say(
            f"{cam} {fmt} BlackLevelAuto {entry} ({how}): "
            + "; ".join(f"{r['median']:g} node {r['node']} {r['auto']}" for r in rows)
        )


def dark_binning(cam: Cam, rig: Rig) -> None:
    """2 x 2 binning in each mode the camera offers, against unbinned."""
    fmt = deepest(cam, rig)
    with cam.paused():
        writable = [
            n for n in ("BinningHorizontal", "BinningVertical") if cam.access(n) == "RW"
        ]
    if fmt is None or "BinningVertical" not in writable:
        rig.log.say(f"{cam}: no writable binning; skipped")
        return
    cam.set_format(fmt)
    cam.set("exposure_time", cam.shortest_exposure())
    # Off the floor, or a clipped median hides whether binning sums the offset.
    level = second_level(cam)
    if level is not None:
        cam.write("BlackLevel", level)
    modes = [
        n
        for n in ("BinningControl", "BinningHorizontalMode", "BinningVerticalMode")
        if isinstance(cam.range(n), list)
    ]
    entries = cam.range(modes[0]) if modes else [None]
    for entry in entries:
        # The IDS refuses a write of its only mode, and its stream breaks after.
        hows = {
            n: cam.write(n, entry)
            for n in modes
            if entry in cam.range(n) and cam.read(n) != entry
        }
        for size in (2, 1):
            # The CM3's BinningHorizontal is read-only and follows BinningVertical.
            # Paused: the IDS takes binning live through Aravis, then sends only
            # size-mismatch frames.
            with cam.paused():
                for n in writable:
                    hows[n] = cam.write(n, size)
            rig.log.say(f"{cam} binning {size} {entry}: {hows}")
            s = black_reading(
                cam,
                rig,
                part="binning",
                mode=entry,
                binning=size,
                write=hows,
                width=cam.read("Width"),
                height=cam.read("Height"),
            )
            dark_say(
                cam,
                rig,
                f"{fmt} binning {size} {entry} {hows} {s['width']}x{s['height']}",
                s,
            )


def check_followup(rig: Rig) -> None:
    """With the caps off: Mono8 sharpening without the processing check's
    writes before it, the exposure across a format change that raises the
    minimum, and whether chunk mode outlives a close."""
    for cam in rig.cams:
        for part in (followup_mono8, followup_exposure, followup_chunk_mode):
            each_camera(rig, cam, part.__name__, lambda c=cam, f=part: f(c, rig))


def followup_mono8(cam: Cam, rig: Rig) -> None:
    if not {"Mono8", "Mono16"} <= set(cam.formats()):
        return
    cam.set_format("Mono16")
    if cam.setting("ExposureAuto") is not None:
        cam.set("ExposureAuto", "Continuous")
        for _ in range(20):
            cam.camera.capture_frame()
    cam.manual()
    state = {n: cam.read(n) for n in ("GammaEnabled", "SharpnessAuto", "Sharpness")}
    rig.log.say(
        f"{cam}: Mono16 as found {state}, exposure {cam.setting('exposure_time').value}"
    )
    mono8_sharpening(cam, rig)


def followup_exposure(cam: Cam, rig: Rig) -> None:
    """Shortest exposure in the format with the lowest minimum, then a switch
    to the one with the highest."""
    mins = {}
    for fmt in cam.formats():
        cam.set_format(fmt)
        mins[fmt] = cam.shortest_exposure()
    low, high = min(mins, key=mins.get), max(mins, key=mins.get)
    cam.set_format(low)
    cam.set("exposure_time", mins[low])
    cam.set_format(high)
    after = cam.setting("exposure_time")
    node = cam.read("ExposureTime")
    frame = cam.camera.capture_frame(not_before=datetime.now(UTC))
    result = {
        "minimums": mins,
        "from": low,
        "to": high,
        "set": mins[low],
        "setting": after.value,
        "minimum": after.minimum,
        "node_us": node,
        "frame_exposure": frame.metadata.get("exposure_time"),
    }
    rig.log.write("exposure across format", camera=cam.name, **result)
    rig.log.say(
        f"{cam}: exposure {mins[low]:.3g} s in {low} -> {high} (min "
        f"{after.minimum:.3g}): setting {after.value:.3g}, node {node} us, "
        f"frame {result['frame_exposure']}"
    )


def followup_chunk_mode(cam: Cam, rig: Rig) -> None:
    if not cam.conn.has("ChunkModeActive"):
        return
    with cam.paused():
        cam.conn.set_bool("ChunkModeActive", True)
    if "ChunkModeActive" not in cam.touched:
        cam.touched.append("ChunkModeActive")
    cam.camera.close()
    cam.camera.open()
    after = cam.read("ChunkModeActive")
    frame = cam.camera.capture_frame()
    rig.log.write(
        "chunk mode reopened",
        camera=cam.name,
        after=after,
        shape=list(frame.pixels.shape),
    )
    rig.log.say(
        f"{cam}: ChunkModeActive after close and open: {after}; frame "
        f"{frame.pixels.shape}"
    )
    with cam.paused():
        cam.conn.set_bool("ChunkModeActive", False)


def check_restore(rig: Rig) -> None:
    """Nothing: closing does the work, from --baseline if given."""


CHECKS = {
    "nodes": check_nodes,
    "processing": check_processing,
    "chunks": check_chunks,
    "black": check_black,
    "dark": check_dark,
    "followup": check_followup,
    "restore": check_restore,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "check",
        help=f"one of {', '.join([*CHECKS, 'all'])}, or several, comma-separated",
    )
    parser.add_argument(
        "--backend", default="aravis", choices=("aravis", "spinnaker", "gentl")
    )
    parser.add_argument("--producer", help="GenTL producer (.cti)")
    parser.add_argument(
        "--serial", action="append", help="cameras to open (default: all)"
    )
    parser.add_argument(
        "--formats", nargs="*", help="pixel formats to run (default: every one)"
    )
    parser.add_argument("--yes", action="store_true", help="don't stop for the caps")
    parser.add_argument("--out", type=Path, help="results folder")
    parser.add_argument(
        "--baseline",
        type=Path,
        help="an earlier run's results folder, to restore its baseline on close",
    )
    args = parser.parse_args()
    every = ["nodes", "processing", "chunks", "black"]
    checks = every if args.check == "all" else args.check.split(",")
    unknown = [c for c in checks if c not in CHECKS]
    if unknown:
        parser.error(f"unknown checks {unknown}; choose from {', '.join(CHECKS)}, all")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"{stamp}-{args.backend}-{'-'.join(checks)}"
    log = Log(args.out or HERE / "results" / name)
    args.save_xml = "nodes" in checks
    log.write("args", args=vars(args), argv=sys.argv)
    rig = Rig(args, log)
    failed = False
    try:
        for check in checks:
            log.open(check)
            started = time.perf_counter()
            try:
                CHECKS[check](rig)
            except Exception as exc:  # noqa: BLE001 - keep going to the next check
                failed = True
                log.say(f"check {check} failed: {type(exc).__name__}: {exc}")
                log.write("error", traceback=traceback.format_exc())
            log.say(f"[{check}: {time.perf_counter() - started:.0f} s]")
    finally:
        log.open("restore")
        rig.close()
    log.say(f"results in {log.root}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
