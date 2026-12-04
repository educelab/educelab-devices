"""Timing profiles for `FakeCamera`, from the exposure-integrity probe
(conductor/tracks/_archive/cm3-exposure_20261120/plan.md, Probe results; spinnaker.md
and ids-u3-36p0xcp.md).

A profile sets the exposure's ceiling in each state and cuts a longer exposure
silently, as these cameras do. The fake's images are small, so a profile scales
the payload to the real sensor's.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

import numpy as np

from fakes.genicam import Access, Node, payload_size

if TYPE_CHECKING:
    from fakes.genicam import FakeCamera

__all__ = [
    "CM3_31S4C_TIMING",
    "CM3_50S5M_TIMING",
    "IDS_U3_36P_TIMING",
    "CM3Timing",
    "IDSTiming",
    "Timing",
]

MB = 1_000_000
LIMIT = "DeviceLinkThroughputLimit"
RATE = "AcquisitionFrameRate"
AUTO = "AcquisitionFrameRateAuto"
ENABLED = "AcquisitionFrameRateEnabled"


class Timing(Protocol):
    # Whether a throughput-limit round trip on the trigger brightens the next
    # frame, as on the CM3 (plan.md, The bright state).
    round_trip_fault: bool

    def nodes(self, camera: "FakeCamera") -> list[Node]:
        """Nodes the model adds, or replaces by name."""
        ...

    def retime(self, camera: "FakeCamera", written: str | None) -> None:
        """Bring the ranges up to date after a write (None: at open)."""
        ...


def _whole_frames(camera: "FakeCamera") -> float:
    """The payload in whole Mono8 frames of the fake's image."""
    width, height = camera.full_size
    return payload_size(camera) / (width * height)


def _triggered(camera: "FakeCamera") -> bool:
    return bool(camera.get("TriggerMode") == "On")


def _cut_exposure(camera: "FakeCamera", ceiling_us: float) -> None:
    exposure = camera.nodes[camera.exposure_node]
    exposure.maximum = ceiling_us
    exposure.value = min(exposure.value, ceiling_us)


@dataclass(frozen=True)
class CM3Timing:
    """A Chameleon3's timing, firmware 1.12.3.00.

    Free-running with the rate on automatic, the rate is the slower of the
    sensor's (``sensor_rate`` for the whole height, faster as rows are dropped)
    and the link's (the throughput limit over the payload). The exposure ceiling
    is the period less ``readout``. A fixed rate's period sets it the same way.
    Under a trigger it's 32 s, and so with the rate switched off, but only if
    it was switched off from the automatic mode, or a pixel format write came
    after: switched off with the mode ``Off``, the held rate's ceiling stays
    (verified 2026-11-24). The automatic mode is read-only while the rate is
    off. The rate nodes go away under trigger and come back as they were. A
    pixel format write resets the limit to the format's maximum.

    Under ``ExposureAuto`` the camera wants ``auto_exposure``, a dim room's,
    and gets as much of it as the ceiling allows. With the rate off, that
    ceiling is ``auto_reach`` times the line width over the limit, and a write
    to the image size or decimation sets the limit itself: to ``resize_limit``,
    or to its maximum (50S5M, 2026-12-04; within 2.5 %, and 5 % high at 512
    rows; the camera took a decimation write to 176.96 MB/s one day and to
    37.92 the next).

    Within 3 % of every ceiling the probe measured, except the 31S4C's RGB8 at
    80 MB/s (5 % short).
    """

    pixels: int  # the real sensor's
    sensor_rate: float  # Hz, whole frame
    link_max: float  # bytes/s, the limit's top where the sensor isn't slower
    readout: float = 200.0  # µs
    longest: float = 32_000_000.0  # µs
    auto_exposure: float = 1_000_000.0  # µs
    auto_reach: float = 3.921e13  # µs × bytes/s, whole width
    resize_limit: float | None = None  # bytes/s
    round_trip_fault: bool = True

    def nodes(self, camera: "FakeCamera") -> list[Node]:
        def free(access: Access) -> Callable[[], Access]:
            return lambda: "NA" if _triggered(camera) else access

        def rate_access() -> Access:
            if _triggered(camera):
                return "NA"
            manual = auto.value == "Off" and enabled.value
            return "RW" if manual else "RO"

        auto = Node(
            AUTO,
            "enum",
            "Continuous",
            entries=("Off", "Continuous"),
            access=lambda: "RO" if _triggered(camera) or not enabled.value else "RW",
            compute=lambda: "Off" if _triggered(camera) else auto.value,
        )
        enabled = Node(ENABLED, "bool", True, access=free("RW"))
        return [
            auto,
            enabled,
            Node(
                RATE,
                "float",
                self.sensor_rate,
                1.0,
                self.sensor_rate,
                access=rate_access,
            ),
            Node(
                "SensorShutterMode",
                "enum",
                "Rolling",
                entries=("Rolling", "Global"),
                access="RO",
                compute=lambda: "Global" if _triggered(camera) else "Rolling",
            ),
            Node(
                "AcquisitionResultingFrameRate",
                "float",
                access="RO",
                compute=lambda: self._resulting_rate(camera),
            ),
        ]

    def retime(self, camera: "FakeCamera", written: str | None) -> None:
        limit = camera.nodes[LIMIT]
        per_pixel = payload_size(camera) / (camera.width * camera.height)
        wanted = min(self.link_max, self.sensor_rate * per_pixel * self.pixels * 1.01)
        low, inc = int(limit.minimum or 0), limit.inc
        limit.maximum = low + (int(wanted) - low) // inc * inc
        off = not camera.nodes[ENABLED].value
        # With the rate off, the 50S5M takes a size write to the maximum.
        resized = off and (written or "").startswith(("Decimation", "Width", "Height"))
        if written in (None, "PixelFormat") or (resized and not self.resize_limit):
            limit.value = limit.maximum
        elif resized and self.resize_limit:
            limit.value = low + (int(self.resize_limit) - low) // inc * inc
        limit.value = min(limit.value, limit.maximum)
        if written == ENABLED:
            camera.timing_state["lifted"] = off and camera.nodes[AUTO].value != "Off"
        elif written == "PixelFormat" and off:
            camera.timing_state["lifted"] = True

        rate = camera.nodes[RATE]
        rate.maximum = self._fastest(camera)
        if camera.nodes[AUTO].value == "Continuous":
            rate.value = rate.maximum
        rate.value = min(rate.value, rate.maximum)
        period = self._period(camera)
        auto = camera.has("ExposureAuto") and camera.get("ExposureAuto") != "Off"
        if period is not None:
            ceiling = period - self.readout
        elif auto and not _triggered(camera):
            line = camera.width / camera.full_size[0]
            ceiling = min(self.longest, self.auto_reach * line / camera.get(LIMIT))
        else:
            ceiling = self.longest
        _cut_exposure(camera, ceiling)
        if auto:
            camera.nodes[camera.exposure_node].value = min(self.auto_exposure, ceiling)

    def _fastest(self, camera: "FakeCamera") -> float:
        rows = camera.height / camera.full_size[1]
        payload = _whole_frames(camera) * self.pixels
        return min(self.sensor_rate / rows, camera.get(LIMIT) / payload)

    def _period(self, camera: "FakeCamera") -> float | None:
        """The frame period in µs, or None if the exposure sets it."""
        if _triggered(camera):
            return None
        if not camera.nodes[ENABLED].value:
            if camera.timing_state.get("lifted"):
                return None
            return 1e6 / float(camera.nodes[RATE].value)
        if camera.nodes[AUTO].value == "Continuous":
            return 1e6 / self._fastest(camera)
        return 1e6 / float(camera.nodes[RATE].value)

    def _resulting_rate(self, camera: "FakeCamera") -> float:
        period = self._period(camera)
        if period is None:
            period = camera.get(camera.exposure_node) + self.readout
        return 1e6 / period


