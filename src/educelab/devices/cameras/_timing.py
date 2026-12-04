"""The GenICam core's timing: the exposure and frame rate the caller asked for,
held against what the camera does to them (docs/exposure.md).

The camera can cut an exposure silently when anything that sets its frame
period changes: the pixel format, the image size, the throughput limit, the
trigger. So after every such change the core asks `Timing.check` to fit the
frame rate to the exposure and read the exposure back. If the camera can't keep
it, the change is undone and refused.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Literal

from educelab.devices.errors import CommandRejected, DeviceError
from educelab.devices.settings import AUTO, Auto

if TYPE_CHECKING:
    from educelab.devices.cameras._genicam import GenICamCamera

logger = logging.getLogger(__name__)

# Models whose frame-rate behavior was verified on hardware, so they offer
# frame_rate (cm3-exposure_20261120 probe; spinnaker.md, ids-u3-36p0xcp.md).
RATE_MODELS = frozenset(
    {"Chameleon3 CM3-U3-50S5M", "Chameleon3 CM3-U3-31S4C", "U3-36PxXCP-M"}
)
# A camera re-rounds an exposure a little; keeping less than this is a cut.
KEPT = 0.99
_RATE = "AcquisitionFrameRate"
_RATE_AUTO = "AcquisitionFrameRateAuto"
# The CM3's name for SFNC's AcquisitionFrameRateEnable comes first.
_RATE_ENABLE_NODES = ("AcquisitionFrameRateEnabled", "AcquisitionFrameRateEnable")
# Fitting the rate takes at most this many tries; each measures the gap between
# the period and the longest exposure again, in case the rate moved it.
_FIT_TRIES = 3
# Room left so float error never puts the longest exposure a hair short.
_SLACK = 1e-6
# Room for an unmeasured readout gap when judging, with the rate off, whether
# the fastest rate allows an exposure.
_ENABLE_ROOM = 0.02
# Room for timestamp error when telling the frame in flight at an exposure
# write from the ones after it, in seconds.
_IN_FLIGHT_SLACK_S = 0.01

# How the camera's frame rate is set: "mode" for SFNC's automatic mode and an
# enable switch (the CM3s), "self_slowing" for a rate the camera lowers itself
# to fit the exposure (the IDS), or None where the driver leaves it alone.
Style = Literal["mode", "self_slowing"] | None


class Timing:
    """The requested exposure and frame rate of one open camera."""

    def __init__(self, camera: GenICamCamera, *, self_slowing: bool) -> None:
        self._camera = camera
        conn = camera._connection
        verified = camera._model in RATE_MODELS
        self._enabled_node = next(
            (n for n in _RATE_ENABLE_NODES if conn.has(n)), _RATE_ENABLE_NODES[0]
        )
        self.style: Style = None
        if self_slowing and conn.has(_RATE):
            self.style = "self_slowing"
        elif verified and conn.has(_RATE_AUTO) and conn.has(_RATE):
            # Elsewhere the rate is the camera's: what it does there is unknown.
            self.style = "mode"
        self.offers_rate = verified and self.style is not None
        # In the exposure node's unit; None while auto exposure has it.
        self.exposure: float | None = None
        self.verified: float | None = None
        self.frame_rate: float | Auto = AUTO
        # What the last check found the camera wouldn't keep, for messages.
        self.problem = ""
        # The longest exposure with the rate switched off, once learned.
        self._longest: float | None = None
        # The period less the longest exposure, last measured with a rate set.
        self._gap = 0.0
        self._range: tuple[float, float] | None = None
        # The last exposure write (host time) and the exposure frames had before
        # it, which the frame then in flight integrated.
        self._written: tuple[float, float] | None = None

    # --- Opening ------------------------------------------------------------------

    def open(self) -> None:
        """Hold the exposure as found, at the fastest rate it allows: `AUTO` is
        the library's choice, so nothing the camera was left in carries over."""
        self.frame_rate = AUTO
        self.exposure = self._manual_exposure()
        if not self.check():
            logger.warning(
                "%r: opened with exposure %s, which the camera won't keep",
                self._camera,
                self.exposure,
            )

    # --- What callers see --------------------------------------------------------

    def exposure_maximum(self, node_maximum: float) -> float:
        """The longest exposure a write may ask for now, in the node's unit."""
        mode_auto = self.style == "mode" and self.frame_rate is AUTO
        held = self.style == "self_slowing" and not isinstance(self.frame_rate, Auto)
        if not (mode_auto or held) or self.exposure is None or self._triggered():
            return node_maximum
        if isinstance(self.frame_rate, Auto):
            return max(node_maximum, self._longest or 0.0)
        return min(node_maximum, 1e6 / self.frame_rate - self._gap)

    def rate_range(self) -> tuple[float, float] | None:
        """``frame_rate``'s range: the rate node's, or the last one read while
        the camera hides the node (the CM3 under trigger)."""
        if self._readable(_RATE):
            camera = self._camera
            self._range = camera._call(
                f"read the limits of {_RATE}",
                lambda: camera._connection.float_range(_RATE),
            )
        return self._range

    def frame_exposure(self) -> float | None:
        """The exposure for a frame's metadata, in the node's unit: the one
        verified, or the camera's own choice under auto exposure."""
        if self.exposure is not None and self.verified is not None:
            return self.verified
        node = self._camera._exposure_node
        return None if node is None else self._camera._read_optional_float(node)

    def exposure_in_flight(self, end: float) -> float | None:
        """The exposure, in the node's unit, a free-running frame whose exposure
        ended at host time ``end`` may have had from before the last write: one
        ending before the write, or the first to end after it, the frame in
        flight then. None for any other frame."""
        if self._written is None:
            return None
        written_at, before = self._written
        if end > written_at + before / 1e6 + _IN_FLIGHT_SLACK_S:
            # Began after the write, so it never integrated the old exposure.
            self._written = None
            return None
        if end >= written_at:
            self._written = None
        return before

    def auto_reach(self) -> float | None:
        """The longest exposure auto exposure can choose times the throughput
        limit, in µs × bytes/s, while auto exposure runs with the rate off; None
        otherwise. On a CM3 it's the same at any limit (spinnaker.md, Settings)."""
        camera = self._camera
        if (
            self.style != "mode"
            or self.exposure is not None
            or not isinstance(self.frame_rate, Auto)
            or camera._exposure_node is None
            or self._triggered()
            or self._rate_enabled()
        ):
            return None
        limit = camera._read_limit()
        return None if limit is None else self._node_maximum() * limit

    def period(self) -> float:
        """Seconds from one frame to the next, or 0 if the camera doesn't say."""
        camera = self._camera
        for node in ("AcquisitionResultingFrameRate", _RATE):
            if not self._readable(node):
                continue
            try:
                rate = camera._read_float(node)
            except DeviceError as exc:
                logger.debug("%s", exc)
                continue
            if rate > 0:
                return 1.0 / rate
        return 0.0

    # --- Writes -----------------------------------------------------------------

    def write_exposure(self, exposure: float) -> None:
        """Write an exposure (in the node's unit) in five steps: work out the
        rate it needs, lower the rate to make room, write it, fit the rate to
        it, and read back what the camera kept.

        Raises:
            CommandRejected: The camera refused it or kept less; the exposure
                before is put back.
        """
        before, self.exposure = self.exposure, exposure
        try:
            self._deliver()
            self._write_node(exposure)
            kept = self.check()
        except DeviceError:
            self._restore_exposure(before)
            raise
        if not kept:
            problem = self.problem
            self._restore_exposure(before)
            raise CommandRejected(f"{self._camera!r}: the camera would {problem}")

    def write_frame_rate(self, rate: float | Auto) -> None:
        """Hold ``rate``, or the fastest the exposure allows for `AUTO`.

        Raises:
            CommandRejected: The camera can't hold it with the exposure set;
                the rate before is put back.
        """
        before, self.frame_rate = self.frame_rate, rate
        try:
            kept = self.check()
        except DeviceError:
            self.frame_rate = before
            raise
        if not kept:
            problem = self.problem
            self.frame_rate = before
            self.check()
            raise CommandRejected(
                f"{self._camera!r}: frame_rate {rate} would {problem}; left at {before}"
            )

    def check(self) -> bool:
        """Fit the frame rate to the exposure and read the exposure back,
        writing it again where the camera cut it but allows it.

        Returns:
            Whether the camera keeps the exposure and frame rate asked for.
        """
        manual = self._manual_exposure()
        if manual is None:
            self.exposure = self.verified = None
            delivered = self._deliver()
            self.problem = (
                "" if delivered else f"leave frame_rate {self.frame_rate} unheld"
            )
            return delivered
        if self.exposure is None:
            # Auto exposure was just switched off: keep what it left.
            self.exposure = manual
        delivered = self._deliver()
        kept = self._read_exposure()
        if not self._kept(kept, self.exposure) and self._kept(
            self._node_maximum(), self.exposure
        ):
            self._write_node(self.exposure)
            delivered = self._deliver()
            kept = self._read_exposure()
        self.verified = kept
        self.problem = ""
        if not self._kept(kept, self.exposure):
            self.problem = f"cut the exposure from {_us(self.exposure)} to {_us(kept)}"
        elif not delivered:
            self.problem = f"leave frame_rate {self.frame_rate} unheld"
        return not self.problem

    # --- The frame rate ---------------------------------------------------------

    def _deliver(self) -> bool:
        """Set the camera's rate to what was asked; False if it can't be held."""
        if self.style is None or self._triggered():
            return True
        try:
            if self.style == "self_slowing":
                return self._deliver_self_slowing()
            return self._deliver_mode()
        except DeviceError as exc:
            logger.warning("%r: frame rate not set: %s", self._camera, exc)
            return isinstance(self.frame_rate, Auto)

    def _deliver_self_slowing(self) -> bool:
        if not self._writable(_RATE):
            return True
        low, high = self._float_range(_RATE)
        if self.exposure is not None:
            # The camera needs this much past the exposure per frame (1.0 ms
            # on the IDS, 2026-11-24); a larger figure is the link's limit.
            gap = 1e6 / high - self._read_exposure()
            if gap > 0:
                self._gap = gap if self._gap == 0 else min(self._gap, gap)
        target = high if isinstance(self.frame_rate, Auto) else self.frame_rate
        if target > high * (1 + 1e-9) or target < low:
            return False
        if abs(self._camera._read_float(_RATE) - target) > 1e-9 * target:
            logger.debug("%r: %s to %g", self._camera, _RATE, target)
            self._set_float(_RATE, target)
        return True

    def _deliver_mode(self) -> bool:
        if isinstance(self.frame_rate, Auto) and self.exposure is None:
            # Auto exposure: the rate off, so the period follows the camera's
            # choice. Its automatic rate would cap it at a period, which a
            # decimated preview shortens (14 ms on a CM3, pgs-scan 2026-12-04).
            self._rate_off()
            return True
        if isinstance(self.frame_rate, Auto):
            assert self.exposure is not None
            self._learn_longest()
            return self._fit(self.exposure)
        self._rate_held()
        low, high = self._float_range(_RATE)
        if not low <= self.frame_rate <= high * (1 + 1e-9):
            return False
        self._set_float(_RATE, min(self.frame_rate, high))
        return True

    def _fit(self, exposure: float) -> bool:
        """The fastest rate that allows ``exposure``, or the rate switched off
        for one longer than the slowest rate allows. A rate already off stays
        off for one longer than the fastest rate allows.

        Never writes a rate faster than the one found, which would cut the
        exposure (the CM3 does, silently), and decides from the readout gap
        last measured before switching the rate back on.
        """
        low, high = self._float_range(_RATE)
        if self._rate_enabled():
            self._gap = self._measure_gap()
        elif exposure * (1 + _ENABLE_ROOM) + self._gap > 1e6 / high and self._kept(
            self._node_maximum(), exposure
        ):
            # Switched on, the rate would run at its fastest for a moment and
            # cut the exposure; off, the period already follows it.
            return True
        for _ in range(_FIT_TRIES):
            target = min(high, 1e6 / (exposure * (1 + _SLACK) + self._gap))
            if target < low:
                break
            self._rate_held()
            if abs(target - self._camera._read_float(_RATE)) > _SLACK * target:
                self._set_float(_RATE, target)
            if self._node_maximum() >= exposure:
                return True
            # The gap moved with the rate: measure it again there.
            self._gap = self._measure_gap()
        if not self._readable(self._enabled_node):
            return False
        self._rate_off()
        return self._kept(self._node_maximum(), exposure)

    def _rate_automatic(self) -> None:
        """The camera's own automatic rate."""
        self._enable(True)
        if self._camera._read_enum(_RATE_AUTO) != "Continuous":
            self._camera._set_enum(_RATE_AUTO, "Continuous")

    def _rate_held(self) -> None:
        """A rate the driver writes: switched on, automatic mode Off. The
        automatic mode is read-only while the rate is switched off."""
        self._enable(True)
        if self._camera._read_enum(_RATE_AUTO) != "Off":
            self._camera._set_enum(_RATE_AUTO, "Off")

    def _rate_off(self) -> None:
        """No rate: the period follows the exposure. Switched off from the
        automatic mode, since with the mode Off the CM3 keeps the held rate's
        exposure ceiling until a pixel format write (verified 2026-11-24)."""
        if self._rate_enabled():
            self._rate_automatic()
            self._enable(False)

    def _rate_enabled(self) -> bool:
        return not self._readable(self._enabled_node) or self._read_bool(
            self._enabled_node
        )

    def _measure_gap(self) -> float:
        """The period less the longest exposure, in µs: the readout gap."""
        rate = self._camera._read_float(_RATE)
        return max(1e6 / rate - self._node_maximum(), 0.0)

    def _learn_longest(self) -> None:
        """Learn, once, the longest exposure with the rate switched off, or at
        the slowest rate where it can't be."""
        if self._longest is not None:
            return
        camera = self._camera
        try:
            if self._readable(self._enabled_node):
                was = self._rate_enabled()
                self._rate_off()
                self._longest = self._node_maximum()
                if was:
                    self._rate_held()
            else:
                self._rate_held()
                low, _ = self._float_range(_RATE)
                rate = camera._read_float(_RATE)
                self._set_float(_RATE, low)
                self._longest = self._node_maximum()
                self._set_float(_RATE, rate)
        except DeviceError as exc:
            logger.warning("%r: longest exposure not learned: %s", camera, exc)

    def _enable(self, on: bool) -> None:
        if (
            self._writable(self._enabled_node)
            and self._read_bool(self._enabled_node) != on
        ):
            camera = self._camera
            camera._call(
                f"set {self._enabled_node} to {on}",
                lambda: camera._connection.set_bool(self._enabled_node, on),
            )

    def _kept(self, kept: float, wanted: float) -> bool:
        """Whether ``kept`` is ``wanted`` to the camera's rounding: within 1 %,
        or within its shortest exposure (the IDS keeps 0.1 ms as 95.1 µs)."""
        node = self._camera._exposure_node
        assert node is not None
        shortest = self._float_range(node)[0]
        return kept >= wanted * KEPT or wanted - kept <= shortest

    # --- Node access --------------------------------------------------------------

    def _triggered(self) -> bool:
        camera = self._camera
        return (
            self._readable("TriggerMode") and camera._read_enum("TriggerMode") == "On"
        )

    def _manual_exposure(self) -> float | None:
        node = self._camera._exposure_node
        if node is None or not (self._readable(node) and self._writable(node)):
            return None
        return self._camera._read_float(node)

    def _read_exposure(self) -> float:
        node = self._camera._exposure_node
        assert node is not None
        return self._camera._read_float(node)

    def _node_maximum(self) -> float:
        node = self._camera._exposure_node
        assert node is not None
        return self._float_range(node)[1]

    def _write_node(self, exposure: float) -> None:
        node, camera = self._camera._exposure_node, self._camera
        assert node is not None
        low, high = self._float_range(node)
        # Clamp, so a limit that went through the unit conversion still fits;
        # a longer request is then caught by the read-back.
        native = min(max(exposure, low), high)
        if self.verified is not None:
            from educelab.devices.cameras._genicam import host_time  # circular

            self._written = (host_time(), self.verified)
        camera._call(
            f"set {node}",
            lambda: camera._connection.set_float(node, native),
            kind=CommandRejected,
        )

    def _restore_exposure(self, before: float | None) -> None:
        self.exposure = before
        if before is None:
            return
        try:
            self._deliver()
            self._write_node(before)
            self.check()
        except DeviceError as exc:
            logger.warning("%r: exposure not put back: %s", self._camera, exc)

    def _readable(self, node: str) -> bool:
        return self._camera._connection.is_readable(node)

    def _writable(self, node: str) -> bool:
        return self._camera._connection.is_writable(node)

    def _read_bool(self, node: str) -> bool:
        camera = self._camera
        return camera._call(f"read {node}", lambda: camera._connection.get_bool(node))

    def _float_range(self, node: str) -> tuple[float, float]:
        camera = self._camera
        return camera._call(
            f"read the limits of {node}",
            lambda: camera._connection.float_range(node),
        )

    def _set_float(self, node: str, value: float) -> None:
        camera = self._camera
        camera._call(
            f"set {node} to {value:g}",
            lambda: camera._connection.set_float(node, value),
        )


def _us(value: float | None) -> str:
    return "none" if value is None else f"{value / 1e6:.6g} s"
