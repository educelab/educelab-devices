"""Exposure-integrity probe for GenICam cameras (cm3-exposure_20261120, Task 1.1).

    venv/bin/python conductor/tracks/_archive/cm3-exposure_20261120/probe/probe.py CHECK \
        [--serial S ...] [--target S] [--monitor S] [--backend aravis]

Checks, from the track's plan:

    nodes  every timing node on each camera, with ranges
    cross  one exposure free-running, triggered by the capture, triggered by
           trigger(), and after switches between them, on each camera; then
           each camera idle after pgs-scan's preview swap
    a      which state is true: states a, b and c at several exposures
    b      replay pgs-scan's _idle_hidden_cameras, dropping one step at a time
    c      rate nodes, the exposure ceiling, and which writes move which ranges
    d      fit the rate to a long exposure through ROI and decimation changes
    e      time a trigger switch, step by step
    formats  one exposure in each pixel format
    limits   throughput-limit writes on an idle camera, and its next frame
    all    nodes, then a to e, formats and limits on the target, then cross

Every camera listed (or attached) opens. The target is --target, or the
first. The monitor (--monitor, or the next camera) stays free-running at
80 MB/s and is metered beside each reading, to show light drift; it never
joins a replay. The rest idle on their software trigger, as pgs-scan leaves
them, and replays of its preview swap run among them and the target.

Levels are mean DN over fixed sets of 64-pixel blocks chosen on each camera's
first frame: the brightest twentieth ("bright", the Spectralon where it's in
view) and a middle band ("mid"), for exposures that saturate the bright set.
Each camera's black level comes from a fit in state a, and ratios are taken
after subtracting it. Pass --light with an XLC2's unit ID to hold its light on for
the run; daylight alone drifts too much for ratios. Results go to probe/results/<time>/<check>.jsonl, with
a summary printed as it runs. Cameras are put back as found at the end.
"""

import argparse
import json
import math
import re
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from educelab.devices.cameras.base import PreviewRegion
from educelab.devices.errors import DeviceError

HERE = Path(__file__).resolve().parent
FAMILIES = (
    "Acquisition",
    "Trigger",
    "Sensor",
    "Exposure",
    "AutoExposure",
    "DeviceLinkThroughput",
    "Gain",
    "BlackLevel",
    "Sharpness",
    "Decimation",
    "PixelFormat",
)
GEOMETRY = ("Width", "Height", "OffsetX", "OffsetY")
RANGED = (
    "ExposureTime",
    "AcquisitionFrameRate",
    "DeviceLinkThroughputLimit",
    "Width",
    "Height",
    "AutoExposureTimeUpperLimit",
)
# The values the write-effects table compares (check c).
WATCHED = (
    "ExposureTime",
    "AcquisitionFrameRate",
    "AcquisitionFrameRateAuto",
    "AcquisitionFrameRateEnabled",
    "AcquisitionResultingFrameRate",
    "DeviceLinkThroughputLimit",
    "AutoExposureTimeUpperLimit",
    "ExposureMaxUsInq_Float",
    "SensorShutterMode",
    "TriggerMode",
    "PixelFormat",
)
FLOAT_TAGS = {"Float", "FloatReg", "Converter", "SwissKnife"}
INT_TAGS = {"Integer", "IntReg", "MaskedIntReg", "IntConverter", "IntSwissKnife"}
TYPED_TAGS = FLOAT_TAGS | INT_TAGS | {"Enumeration", "Boolean", "StringReg", "String"}
# SFNC names, for backends whose node map can't be listed.
FALLBACK_NODES = (
    "AcquisitionMode",
    "AcquisitionFrameRate",
    "AcquisitionFrameRateAuto",
    "AcquisitionFrameRateEnable",
    "AcquisitionFrameRateEnabled",
    "AcquisitionResultingFrameRate",
    "AcquisitionStatus",
    "AutoExposureTimeLowerLimit",
    "AutoExposureTimeUpperLimit",
    "BlackLevel",
    "DecimationVertical",
    "DeviceLinkThroughputLimit",
    "DeviceLinkThroughputLimitMode",
    "ExposureAuto",
    "ExposureMode",
    "ExposureTime",
    "Gain",
    "GainAuto",
    "PixelFormat",
    "SensorShutterMode",
    "TriggerMode",
    "TriggerOverlap",
    "TriggerSelector",
    "TriggerSource",
)

BLOCK = 64
BANDS = 32  # row bands in a profile
FRAMES = 4  # frames averaged per reading
MONITOR_FRAMES = 2
BUDGET_MBPS = 400.0  # pgs-scan's link budget in the report
CAP_TOLERANCE_MBPS = 0.5  # pgs-scan's camera_writes.CAP_TOLERANCE_MBPS
IDLE_MBPS = 80.0
PREVIEW_VIEW = 800  # pixels on a preview view's longest side
TARGET_FRACTION = 0.3  # of full scale above black, leaving room for 2.3x
EXPOSURE_RANGE_S = (0.001, 0.025)
LONG_S = 0.040  # past the 27.9 ms cap the report found
MAX_TESTED_S = 0.3
SPREAD_FLAG = 0.01
# The XLC2 is steady to 1 % from 30 ms after switching on (pgs-scan's report, 2026-11-20).
LIGHT_SETTLE_S = 1.0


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
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


# --- Metering ----------------------------------------------------------------------


def luminance(pixels: np.ndarray) -> np.ndarray:
    px = pixels.astype(np.float32)
    return px.mean(axis=2) if px.ndim == 3 else px