@dataclass(frozen=True)
class IDSTiming:
    """The IDS U3-36PxXCP-M's timing, firmware 3.90.27889, Mono8.

    There is no rate mode. The rate's maximum, for a whole frame, follows the
    throughput limit (``rate_tops``), and its minimum is ``slowest`` of that.
    Free-running, the longest exposure is a period at the minimum rate, up to
    1.999 s, and the rate's maximum at most one frame per exposure plus
    ``frame_gap`` (verified 2026-11-24). Under trigger it's ``trigger_longest``, the rate is read-only, and
    a longer exposure is cut silently. A long exposure lowers the rate and a
    shorter one leaves it (``ids_nodes``).

    Assumed: the exposure ceiling doesn't depend on the image size or format,
    and above 240 MB/s triggered, it stays at 240's.
    """

    # (MB/s, Hz) for a whole Mono8 frame; proportional to the limit below 162.
    rate_tops: tuple[tuple[float, float], ...] = (
        (0, 0),
        (162, 6.4),
        (240, 11.74),
        (300, 11.55),
    )
    slowest: float = 0.0605
    longest: float = 1_999_000.0  # µs
    # (MB/s, s), verified through raw Aravis and by signal on 2026-11-24.
    trigger_longest: tuple[tuple[float, float], ...] = (
        (108, 0.598),
        (162, 0.659),
        (240, 0.699),
    )
    # µs a frame takes past its exposure, where the exposure sets the rate.
    frame_gap: float = 1000.0
    limits: tuple[int, int] = (108 * MB, 300 * MB)  # in Mono8
    found: int = 162 * MB
    round_trip_fault: bool = False

    def nodes(self, camera: "FakeCamera") -> list[Node]:
        if not camera.ids_nodes:
            raise ValueError("the IDS profile needs ids_nodes")
        return []

    def retime(self, camera: "FakeCamera", written: str | None) -> None:
        limit = camera.nodes[LIMIT]
        if written is None:
            limit.minimum, limit.maximum = self.limits
            limit.value = self.found
        mbps = limit.value / MB
        whole = _interpolate(mbps, self.rate_tops)
        if _triggered(camera):
            ceiling = _interpolate(mbps, self.trigger_longest) * 1e6
        else:
            ceiling = min(self.longest, 1e6 / (self.slowest * whole))
        _cut_exposure(camera, ceiling)

        rate = camera.nodes[RATE]
        rate.minimum = self.slowest * whole
        fits = min(
            whole / _whole_frames(camera),
            1e6 / (camera.get(camera.exposure_node) + self.frame_gap),
        )
        rate.maximum = max(rate.minimum, fits)
        rate.value = min(max(rate.value, rate.minimum), rate.maximum)
        rate.access = "RO" if _triggered(camera) else "RW"


def _interpolate(x: float, points: tuple[tuple[float, float], ...]) -> float:
    xs, ys = zip(*points, strict=True)
    return float(np.interp(x, xs, ys))


# The probe's cameras (plan.md, Probe results, 2026-11-23). The 50S5M's link
# maximum is its Mono16 limit; the 31S4C's sits between Mono16's and RGB8's.
CM3_50S5M_TIMING = CM3Timing(pixels=2448 * 2048, sensor_rate=35.66, link_max=190.9 * MB)
CM3_31S4C_TIMING = CM3Timing(pixels=2048 * 1536, sensor_rate=36.6, link_max=196 * MB)
IDS_U3_36P_TIMING = IDSTiming()