def block_means(px: np.ndarray) -> np.ndarray:
    h, w = (px.shape[0] // BLOCK) * BLOCK, (px.shape[1] // BLOCK) * BLOCK
    return px[:h, :w].reshape(h // BLOCK, BLOCK, w // BLOCK, BLOCK).mean(axis=(1, 3))


@dataclass
class Masks:
    """Block sets chosen on one frame, for frames of the same shape."""

    shape: tuple[int, int]
    bright: np.ndarray
    mid: np.ndarray

    @classmethod
    def choose(cls, px: np.ndarray) -> "Masks":
        blocks = block_means(px)
        bright = blocks >= np.percentile(blocks, 95)
        low, high = np.percentile(blocks, [40, 60])
        mid = (blocks >= low) & (blocks <= high)
        return cls(px.shape, bright, mid)

    def centroid_row(self) -> float:
        rows = np.nonzero(self.bright)[0]
        return float(rows.mean() + 0.5) * BLOCK


def meter(frames, masks: Masks | None) -> dict:
    """Levels of a reading: frames of one state, averaged."""
    px = np.mean([luminance(f.pixels) for f in frames], axis=0)
    full_scale = frames[0].metadata["full_scale"]
    meta = frames[0].metadata
    out = {
        "frames": len(frames),
        "shape": list(px.shape),
        "whole": float(px.mean()),
        "p999": float(np.percentile(px, 99.9)),
        "saturated": float(
            np.mean([(luminance(f.pixels) >= full_scale).mean() for f in frames])
        ),
        "exposure_meta": [f.metadata["exposure_time"] for f in frames],
        "gain_meta": meta.get("gain"),
        "frame_ids": [f.metadata["frame_id"] for f in frames],
        "device_ns": [f.metadata["device_timestamp_ns"] for f in frames],
        "retriggers": [f.metadata.get("retriggers") for f in frames],
        "stale": [f.metadata.get("stale_frames") for f in frames],
        "rows": [float(b.mean()) for b in np.array_split(px, BANDS, axis=0)],
    }
    if len(frames) > 1 and frames[-1].metadata["frame_id"] != meta["frame_id"]:
        ids = out["frame_ids"]
        out["period_s"] = (
            (out["device_ns"][-1] - out["device_ns"][0]) / 1e9 / (ids[-1] - ids[0])
        )
    if masks is not None and px.shape == masks.shape:
        blocks = block_means(px)
        sat = np.mean(
            [block_means(luminance(f.pixels) >= full_scale) for f in frames], axis=0
        )
        for name in ("bright", "mid"):
            mask = getattr(masks, name)
            out[name] = float(blocks[mask].mean())
            out[f"{name}_saturated"] = float(sat[mask].mean())
            out[f"{name}_frames"] = [
                float(block_means(luminance(f.pixels))[mask].mean()) for f in frames
            ]
    return out


def fit(points: list[tuple[float, float]]) -> dict:
    """Level against exposure: slope per second, intercept, and rms residual."""
    x, y = np.array(points, dtype=float).T
    if len(x) < 2 or np.ptp(x) == 0:
        return {"slope": math.nan, "intercept": math.nan, "rms": math.nan}
    slope, intercept = np.polyfit(x, y, 1)
    rms = float(np.sqrt(np.mean((y - (slope * x + intercept)) ** 2)))
    return {"slope": float(slope), "intercept": float(intercept), "rms": rms}


# --- One camera ----------------------------------------------------------------------


@dataclass(eq=False)
class Cam:
    camera: object
    name: str
    log: Log
    kinds: dict[str, str] = field(default_factory=dict)
    masks: Masks | None = None
    black: dict[str, float] = field(default_factory=dict)
    slope: dict[str, float] = field(default_factory=dict)
    exposure: float | None = None  # the exposure last set
    chosen: float | None = None  # the run's exposure, from choose_exposure
    # The pixel format the probe runs it in: --pixel-format where it has it.
    format: str = "Mono16"
    # What cap(None) means, where the link can't carry the camera's maximum.
    max_mbps: float | None = None
    found: dict = field(default_factory=dict)

    @property
    def conn(self):
        return self.camera._connection

    @property
    def serial(self) -> str:
        return self.camera.info.serial_number

    def __repr__(self) -> str:
        return self.name

    # Nodes

    def kind(self, name: str) -> str | None:
        if name in self.kinds:
            return self.kinds[name]
        conn = self.conn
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

    def read(self, name: str):
        conn = self.conn
        if not conn.has(name) or not conn.is_readable(name):
            return None
        getter = {
            "enum": conn.get_enum,
            "float": conn.get_float,
            "int": conn.get_int,
            "bool": conn.get_bool,
            "string": conn.get_string,
        }[self.kind(name)]
        try:
            return getter(name)
        except DeviceError as exc:
            return f"error: {exc}"

    def range(self, name: str):
        conn = self.conn
        if not conn.has(name) or not conn.is_readable(name):
            return None
        try:
            if self.kind(name) == "float":
                return list(conn.float_range(name))
            if self.kind(name) == "int":
                return list(conn.int_range(name))
        except DeviceError as exc:
            return f"error: {exc}"
        return None

    def snapshot(self, names=None) -> dict:
        names = names or self.node_names()
        found = {n: self.read(n) for n in names}
        found["ranges"] = {n: self.range(n) for n in RANGED if self.conn.has(n)}
        return found

    def watched(self) -> dict:
        found = {n: self.read(n) for n in WATCHED if self.conn.has(n)}
        for n in RANGED:
            if self.conn.has(n):
                found[f"{n}.range"] = self.range(n)
        return found

    def node_names(self) -> list[str]:
        return [n for n in self.kinds if n.startswith(FAMILIES + GEOMETRY)]

    def write(self, name: str, value) -> str:
        """Write a node live, or with acquisition paused if it isn't writable
        while acquiring. Returns how, or why not."""
        setter = {
            "enum": self.conn.set_enum,
            "float": self.conn.set_float,
            "int": self.conn.set_int,
            "bool": self.conn.set_bool,
        }[self.kind(name)]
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

    def restart(self) -> float:
        started = time.perf_counter()
        with self.paused():
            pass
        return time.perf_counter() - started

    # Settings, through the library

    def setting(self, name: str):
        try:
            return self.camera.setting(name).value
        except KeyError:
            return None

    def set(self, name: str, value) -> float:
        started = time.perf_counter()
        self.camera.set_setting(name, value)
        return time.perf_counter() - started

    def trigger_mode(self) -> str | None:
        return self.setting("trigger")

    def set_exposure(self, seconds: float) -> None:
        self.set("exposure_time", seconds)
        self.exposure = seconds

    def cap(self, mbps: float | None) -> None:
        """Set the throughput limit (None: its maximum, or max_mbps), clamped
        to its range, where it differs."""
        found = self.camera.setting("throughput_limit")
        mbps = self.max_mbps if mbps is None else mbps
        target = (
            found.maximum
            if mbps is None
            else max(found.minimum, min(mbps, found.maximum))
        )
        if found.value is None or abs(found.value - target) > CAP_TOLERANCE_MBPS:
            self.camera.set_setting("throughput_limit", target)

    # Readings

    def shoot(self, mode: str, n: int = FRAMES) -> list:
        """Frames from ``free`` running, a capture that ``fires`` its own
        trigger, or a capture after ``trigger()``."""
        frames = []
        if mode == "free":
            # The first frame after a write can still have the old settings.
            self.camera.capture_frame(not_before=datetime.now(UTC))
        for _ in range(n):
            if mode == "trigger":
                self.camera.trigger()
            not_before = datetime.now(UTC) if mode == "free" else None
            frames.append(self.camera.capture_frame(not_before=not_before))
        return frames

    def reading(self, mode: str, n: int = FRAMES, monitor: "Cam | None" = None):
        frames = self.shoot(mode, n)
        if self.masks is None:
            self.masks = Masks.choose(luminance(frames[0].pixels))
        found = meter(frames, self.masks)
        found["mode"] = mode
        found["exposure_set"] = self.exposure
        for name in ("bright", "mid", "whole"):
            if name in found and name in self.black:
                found[f"{name}_signal"] = found[name] - self.black[name]
        if monitor is not None:
            found["monitor"] = monitor.monitor_level()
        return found

    def monitor_level(self) -> float:
        found = meter(self.shoot("free", MONITOR_FRAMES), self.masks)
        name = "bright" if "bright" in found else "whole"
        return found[name] - self.black.get(name, 0.0)

    def calibrate(self, exposures) -> dict:
        """Fit level against exposure free-running, for the black level."""
        points: dict[str, list] = {"bright": [], "mid": [], "whole": []}
        readings = []
        for e in exposures:
            self.set_exposure(e)
            r = self.reading("free")
            readings.append(r)
            for name, found in points.items():
                found.append((e, r[name]))
        fits = {name: fit(p) for name, p in points.items()}
        self.black = {name: f["intercept"] for name, f in fits.items()}
        self.slope = {name: f["slope"] for name, f in fits.items()}
        self.log.write("calibration", camera=self.name, fits=fits, readings=readings)
        return fits

    def signal(self, reading: dict, name: str = "bright") -> float:
        return reading[name] - self.black.get(name, 0.0)

    def implied_exposure(self, reading: dict) -> tuple[float, str]:
        """The exposure a reading's level implies, from the free-running fit,
        on the brightest block set that isn't saturated."""
        for name in ("bright", "mid"):
            if reading.get(f"{name}_saturated", 1) < 0.001 and self.slope.get(name):
                return self.signal(reading, name) / self.slope[name], name
        return math.nan, "saturated"


def node_kinds(cam: Cam, cache: dict) -> dict[str, str]:
    """Node names in the probe's families, with their kinds, from the camera's
    GenICam XML where the backend can list it."""
    device = getattr(cam.conn, "_device", None)
    xml = None
    if device is not None:
        try:
            xml = device.get_genicam_xml()
            xml = xml[0] if isinstance(xml, tuple) else xml
        except (UnicodeDecodeError, AttributeError) as exc:
            cam.log.write("note", camera=cam.name, text=f"no XML: {exc}")
    model = cam.camera.info.model
    if xml:
        kinds = {}
        for tag, name in re.findall(r'<(\w+)\s+Name="([^"]+)"', str(xml)):
            if tag not in TYPED_TAGS or name in kinds:
                continue
            kinds[name] = (
                "float"
                if tag in FLOAT_TAGS
                else "int"
                if tag in INT_TAGS
                else "enum"
                if tag == "Enumeration"
                else "bool"
                if tag == "Boolean"
                else "string"
            )
        cache[model] = kinds
    elif model in cache:
        kinds = dict(cache[model])
    else:
        kinds = {}
        for name in FALLBACK_NODES + GEOMETRY:
            if cam.conn.has(name):
                kinds[name] = cam.kind(name)
    return kinds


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


class Rig:
    def __init__(self, args, log: Log) -> None:
        self.args = args
        self.log = log
        self.light = None
        if args.light:
            from educelab.devices.lights.xlc import XLC2

            self.light = XLC2(serial_number=args.light)
            self.light.open()
            self.light.set_level(args.light_channel, args.light_level)
            log.say(f"{args.light} {args.light_channel} at {args.light_level:.0%}")
            time.sleep(LIGHT_SETTLE_S)
        cls, kwargs = open_class(args)
        serials = args.serial or [i.serial_number for i in cls.discover(**kwargs)]
        if not serials:
            raise SystemExit("no cameras found")
        self.cams: list[Cam] = []
        cache: dict = {}
        for serial in serials:
            camera = cls(serial, **kwargs)
            camera.open()
            cam = Cam(camera, f"{serial}", log)
            cam.kinds = node_kinds(cam, cache)
            self.cams.append(cam)
            cam.found = self.record_found(cam)
            log.write("opened", camera=cam.name, info=str(camera.info))
            # Five free-running cameras overload one link, as at pgs-scan's open.
            if cam.setting("throughput_limit") is not None:
                cam.cap(IDLE_MBPS)
        self.target = self.pick(args.target, 0)
        self.monitor = self.pick(args.monitor, self.cams.index(self.target) + 1)
        for cam in self.cams:
            self.prepare(cam)
        log.say(
            f"cameras {', '.join(c.name for c in self.cams)}; target {self.target}, "
            f"monitor {self.monitor}; format {args.pixel_format}"
        )
        for cam in self.cams:
            if cam not in (self.target, self.monitor):
                cam.set("trigger", "Software")
        self.target.max_mbps = args.target_mbps
        self.target.cap(None)
        mon = self.monitor
        mon.chosen = self.choose_exposure(mon)
        mon.set_exposure(mon.chosen)
        mon.calibrate([mon.chosen / 2, mon.chosen])

    def pick(self, serial: str | None, index: int) -> Cam:
        if serial is not None:
            return next(c for c in self.cams if serial in (c.name, c.serial))
        return self.cams[index % len(self.cams)]

    def others(self, *excluded: Cam) -> list[Cam]:
        return [c for c in self.cams if c not in excluded]

    def record_found(self, cam: Cam) -> dict:
        names = (
            "PixelFormat",
            "ExposureAuto",
            "GainAuto",
            "ExposureTime",
            "Gain",
            "AcquisitionFrameRateAuto",
            "AcquisitionFrameRateEnabled",
            "AcquisitionFrameRateEnable",
            "AcquisitionFrameRate",
            "DeviceLinkThroughputLimit",
            "TriggerMode",
        )
        return {n: cam.read(n) for n in names if cam.conn.has(n)}

    def prepare(self, cam: Cam) -> None:
        choices = cam.camera.setting("pixel_format").choices or ()
        wanted = self.args.pixel_format
        cam.format = wanted if wanted in choices else "Mono16"
        if cam.setting("pixel_format") != cam.format:
            cam.set("pixel_format", cam.format)
        for auto in ("ExposureAuto", "GainAuto"):
            if cam.setting(auto) not in (None, "Off"):
                cam.set(auto, "Off")
        gain = cam.camera.setting("gain")
        zero = 0.0 if gain.choices is None else min(gain.choices, key=abs)
        cam.set("gain", max(zero, gain.minimum or zero))
        if cam.setting("throughput_limit") is not None:
            cam.cap(IDLE_MBPS)

    def choose_exposure(self, cam: Cam) -> float:
        """An exposure putting the brightest pixels near TARGET_FRACTION of
        full scale, free-running, unless --exposure is given."""
        if self.args.exposure:
            return self.args.exposure
        mode = cam.trigger_mode()
        if mode not in (None, "Off"):
            cam.set("trigger", "Off")
        points = []
        for e in (0.002, 0.006):
            cam.set_exposure(e)
            frames = cam.shoot("free", 2)
            points.append((e, meter(frames, None)["p999"]))
            full_scale = frames[0].metadata["full_scale"]
        f = fit(points)
        top = f["intercept"] + TARGET_FRACTION * (full_scale - f["intercept"])
        chosen = (top - f["intercept"]) / f["slope"] if f["slope"] > 0 else math.inf
        chosen = round(min(max(chosen, EXPOSURE_RANGE_S[0]), EXPOSURE_RANGE_S[1]), 4)
        self.log.write("exposure", camera=cam.name, fit=f, chosen=chosen)
        self.log.say(
            f"{cam}: exposure {chosen * 1e3:.1f} ms (p99.9 {points[-1][1]:.0f} DN at "
            f"6 ms, black ~{f['intercept']:.0f}, full scale {full_scale})"
        )
        if mode not in (None, "Off"):
            cam.set("trigger", mode)
        return chosen

    # pgs-scan's preview swap (camera_rigs._idle_hidden_cameras and _cap_link)

    def set_triggers(self, modes: dict, *, concurrent: bool = True) -> dict:
        modes = {c: m for c, m in modes.items() if c.trigger_mode() != m}
        if not modes:
            return {}
        started = time.perf_counter()

        def switch(cam, mode):
            t = time.perf_counter()
            cam.camera.set_setting("trigger", mode)
            return time.perf_counter() - t

        if concurrent:
            with ThreadPoolExecutor(max_workers=len(modes)) as pool:
                jobs = {c: pool.submit(switch, c, m) for c, m in modes.items()}
                times = {c.name: j.result() for c, j in jobs.items()}
        else:
            times = {c.name: switch(c, m) for c, m in modes.items()}
        times["total"] = time.perf_counter() - started
        return times

    def cap_link(self, on_screen: Cam, cams: list[Cam]) -> dict:
        """pgs-scan's caps: the camera on screen gets the budget, clamped to its
        maximum, and the idle ones share it with every camera."""
        share = BUDGET_MBPS / len(self.cams)
        written = {}
        for cam in cams:
            found = cam.camera.setting("throughput_limit")
            target = min(BUDGET_MBPS if cam is on_screen else share, found.maximum)
            if cam.max_mbps is not None:
                target = min(target, cam.max_mbps)
            target = max(target, found.minimum)
            if found.value is None or abs(found.value - target) > CAP_TOLERANCE_MBPS:
                cam.camera.set_setting("throughput_limit", target)
                written[cam.name] = target
        return written

    def swap(self, on_screen: Cam, variant: str = "full", cams=None) -> dict:
        """Put ``on_screen`` free-running and the rest of ``cams`` idle, as
        pgs-scan does when the camera on screen changes, with one step changed
        by ``variant``."""
        cams = cams or self.others(self.monitor)
        if variant == "alone":
            # Only the camera leaving the screen switches; nothing comes on.
            cams = [
                c for c in cams if c is not on_screen and c.trigger_mode() != "Software"
            ]
        steps = {}
        if variant.startswith("preview"):
            # pgs-scan ends the leaving camera's preview feed before the swap.
            region = (
                PreviewRegion(0.4, 0.4, 0.2, 0.2) if variant == "preview-zoom" else None
            )
            for cam in cams:
                if cam is not on_screen and cam.trigger_mode() == "Off":
                    geometry = cam.camera.start_preview(region, min_size=PREVIEW_VIEW)
                    for _ in range(10):
                        cam.camera.preview_frame()
                    cam.camera.stop_preview()
                    steps["preview"] = {cam.name: str(geometry)}
        if variant == "format":
            other = "Mono8" if cam.format != "Mono8" else "Mono16"
            for cam in cams:
                cam.set("pixel_format", other)
                cam.set("pixel_format", cam.format)
            steps["format"] = other
        modes = {c: ("Off" if c is on_screen else "Software") for c in cams}
        if variant == "caps-first":
            steps["caps"] = self.cap_link(on_screen, cams)
        steps["triggers"] = self.set_triggers(modes, concurrent=variant != "sequential")
        if variant not in ("caps-first", "no-caps"):
            steps["caps"] = self.cap_link(on_screen, cams)
        if variant == "restart":
            steps["restarts"] = {
                c.name: c.restart() for c in cams if c is not on_screen
            }
        self.log.write("swap", on_screen=on_screen.name, variant=variant, steps=steps)
        return steps

    def close(self) -> None:
        if self.light is not None:
            try:
                self.light.set_level(self.args.light_channel, 0.0)
                self.light.close()
            except DeviceError as exc:
                self.log.say(f"{self.args.light}: not turned off: {exc}")
        for cam in self.cams:
            try:
                self.restore(cam)
            except Exception as exc:  # noqa: BLE001 - put back what we can
                self.log.say(f"{cam}: not fully restored: {exc}")
            try:
                cam.camera.close()
            except DeviceError as exc:
                self.log.say(f"{cam}: close failed: {exc}")

    def restore(self, cam: Cam) -> None:
        found = cam.found
        if cam.trigger_mode() not in (None, "Off"):
            cam.set("trigger", "Off")
        if "PixelFormat" in found and cam.read("PixelFormat") != found["PixelFormat"]:
            cam.set("pixel_format", found["PixelFormat"])
        for name in ("AcquisitionFrameRateEnabled", "AcquisitionFrameRateEnable"):
            if name in found:
                cam.write(name, found[name])
        if (
            found.get("AcquisitionFrameRateAuto") == "Off"
            and "AcquisitionFrameRate" in found
        ):
            cam.write("AcquisitionFrameRateAuto", "Off")
            cam.write("AcquisitionFrameRate", found["AcquisitionFrameRate"])
        if "AcquisitionFrameRateAuto" in found:
            cam.write("AcquisitionFrameRateAuto", found["AcquisitionFrameRateAuto"])
        limit = found.get("DeviceLinkThroughputLimit")
        if isinstance(limit, int):
            cam.cap(limit / 1e6)
        for auto, node in (("ExposureAuto", "ExposureTime"), ("GainAuto", "Gain")):
            if found.get(auto) == "Off" and node in found:
                cam.write(node, found[node])
            elif auto in found:
                cam.set(auto, found[auto])


# --- Checks ---------------------------------------------------------------------------


def spread(reading: dict) -> float:
    """How far a reading's frames differ, as a fraction of their mean. Over
    SPREAD_FLAG, the scene probably changed during it."""
    levels = reading.get("bright_frames") or [reading["whole"]]
    return (max(levels) - min(levels)) / (sum(levels) / len(levels))


def ratio(cam: Cam, reading: dict, base: dict, name: str = "bright") -> float:
    """Black-subtracted level against a base reading, corrected by the monitor."""
    r = cam.signal(reading, name) / cam.signal(base, name)
    if reading.get("monitor") and base.get("monitor"):
        r /= reading["monitor"] / base["monitor"]
    return r


def ensure_free(cam: Cam, rig: Rig, cap: float | None = None) -> None:
    if cam.trigger_mode() not in (None, "Off"):
        cam.set("trigger", "Off")
    if cam.setting("throughput_limit") is not None:
        cam.cap(cap)


def on_screen(cam: Cam, rig: Rig) -> None:
    """Make ``cam`` the one free-running camera besides the monitor, at its
    full throughput limit, as pgs-scan's swap leaves the camera on screen."""
    if cam is rig.monitor:
        ensure_free(cam, rig)
    else:
        rig.swap(cam)


def baseline(cam: Cam, rig: Rig) -> dict:
    """The camera on screen, free-running: calibrated, with a base reading."""
    on_screen(cam, rig)
    if cam.chosen is None:
        cam.chosen = rig.choose_exposure(cam)
    if not cam.black:
        cam.calibrate([cam.chosen / 2, cam.chosen])
    cam.set_exposure(cam.chosen)
    return cam.reading("free", monitor=rig.monitor)


def check_nodes(rig: Rig) -> None:
    for cam in rig.cams:
        snap = {}
        for name in sorted(cam.kinds):
            if not name.startswith(FAMILIES + GEOMETRY):
                continue
            snap[name] = {
                "value": cam.read(name),
                "range": cam.range(name),
                "readable": cam.conn.is_readable(name),
                "writable": cam.conn.is_writable(name),
                "kind": cam.kinds[name],
            }
        rig.log.write("nodes", camera=cam.name, info=str(cam.camera.info), nodes=snap)
        rig.log.say(f"{cam}: {len(snap)} nodes logged")


def check_a(rig: Rig) -> None:
    """States a, b and c at several exposures on the target."""
    cam, mon = rig.target, rig.monitor
    base = baseline(cam, rig)
    exposures = rig.args.exposures or [
        round(cam.chosen * f, 4) for f in (0.25, 0.5, 0.75, 1.0)
    ]
    first = exposures[len(exposures) // 2]
    results: dict[str, list] = {}

    def sweep(state, modes):
        for e in exposures:
            cam.set_exposure(e)
            for mode in modes:
                r = cam.reading(mode, monitor=mon)
                r["snapshot"] = cam.watched()
                results.setdefault(f"{state}/{mode}", []).append((e, r))
                rig.log.write("reading", state=state, mode=mode, exposure=e, reading=r)

    sweep("a", ["free"])
    cam.set("trigger", "Software")
    sweep("c", ["trigger", "fires"])
    # State b: back on screen, then idle after a swap, at one exposure first,
    # since an exposure write might itself change the state.
    on_screen(cam, rig)
    cam.set_exposure(first)
    other = next(c for c in rig.others(rig.monitor, cam))
    rig.swap(other)
    for mode in ("fires", "trigger"):
        r = cam.reading(mode, monitor=mon)
        r["snapshot"] = cam.snapshot()
        results.setdefault(f"b-first/{mode}", []).append((first, r))
        rig.log.write("reading", state="b-first", mode=mode, exposure=first, reading=r)
    sweep("b", ["fires", "trigger"])
    cam.set_exposure(first)
    for mode in ("fires",):
        r = cam.reading(mode, monitor=mon)
        results.setdefault("b-last/fires", []).append((first, r))
        rig.log.write("reading", state="b-last", mode=mode, exposure=first, reading=r)

    rig.log.say(f"\n(a) {cam}, exposures {[e * 1e3 for e in exposures]} ms")
    rig.log.say("state/mode        slope DN/ms  intercept  rms   x state a  levels")
    a_fit = None
    for key, rows in results.items():
        f = fit([(e, r["bright"]) for e, r in rows])
        a_fit = a_fit or f
        levels = " ".join(f"{cam.signal(r):.0f}" for _, r in rows)
        rig.log.say(
            f"{key:17} {f['slope'] / 1e3:10.1f} {f['intercept']:10.0f} {f['rms']:5.1f}"
            f" {f['slope'] / a_fit['slope']:9.3f}  {levels}"
        )
        rig.log.write("fit", key=key, fit=f)
    top = exposures[-1]
    a_rows = dict(results["a/free"])[top]["rows"]
    for key in ("b/fires", "c/trigger"):
        rows = dict(results.get(key, [])).get(top)
        if rows is None:
            continue
        black = cam.black["whole"]
        profile = [
            (r - black) / (a - black) for r, a in zip(rows["rows"], a_rows, strict=True)
        ]
        rig.log.say(
            f"row profile {key}/a at {top * 1e3:.1f} ms: top {profile[0]:.3f}, "
            f"middle {profile[len(profile) // 2]:.3f}, bottom {profile[-1]:.3f}"
        )
        rig.log.write("profile", key=key, exposure=top, ratio=profile)
    rig.log.write("base", reading=base)


B_VARIANTS = (
    "full",
    "preview",
    "preview-zoom",
    "five",
    "sequential",
    "no-caps",
    "caps-first",
    "restart",
    "alone",
    "format",
)


def check_b(rig: Rig) -> None:
    """Replay pgs-scan's preview swap with the target going idle, dropping
    one step at a time, then vary the throughput limit in a bright state."""
    cam, mon = rig.target, rig.monitor
    other = next(c for c in rig.others(rig.monitor, cam))
    rig.log.say(f"\n(b) {cam} goes idle as {other} comes on screen")
    rig.log.say(
        "variant       fires  trigger  fires after 2 s idle  (x free on screen)"
    )
    bright = None
    for variant in rig.args.variants or B_VARIANTS:
        base = baseline(cam, rig)
        if variant == "five":
            # Every camera swaps, the monitor too, so none watches the light.
            base = cam.reading("free")
            steps = rig.swap(other, "full", cams=rig.cams)
            mon = None
        else:
            steps = rig.swap(other, variant)
        r = {m: cam.reading(m, monitor=mon) for m in ("fires", "trigger")}
        time.sleep(2.0)
        r["idle"] = cam.reading("fires", n=1, monitor=mon)
        if variant == "five":
            mon = rig.monitor
            ensure_free(mon, rig, IDLE_MBPS)
        snap = cam.snapshot()
        ratios = {m: ratio(cam, x, base) for m, x in r.items()}
        rig.log.write(
            "variant",
            variant=variant,
            base=base,
            readings=r,
            ratios=ratios,
            steps=steps,
            snapshot=snap,
        )
        rig.log.say(
            f"{variant:12} {ratios['fires']:6.3f} {ratios['trigger']:8.3f} "
            f"{ratios['idle']:21.3f}"
        )
        if bright is None and ratios["fires"] > 1.3:
            bright = variant
            for limit in (60, 80, 120, 190):
                cam.cap(limit)
                x = cam.reading("fires", monitor=mon)
                q = ratio(cam, x, base)
                rig.log.write(
                    "bright-limit",
                    limit=limit,
                    reading=x,
                    ratio=q,
                    snapshot=cam.watched(),
                )
                rig.log.say(f"  {variant}, limit {limit} MB/s live: {q:.3f}")
            restarted = cam.restart()
            x = cam.reading("fires", monitor=mon)
            q = ratio(cam, x, base)
            rig.log.write("bright-restart", reading=x, ratio=q, seconds=restarted)
            rig.log.say(f"  {variant}, after a restart: {q:.3f}")
    if bright is None:
        rig.log.say("no variant left the target bright")


RATE_MODES = ("auto", "fixed", "disabled")


def set_rate_mode(cam: Cam, mode: str, rate: float = 10.0) -> dict:
    done = {}
    if not cam.conn.has("AcquisitionFrameRateAuto"):
        return {"note": "no AcquisitionFrameRateAuto"}
    enabled = next(
        (
            n
            for n in ("AcquisitionFrameRateEnabled", "AcquisitionFrameRateEnable")
            if cam.conn.has(n)
        ),
        None,
    )
    if mode == "auto":
        done["auto"] = cam.write("AcquisitionFrameRateAuto", "Continuous")
        if enabled:
            done["enabled"] = cam.write(enabled, True)
    else:
        done["auto"] = cam.write("AcquisitionFrameRateAuto", "Off")
        if enabled:
            done["enabled"] = cam.write(enabled, mode == "fixed")
        if mode == "fixed":
            done["rate"] = cam.write("AcquisitionFrameRate", rate)
    return done


def try_exposure(cam: Cam, seconds: float, mode: str, mon: Cam) -> dict:
    """Write an exposure straight to the node, bypassing the library's range
    check, and see what the camera keeps, by node and by signal."""
    node = cam.camera._exposure_node
    out = {"asked": seconds, "range_before": cam.range(node)}
    try:
        cam.conn.set_float(node, seconds * 1e6)
        out["write"] = "ok"
    except DeviceError as exc:
        out["write"] = f"refused: {exc}"
    out["kept"] = cam.conn.get_float(node) / 1e6
    cam.exposure = seconds
    r = cam.reading(mode, n=2, monitor=mon)
    out["implied"], out["implied_from"] = cam.implied_exposure(r)
    out["period_s"] = r.get("period_s")
    out["reading"] = r
    return out


def check_c(rig: Rig) -> None:
    """The exposure ceiling in each trigger and rate mode and throughput limit,
    whether ranges are stale until a restart, and which writes move what."""
    cam, mon = rig.target, rig.monitor
    baseline(cam, rig)
    rig.log.say(f"\n(c) {cam}: exposure ceiling by state (ms; 'restart' = after one)")
    rig.log.say(
        "trigger  rate      limit  max now  max restart  rate Hz  "
        "kept@max implied   kept@40 implied  period ms"
    )
    for trigger in ("Off", "Software"):
        for rate_mode in RATE_MODES:
            for limit in (None, IDLE_MBPS):
                ensure_free(cam, rig)
                set_rate_mode(cam, "auto")
                cam.set_exposure(cam.chosen)
                if trigger != "Off":
                    cam.set("trigger", trigger)
                done = set_rate_mode(cam, rate_mode)
                cam.cap(limit)
                live = cam.watched()
                cam.restart()
                restarted = cam.watched()
                shoot = "free" if trigger == "Off" else "fires"
                high = restarted["ExposureTime.range"][1] / 1e6
                # Without a rate the range runs to 32 s; test a frame's worth.
                at_max = try_exposure(cam, min(high, MAX_TESTED_S), shoot, mon)
                at_long = try_exposure(cam, LONG_S, shoot, mon)
                rig.log.write(
                    "ceiling",
                    trigger=trigger,
                    rate_mode=rate_mode,
                    limit=limit,
                    writes=done,
                    live=live,
                    restarted=restarted,
                    at_max=at_max,
                    at_long=at_long,
                )
                rig.log.say(
                    f"{trigger:8} {rate_mode:9} {limit or 'max':>5}  "
                    f"{live['ExposureTime.range'][1] / 1e3:7.2f}  "
                    f"{high * 1e3:11.2f}  {restarted.get('AcquisitionFrameRate') or 0:7.2f}  "
                    f"{at_max['kept'] * 1e3:8.2f} {at_max['implied'] * 1e3:7.2f}  "
                    f"{at_long['kept'] * 1e3:8.2f} {at_long['implied'] * 1e3:7.2f}  "
                    f"{(at_max['period_s'] or math.nan) * 1e3:9.1f}"
                )
    ensure_free(cam, rig)
    set_rate_mode(cam, "auto")
    cam.set_exposure(cam.chosen)
    write_effects(rig, cam)


def write_effects(rig: Rig, cam: Cam) -> None:
    """For each write, what moved straight after it and after a restart."""
    sensor_h = cam.read("HeightMax") or cam.read("Height")
    other = "Mono8" if cam.format != "Mono8" else "Mono16"

    def rate_off():
        return cam.write("AcquisitionFrameRateAuto", "Off")

    writes = [
        # (label, setup, write)
        ("PixelFormat " + other, None, lambda: cam.set("pixel_format", other)),
        ("DeviceLinkThroughputLimit 80", None, lambda: cam.cap(IDLE_MBPS)),
        ("Height half", None, lambda: cam.write("Height", sensor_h // 2)),
        ("DecimationVertical 2", None, lambda: cam.write("DecimationVertical", 2)),
        ("trigger Software", None, lambda: cam.set("trigger", "Software")),
        ("AcquisitionFrameRateAuto Off", None, rate_off),
        (
            "AcquisitionFrameRate 10",
            rate_off,
            lambda: cam.write("AcquisitionFrameRate", 10.0),
        ),
        (
            "AcquisitionFrameRateEnabled false",
            rate_off,
            lambda: cam.write("AcquisitionFrameRateEnabled", False),
        ),
        ("ExposureTime 40 ms", None, lambda: cam.write("ExposureTime", LONG_S * 1e6)),
        (
            "ExposureTime 40 ms, rate off",
            rate_off,
            lambda: cam.write("ExposureTime", LONG_S * 1e6),
        ),
        ("ExposureTime 2 ms", None, lambda: cam.write("ExposureTime", 2000.0)),
    ]
    rig.log.say(f"\n(c) {cam}: what each write moves (now / after a restart)")
    for label, setup, apply in writes:
        reset_capture_state(rig, cam)
        if setup is not None:
            setup()
        before = cam.watched()
        try:
            how = apply()
        except (DeviceError, ValueError) as exc:
            how = f"refused: {exc}"
        now = cam.watched()
        cam.restart()
        later = cam.watched()
        rig.log.write(
            "write-effect",
            write=label,
            how=how,
            before=before,
            now=now,
            later=later,
        )
        rig.log.say(f"{label} ({how or 'set'}):")
        rig.log.say(f"    now: {fmt_diff(diff(before, now))}")
        rig.log.say(f"    after restart: {fmt_diff(diff(now, later))}")
    reset_capture_state(rig, cam)


def reset_capture_state(rig: Rig, cam: Cam) -> None:
    ensure_free(cam, rig)
    if cam.read("PixelFormat") != cam.format:
        cam.set("pixel_format", cam.format)
    if cam.conn.has("DecimationVertical") and cam.read("DecimationVertical") != 1:
        cam.write("DecimationVertical", 1)
    full = cam.range("Height")
    if full and cam.read("Height") != full[1]:
        cam.write("OffsetY", 0)
        cam.write("Height", full[1])
    set_rate_mode(cam, "auto")
    cam.cap(None)
    cam.set_exposure(cam.chosen)


def diff(before: dict, after: dict) -> dict:
    return {k: (before.get(k), v) for k, v in after.items() if before.get(k) != v}


def fmt_diff(moved: dict) -> str:
    def short(v):
        if isinstance(v, float):
            return f"{v:.4g}"
        if isinstance(v, list):
            return "[" + ", ".join(short(x) for x in v[:2]) + "]"
        return str(v)

    return (
        "; ".join(f"{k} {short(a)} -> {short(b)}" for k, (a, b) in moved.items()) or "-"
    )


def check_d(rig: Rig) -> None:
    """A long exposure through ROI and decimation changes, in each rate mode:
    is it kept, by node and by signal, and how fast do frames come?"""
    cam, mon = rig.target, rig.monitor
    baseline(cam, rig)
    reset_capture_state(rig, cam)
    long = rig.args.long
    full_h = cam.range("Height")[1]
    row = cam.masks.centroid_row()
    h_inc = cam.range("Height")[2]
    y_inc = cam.range("OffsetY")[2] if cam.range("OffsetY") else 1

    def roi(fraction):
        h = max(int(full_h * fraction) // h_inc * h_inc, h_inc)
        y = int(min(max(row - h / 2, 0), full_h - h)) // y_inc * y_inc
        return y, h

    geometries = [("half", 1, roi(0.5)), ("tenth", 1, roi(0.1)), ("dec2", 2, None)]
    if (cam.range("DecimationVertical") or [1, 1])[1] >= 4:
        geometries.append(("dec4", 4, None))
    rig.log.say(f"\n(d) {cam}: {long * 1e3:.0f} ms asked, through geometry changes")
    rig.log.say(
        "rate mode  geometry  exposure node    max   rate Hz  signal vs whole  "
        "implied ms  period ms"
    )

    def whole_state(rate_mode):
        """Full geometry with the long exposure, in a rate mode."""
        reset_capture_state(rig, cam)
        if rate_mode == "disabled":
            set_rate_mode(cam, "disabled")
        elif (
            rate_mode in ("held", "fitted")
            and long > cam.range("ExposureTime")[1] / 1e6
        ):
            set_rate_mode(cam, "fixed", min(1 / (long + 0.002), 19.0))
        how = cam.write("ExposureTime", long * 1e6)
        cam.exposure = long
        if rate_mode == "held":
            set_rate_mode(cam, "fixed", cam.read("AcquisitionFrameRate"))
        return how

    for rate_mode in ("auto", "held", "fitted", "disabled"):
        how = whole_state(rate_mode)
        whole = cam.reading("free", n=3, monitor=mon)
        whole_px = np.mean([luminance(f.pixels) for f in cam.shoot("free", 3)], axis=0)
        implied_whole, _ = cam.implied_exposure(whole)
        rig.log.write(
            "geometry-whole",
            rate_mode=rate_mode,
            write=how,
            reading=whole,
            implied=implied_whole,
            snapshot=cam.watched(),
        )
        rig.log.say(
            f"{rate_mode:10} whole    {cam.read('ExposureTime') / 1e3:15.2f} "
            f"{cam.range('ExposureTime')[1] / 1e3:6.2f}  "
            f"{cam.read('AcquisitionFrameRate') or 0:7.2f}  {'':15}  "
            f"{implied_whole * 1e3:10.2f}  {(whole.get('period_s') or math.nan) * 1e3:9.1f}"
        )
        for name, dec, window in geometries:
            with cam.paused():
                if dec > 1:
                    cam.conn.set_int("DecimationVertical", dec)
                else:
                    cam.conn.set_int("Height", window[1])
                    cam.conn.set_int("OffsetY", window[0])
            node_now = cam.conn.get_float("ExposureTime") / 1e6
            if rate_mode == "fitted":
                high = cam.range("AcquisitionFrameRate")[1]
                set_rate_mode(cam, "fixed", min(high, 1 / (long + 0.0005)))
                if cam.conn.get_float("ExposureTime") / 1e6 < long * 0.99:
                    cam.write("ExposureTime", long * 1e6)
            snap = cam.watched()
            frames = cam.shoot("free", 3)
            px = np.mean([luminance(f.pixels) for f in frames], axis=0)
            if dec > 1:
                ref = whole_px[::dec, ::dec]
            else:
                ref = whole_px[window[0] : window[0] + window[1]]
            h, w = min(px.shape[0], ref.shape[0]), min(px.shape[1], ref.shape[1])
            px, ref = px[:h, :w], ref[:h, :w]
            black = cam.black["whole"]
            ok = ref < frames[0].metadata["full_scale"] * 0.95
            q = float((px[ok].mean() - black) / (ref[ok].mean() - black))
            meta = meter(frames, None)
            rig.log.write(
                "geometry",
                rate_mode=rate_mode,
                geometry=name,
                node_after=node_now,
                snapshot=snap,
                signal_ratio=q,
                period_s=meta.get("period_s"),
                implied=q * implied_whole,
            )
            rig.log.say(
                f"{rate_mode:10} {name:8} {node_now * 1e3:6.2f} -> "
                f"{snap['ExposureTime'] / 1e3:6.2f} {snap['ExposureTime.range'][1] / 1e3:6.2f}"
                f"  {snap.get('AcquisitionFrameRate') or 0:7.2f}  {q:15.3f}  "
                f"{q * implied_whole * 1e3:10.2f}  "
                f"{(meta.get('period_s') or math.nan) * 1e3:9.1f}"
            )
            with cam.paused():
                cam.conn.set_int("DecimationVertical", 1)
                cam.conn.set_int("OffsetY", 0)
                cam.conn.set_int("Height", full_h)
            whole_state(rate_mode)
    reset_capture_state(rig, cam)
    library_preview(rig, cam, long)


def library_preview(rig: Rig, cam: Cam, long: float) -> None:
    """Today's preview code at a long exposure, as found (rate on automatic)."""
    set_rate_mode(cam, "auto")
    ceiling = cam.range("ExposureTime")[1] / 1e6
    exposure = min(long, ceiling)
    cam.set_exposure(exposure)
    whole_px = np.mean([luminance(f.pixels) for f in cam.shoot("free", 2)], axis=0)
    black = cam.black["whole"]
    for label, region, size in (
        ("half", PreviewRegion(0.25, 0.25, 0.5, 0.5), None),
        ("tenth", PreviewRegion(0.45, 0.45, 0.1, 0.1), None),
        ("small", None, 600),
    ):
        geometry = cam.camera.start_preview(region, size)
        snap = cam.watched()
        frames = [cam.camera.preview_frame() for _ in range(3)]
        cam.camera.stop_preview()
        px = np.mean([luminance(f.pixels) for f in frames], axis=0)
        g = geometry.region
        h, w = whole_px.shape
        ref = whole_px[
            int(g.y * h) : int((g.y + g.height) * h),
            int(g.x * w) : int((g.x + g.width) * w),
        ]
        q = float((px.mean() - black) / (ref.mean() - black))
        rig.log.write(
            "library-preview",
            region=label,
            geometry=str(geometry),
            snapshot=snap,
            signal_ratio=q,
        )
        rig.log.say(
            f"library preview {label}: {geometry.width}x{geometry.height}, exposure "
            f"{snap['ExposureTime'] / 1e3:.2f} ms, rate "
            f"{snap.get('AcquisitionFrameRate') or 0:.2f}, signal vs whole {q:.3f}"
        )


class Stopwatch:
    """Milliseconds between calls, by label."""

    def __init__(self) -> None:
        self.laps: dict[str, float] = {}
        self._t = time.perf_counter()

    def __call__(self, label: str) -> None:
        now = time.perf_counter()
        self.laps[label] = (now - self._t) * 1e3
        self._t = now


def check_e(rig: Rig) -> None:
    """How long a trigger switch takes, and each step of it."""
    cam = rig.target
    baseline(cam, rig)
    conn = cam.conn
    rig.log.say(f"\n(e) {cam}: trigger switch steps (ms)")
    for _ in range(3):
        exposure = cam.camera._drain_exposure()
        with cam.camera._lock:
            step = Stopwatch()
            conn.stop_acquisition(exposure)
            step("stop")
            conn.set_enum("TriggerMode", "Off")
            step("TriggerMode Off")
            conn.set_enum("TriggerSource", "Software")
            step("TriggerSource Software")
            conn.set_enum("TriggerMode", "On")
            step("TriggerMode On")
            conn.start_acquisition(exposure)
            step("start")
            cam.camera._software_trigger = True
            cam.camera._prime_trigger()
            step("prime")
        back = cam.set("trigger", "Off") * 1e3
        to = cam.set("trigger", "Software") * 1e3
        back2 = cam.set("trigger", "Off") * 1e3
        steps = step.laps
        rig.log.write("switch-steps", steps=steps, to_off=back, to_software=to)
        rig.log.say(
            "  ".join(f"{k} {v:.0f}" for k, v in steps.items())
            + f"  | set_setting Software {to:.0f}, Off {back:.0f} / {back2:.0f}"
        )
    cams = rig.others(rig.monitor)
    # All four free-running at once must still fit the link.
    cam.cap(IDLE_MBPS)
    for mode in ("Software", "Off", "Software", "Off"):
        times = rig.set_triggers({c: mode for c in cams})
        rig.log.write("switch-concurrent", mode=mode, seconds=times)
        rig.log.say(
            f"concurrent to {mode}: total {times.get('total', 0) * 1e3:.0f} ms; "
            + ", ".join(f"{k} {v * 1e3:.0f}" for k, v in times.items() if k != "total")
        )
    for c in cams:
        if c is not cam:
            c.set("trigger", "Software")
    cam.cap(None)


CROSS_STEPS = (
    ("a1", "Off", "free"),
    ("c-fires", "Software", "fires"),
    ("c-trigger", "Software", "trigger"),
    ("a2", "Off", "free"),
    ("c2-trigger", "Software", "trigger"),
    ("a3", "Off", "free"),
)


def check_cross(rig: Rig) -> None:
    """One exposure in each capture mode and after switches, on each camera."""
    rig.log.say(
        "\ncross-mode: each state against the median free-running one "
        "(black-subtracted, monitor-corrected; * frames spread over 1 %)"
    )
    cells = [s for s, _, _ in CROSS_STEPS] + ["b-fires", "b-trigger"]
    rig.log.say("camera     " + " ".join(f"{s:>10}" for s in cells))
    for cam in list(rig.cams):
        mon = rig.monitor
        if cam is rig.monitor:
            # The target stands in as monitor, and nothing else is on screen.
            mon = rig.target
            rig.set_triggers({c: "Software" for c in rig.others(rig.monitor)})
            ensure_free(mon, rig, IDLE_MBPS)
        base = None
        ratios = {}
        flags = {}
        for state, trigger, mode in CROSS_STEPS:
            if state == "a1":
                base = baseline(cam, rig)
                base["monitor"] = mon.monitor_level()
                r = base
            else:
                if cam.trigger_mode() != trigger:
                    cam.set("trigger", trigger)
                r = cam.reading(mode, monitor=mon)
            ratios[state] = ratio(cam, r, base)
            flags[state] = spread(r) > SPREAD_FLAG
            rig.log.write(
                "cross", camera=cam.name, state=state, reading=r, ratio=ratios[state]
            )
        if cam is not rig.monitor:
            other = next(c for c in rig.others(rig.monitor, cam))
            on_screen(cam, rig)
            cam.set_exposure(cam.chosen)
            rig.swap(other)
            for mode in ("fires", "trigger"):
                r = cam.reading(mode, monitor=mon)
                ratios[f"b-{mode}"] = ratio(cam, r, base)
                flags[f"b-{mode}"] = spread(r) > SPREAD_FLAG
                rig.log.write(
                    "cross",
                    camera=cam.name,
                    state=f"b-{mode}",
                    reading=r,
                    ratio=ratios[f"b-{mode}"],
                    snapshot=cam.watched(),
                )
        else:
            cam.cap(IDLE_MBPS)
            mon.set("trigger", "Software")
        ref = float(np.median([ratios[s] for s in ("a1", "a2", "a3")]))
        cells = [s for s, _, _ in CROSS_STEPS] + ["b-fires", "b-trigger"]
        rig.log.say(
            f"{cam.name:10} "
            + " ".join(
                f"{ratios.get(s, math.nan) / ref:9.3f}{'*' if flags.get(s) else ' '}"
                for s in cells
            )
        )


def check_formats(rig: Rig) -> None:
    """One exposure in each pixel format, levels as fractions of full scale
    above black, free-running and triggered: does a format change the signal?"""
    cam, mon = rig.target, rig.monitor
    baseline(cam, rig)
    formats = [f for f in cam.conn.enum_entries("PixelFormat") if f in rig.args.formats]
    rig.log.say(f"\n(formats) {cam} at {cam.chosen * 1e3:.1f} ms")
    rig.log.say("format     mode     black   signal/full scale  x first")
    first = None
    for fmt in formats:
        for mode in ("free", "fires"):
            on_screen(cam, rig)
            cam.set("pixel_format", fmt)
            if mode == "fires":
                cam.set("trigger", "Software")
            cam.set_exposure(cam.chosen)
            levels = []
            for e in (cam.chosen / 2, cam.chosen):
                cam.set_exposure(e)
                frames = cam.shoot(mode, FRAMES)
                full_scale = frames[0].metadata["full_scale"]
                masks = Masks.choose(luminance(frames[0].pixels))
                r = meter(
                    frames, cam.masks if cam.masks.shape == masks.shape else masks
                )
                levels.append((e, r["bright"]))
            f = fit(levels)
            level = (levels[-1][1] - f["intercept"]) / (full_scale - f["intercept"])
            first = first or level
            rig.log.write(
                "format",
                format=fmt,
                mode=mode,
                fit=f,
                levels=levels,
                full_scale=full_scale,
                level=level,
                monitor=mon.monitor_level(),
            )
            rig.log.say(
                f"{fmt:10} {mode:6} {f['intercept']:7.1f}  {level:17.4f}  "
                f"{level / first:7.3f}"
            )
    on_screen(cam, rig)
    cam.set("pixel_format", cam.format)
    cam.set_exposure(cam.chosen)


# Throughput-limit writes and shots on an idle camera, from a restart at 80 MB/s:
# "w<MB/s>" writes live, "p<MB/s>" with acquisition paused, "max" is the maximum.
LIMIT_SEQUENCES = (
    "wmax shot",
    "wmax shot w80 wmax shot",
    "wmax shot w80 shot",
    "wmax w80 wmax shot",
    "wmax shot w80 wmax exp shot",
    "wmax shot w80 wmax restart shot",
    "wmax shot w80 shot wmax shot",
    "w120 shot w80 w120 shot",
    "wmax shot w80 w120 wmax shot",
    "wmax shot w80 wmax shot shot",
    "w80 shot wmax w80 shot",
    "wmax shot w120 w80 shot",
    "wmax shot p80 pmax shot",
    "wmax shot w80 pmax shot",
)


def check_limits(rig: Rig) -> None:
    """Which throughput-limit writes leave an idle camera's next triggered frame
    integrating longer than its exposure (pgs-scan's out-of-scan shot raises the
    limit before the shot and lowers it after)."""
    cam, mon = rig.target, rig.monitor
    baseline(cam, rig)
    cam.set("trigger", "Software")
    cam.cap(IDLE_MBPS)
    cam.restart()
    true = float(np.median([cam.signal(cam.reading("fires", n=1)) for _ in range(3)]))
    rig.log.say(f"\n(limits) {cam} at {cam.chosen * 1e3:.1f} ms, idle at 80 MB/s")

    def write(op: str) -> None:
        value = None if op[1:] == "max" else float(op[1:])
        if op[0] == "w":
            cam.cap(value)
        else:
            with cam.paused():
                cam.cap(value)

    for sequence in rig.args.sequences or LIMIT_SEQUENCES:
        cam.cap(IDLE_MBPS)
        cam.restart()
        cam.reading("fires", n=1)
        found = []
        for op in sequence.split():
            if op == "shot":
                r = cam.reading("fires", n=1, monitor=mon)
                found.append(cam.signal(r) / true)
                rig.log.write(
                    "limit-shot", sequence=sequence, reading=r, ratio=found[-1]
                )
            elif op == "exp":
                cam.set_exposure(cam.chosen)
            elif op == "restart":
                cam.restart()
            else:
                write(op)
        rig.log.say(f"{sequence:34} x true: {' '.join(f'{q:.2f}' for q in found)}")
    cam.cap(IDLE_MBPS)


CHECKS = {
    "limits": check_limits,
    "formats": check_formats,
    "nodes": check_nodes,
    "a": check_a,
    "b": check_b,
    "c": check_c,
    "d": check_d,
    "e": check_e,
    "cross": check_cross,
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
    parser.add_argument("--target", help="the camera the single-camera checks run on")
    parser.add_argument("--monitor", help="the free-running light monitor")
    parser.add_argument(
        "--target-mbps",
        type=float,
        help="the target's throughput limit in place of its maximum",
    )
    parser.add_argument("--pixel-format", default="Mono16")
    parser.add_argument("--exposure", type=float, help="seconds, instead of choosing")
    parser.add_argument(
        "--exposures",
        type=lambda s: [float(x) for x in s.split(",")],
        help="check a's exposures in seconds, comma-separated",
    )
    parser.add_argument(
        "--formats",
        nargs="*",
        default=["Mono8", "Mono16", "Mono12Packed", "RGB8"],
        help="pixel formats the formats check compares",
    )
    parser.add_argument(
        "--sequences", nargs="*", help="the limits check's sequences, each quoted"
    )
    parser.add_argument("--long", type=float, default=LONG_S, help="check d's exposure")
    parser.add_argument("--variants", nargs="*", choices=B_VARIANTS)
    parser.add_argument("--light", help="an XLC2's unit ID, held on for the run")
    parser.add_argument("--light-channel", default="white")
    parser.add_argument("--light-level", type=float, default=1.0)
    parser.add_argument("--out", type=Path, help="results folder")
    args = parser.parse_args()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    log = Log(args.out or HERE / "results" / f"{stamp}-{args.check.replace(',', '-')}")
    log.write("args", args=vars(args), argv=sys.argv)
    rig = Rig(args, log)
    checks = (
        ["nodes", "a", "b", "c", "d", "e", "formats", "limits", "cross"]
        if args.check == "all"
        else args.check.split(",")
    )
    unknown = [c for c in checks if c not in CHECKS]
    if unknown:
        parser.error(f"unknown checks {unknown}; choose from {', '.join(CHECKS)}, all")
    failed = False
    try:
        for name in checks:
            log.open(name)
            started = time.perf_counter()
            try:
                CHECKS[name](rig)
            except Exception as exc:  # noqa: BLE001 - keep going to the next check
                failed = True
                log.say(f"check {name} failed: {type(exc).__name__}: {exc}")
                log.write("error", traceback=traceback.format_exc())
            log.say(f"[{name}: {time.perf_counter() - started:.0f} s]")
    finally:
        log.open("restore")
        rig.close()
    log.say(f"results in {log.root}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
