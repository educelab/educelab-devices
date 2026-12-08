"""Timing rules every GenICam driver follows: the exposure asked for is the
exposure integrated, or the write raises, in every capture mode and after any
history of mode switches (cm3-exposure_20261120).

A subclass provides ``timed``, an open camera looking at a still scene with
detail from dark to bright (`fakes.genicam.log_scene` on a fake). Signal is
compared between two frames on the pixels mid-scale in both, above a frame at
the shortest exposure, so it needs no calibration. On hardware the scene must
be dim enough that the longest exposure tried (up to `LONGEST_TRIED_S`) leaves
some pixels mid-scale.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, ClassVar

import numpy as np
import pytest

from educelab.devices.cameras import (
    AUTO,
    EXPOSURE_TIME,
    FRAME_RATE,
    GAIN,
    HEIGHT,
    PIXEL_FORMAT,
    THROUGHPUT_LIMIT,
    TRIGGER,
    WIDTH,
    Frame,
    GenICamCamera,
)
from educelab.devices.errors import CommandRejected

# Keeps hardware runs short: the CM3's 32 s ceiling under trigger isn't tried.
LONGEST_TRIED_S = 2.0
# How far apart two readings of one exposure may be (the spec's 3 %).
SIGNAL_TOLERANCE = 0.03
# How far an exposure four times as long may read from four times the signal.
# Sensors aren't quite linear: the IDS reads 3.77-3.86 at every level and
# exposure tried (2026-11-24). A cut shows as far more (0.66 s of 2 s reads 1.3).
LINEARITY_TOLERANCE = 0.07
# The highest level, as a fraction of full scale, signal ratios compare.
MID_SCALE_CEILING = 0.75
# Frames auto exposure gets to settle, and the first ones it may not have
# reacted in yet (6 sufficed on a CM3, 2026-12-04).
AUTO_SETTLE_FRAMES = 40
AUTO_WARMUP_FRAMES = 6


def manual(camera: GenICamCamera) -> None:
    """Turn auto exposure and gain off and the gain down, so the level holds
    between frames and a dim scene stays mid-scale (auto gain left a 31S4C at
    21.9 dB, 2026-11-24)."""
    settings = camera.settings()
    for name in ("ExposureAuto", "GainAuto"):
        if name in settings and not settings[name].read_only:
            camera.set_setting(name, "Off")
    gain = camera.settings().get(GAIN)
    if gain is not None and not gain.read_only and gain.minimum is not None:
        camera.set_setting(GAIN, gain.minimum)


def capture(camera: GenICamCamera, timeout: float | None = None) -> Frame:
    fresh = datetime.now(UTC) if camera.timestamp_source else None
    return camera.capture_frame(not_before=fresh, timeout=timeout)


def dark(camera: GenICamCamera) -> Frame:
    """A frame at the shortest exposure, as the black level: the CM3s sit 15
    counts up in Mono8 (2026-11-24), enough to pull 4x down to 3."""
    exposure = camera.setting(EXPOSURE_TIME)
    camera.set_setting(EXPOSURE_TIME, exposure.minimum)
    frame = capture(camera)
    camera.set_setting(EXPOSURE_TIME, exposure.value)
    return frame


def signal_ratio(reference: Frame, frame: Frame, black: Frame) -> float:
    """The frame's signal over the reference's, above the black level, on pixels
    mid-scale in both, each as a fraction of its own format's full scale."""

    def scaled(f: Frame) -> np.ndarray:
        return f.pixels.astype(float) / f.metadata["full_scale"]

    a, b, k = scaled(reference), scaled(frame), scaled(black)
    # The 31S4C compresses above about 80 % of full scale: 4x read 3.28-3.80 there,
    # 4.02-4.09 below (2026-12-08).
    lit = (np.minimum(a, b) - k > 0.02) & (np.maximum(a, b) < MID_SCALE_CEILING)
    assert lit.any(), "no pixel is mid-scale in both frames: dim the scene"
    return float((b - k)[lit].mean() / (a - k)[lit].mean())


def longest(camera: GenICamCamera) -> float:
    """The longest exposure the camera allows now, up to `LONGEST_TRIED_S`."""
    exposure = camera.setting(EXPOSURE_TIME)
    assert exposure.maximum is not None
    # A hair under: on the IDS the maximum moves with the rate it sets itself.
    return exposure.nearest(min(exposure.maximum * 0.9999, LONGEST_TRIED_S), "down")


def assert_integrates(camera: GenICamCamera, exposure: float) -> None:
    """``exposure`` is set, carried by frames, and integrated: a frame at it
    reads four times one at a quarter of it."""
    assert camera.setting(EXPOSURE_TIME).value == pytest.approx(exposure, rel=0.01)
    frame = capture(camera)
    assert frame.metadata[EXPOSURE_TIME] == pytest.approx(exposure, rel=0.01)
    black = dark(camera)
    camera.set_setting(
        EXPOSURE_TIME, camera.setting(EXPOSURE_TIME).nearest(exposure / 4)
    )
    quarter = float(camera.setting(EXPOSURE_TIME).value)  # type: ignore[arg-type]
    expected = exposure / quarter
    assert signal_ratio(capture(camera), frame, black) == pytest.approx(
        expected, rel=LINEARITY_TOLERANCE
    )
    camera.set_setting(EXPOSURE_TIME, exposure)


def settled(
    camera: GenICamCamera, grab: Callable[[], Any], start: float | None = None
) -> float:
    """The exposure auto exposure settles at, in seconds: three readings in a
    row within 1 %, counted after `AUTO_WARMUP_FRAMES` and, given ``start``,
    once auto exposure has left it. A CM3 takes a few frames to move, and
    readings before that agree (2026-12-04)."""
    seen: list[float] = []
    for n in range(1, AUTO_SETTLE_FRAMES + 1):
        grab()
        value = float(camera.setting(EXPOSURE_TIME).value)  # type: ignore[arg-type]
        waiting = start is not None and not seen and value <= start * 1.01
        if n <= AUTO_WARMUP_FRAMES or waiting:
            continue
        seen.append(value)
        last = seen[-3:]
        if len(last) == 3 and max(last) <= min(last) * 1.01:
            return value
    if not seen:
        raise AssertionError(
            f"auto exposure never left {start} s in {AUTO_SETTLE_FRAMES} frames: "
            "dim the scene"
        )
    raise AssertionError(
        f"auto exposure didn't settle in {AUTO_SETTLE_FRAMES} frames: {seen[-3:]}"
    )


def _other_formats(camera: GenICamCamera) -> list[tuple[str, Any]]:
    """Round the formats and back, so each goes to its neighbors both ways."""
    found = camera.settings().get(PIXEL_FORMAT)
    if found is None or found.read_only or not found.choices:
        return []
    start = list(found.choices).index(str(found.value))
    ring = list(found.choices)[start:] + list(found.choices)[:start]
    return [(PIXEL_FORMAT, f) for f in ring[1:] + ring[:1] + ring[::-1]]


def _other_trigger(camera: GenICamCamera) -> list[tuple[str, Any]]:
    found = camera.setting(TRIGGER)
    return [(TRIGGER, "Software" if found.value == "Off" else "Off")]


def _throughput_ends(camera: GenICamCamera) -> list[tuple[str, Any]]:
    found = camera.settings().get(THROUGHPUT_LIMIT)
    if found is None or found.read_only:
        return []
    return [(THROUGHPUT_LIMIT, v) for v in (found.minimum, found.maximum)]


# Writes that can move the exposure's ceiling (Probe results, (c)).
TIMING_WRITES: dict[str, Callable[[GenICamCamera], list[tuple[str, Any]]]] = {
    "pixel_format": _other_formats,
    "trigger": _other_trigger,
    "throughput_limit": _throughput_ends,
}


class GenICamTimingContract:
    """Timing rules for one GenICam driver, on a fake or on hardware."""

    # Tests that fail until the timing module is in, marked strictly expected so
    # a fix shows up. "name" marks every case; "name[a-b]" the cases whose
    # parameter ids include a and b.
    expected_failures: ClassVar[frozenset[str]] = frozenset()

    @pytest.fixture
    def timed(self) -> GenICamCamera:
        raise NotImplementedError("override timed")

    @pytest.fixture
    def offers_frame_rate(self, timed) -> bool:
        """Whether this camera's rate behavior is verified, so it offers
        ``frame_rate``: the CM3s and the IDS."""
        return timed.info.model in (
            "Chameleon3 CM3-U3-50S5M",
            "Chameleon3 CM3-U3-31S4C",
            "U3-36PxXCP-M",
        )

    @pytest.fixture(autouse=True)
    def _expected(self, request):
        node = request.node
        ids = set(node.callspec.id.split("-")) if hasattr(node, "callspec") else set()
        for entry in self.expected_failures:
            name, _, params = entry.rstrip("]").partition("[")
            if name == node.originalname and set(params.split("-")) - {""} <= ids:
                reason = "the timing module isn't in yet (cm3-exposure_20261120)"
                request.applymarker(pytest.mark.xfail(strict=True, reason=reason))
                return

    @staticmethod
    def frame_rates(camera: GenICamCamera) -> list[Callable[[], Any]]:
        """``frame_rate``'s values to try, each picked when it's set: `AUTO`
        and a slow held rate, or nothing to set (``...``) where the camera
        doesn't offer it. Slow, so a scene dim enough for 2 s still reads well
        above a count at the period's exposure."""
        if FRAME_RATE not in camera.settings():
            return [lambda: ...]

        def slow() -> float:
            found = camera.setting(FRAME_RATE)
            return found.nearest(max(found.minimum or 1.0, 1.0))

        return [lambda: AUTO, slow]

    def test_frame_rate_is_offered(self, timed, offers_frame_rate):
        assert (FRAME_RATE in timed.settings()) == offers_frame_rate

    @pytest.mark.parametrize("mode", ["Off", "Software"])
    def test_the_longest_exposure_allowed_is_integrated(self, timed, mode):
        manual(timed)
        timed.set_setting(TRIGGER, mode)
        for pick in self.frame_rates(timed):
            # Short first, so the rate picked isn't limited by the last pass.
            timed.set_setting(
                EXPOSURE_TIME, timed.setting(EXPOSURE_TIME).nearest(0.001)
            )
            if (rate := pick()) is not ...:
                timed.set_setting(FRAME_RATE, rate)
            exposure = longest(timed)
            timed.set_setting(EXPOSURE_TIME, exposure)
            assert_integrates(timed, exposure)

    @pytest.mark.parametrize("kind", list(TIMING_WRITES))
    def test_a_timing_write_keeps_the_exposure_or_raises(self, timed, kind):
        """From the longest exposure allowed, every write that can move the
        ceiling either keeps the exposure, or raises and changes nothing."""
        manual(timed)
        writes = TIMING_WRITES[kind](timed)
        if not writes:
            pytest.skip(f"no {kind} write to make")
        for name, value in writes:
            exposure = longest(timed)
            timed.set_setting(EXPOSURE_TIME, exposure)
            before = timed.setting(name).value
            try:
                timed.set_setting(name, value)
            except CommandRejected:
                assert timed.setting(name).value == before
            if name == THROUGHPUT_LIMIT:
                # A CM3 sends nothing for up to about 40 frame periods after its
                # limit is lowered (spinnaker.md, Hazards).
                capture(timed, timeout=50 * exposure + 60)
            assert_integrates(timed, exposure)
            if name != PIXEL_FORMAT:  # the formats come back round by themselves
                timed.set_setting(name, before)

    def test_signal_does_not_depend_on_mode_history(self, timed):
        manual(timed)
        # A whole number of mains flicker periods (8.3 ms and 10 ms), so room
        # light reads the same whatever the shutter (2026-11-24: 11 ms varied 4 %),
        # and long enough that a dim scene reads more than a few counts.
        exposure = timed.setting(EXPOSURE_TIME).nearest(0.25)
        timed.set_setting(EXPOSURE_TIME, exposure)
        timed.set_setting(TRIGGER, "Off")
        black = dark(timed)
        reference = capture(timed)
        limit = timed.settings().get(THROUGHPUT_LIMIT)

        def round_trip() -> None:
            # Down and back with no frame between: the CM3's bright state.
            if limit is None or limit.read_only:
                return
            assert limit.minimum is not None
            low = limit.nearest(max(limit.minimum, limit.value / 2))
            timed.set_setting(THROUGHPUT_LIMIT, low)
            timed.set_setting(THROUGHPUT_LIMIT, limit.value)

        steps: list[tuple[str, Callable[[], None]]] = [
            (
                "triggered by the capture",
                lambda: timed.set_setting(TRIGGER, "Software"),
            ),
            ("triggered by trigger()", timed.trigger),
            ("after a throughput round trip", round_trip),
            ("triggered again", lambda: None),
            ("free-running again", lambda: timed.set_setting(TRIGGER, "Off")),
            ("after a round trip, free-running", round_trip),
        ]
        readings = {}
        for label, step in steps:
            step()
            readings[label] = signal_ratio(reference, capture(timed), black)
        assert readings == pytest.approx(
            dict.fromkeys(readings, 1.0), rel=SIGNAL_TOLERANCE
        )

    def test_preview_leaves_auto_exposure_its_free_running_reach(self, timed):
        """A smaller, faster preview image doesn't cap the exposure auto
        exposure chooses below what it chooses free-running, and preview never
        runs the link above the limit set (pgs-scan, 2026-12-04: a decimated
        CM3 preview held it to 14.11 ms, then 109.28 ms at 177 MB/s)."""
        found = timed.settings().get("ExposureAuto")
        if found is None or found.read_only:
            pytest.skip("no ExposureAuto")
        if not timed.info.model.startswith("Chameleon3"):
            pytest.skip("promised on the CM3s only (exposure.md, Auto exposure)")
        manual(timed)
        timed.set_setting(TRIGGER, "Off")
        timed.set_setting(FRAME_RATE, AUTO)
        # From the shortest, so auto exposure has to move to settle.
        shortest = timed.setting(EXPOSURE_TIME).minimum
        assert shortest is not None
        timed.set_setting(EXPOSURE_TIME, shortest)
        timed.set_setting("ExposureAuto", "Continuous")
        free = settled(timed, lambda: capture(timed), start=shortest)
        limit = timed.settings().get(THROUGHPUT_LIMIT)
        size = max(int(timed.setting(WIDTH).value), int(timed.setting(HEIGHT).value))  # type: ignore[arg-type]
        timed.start_preview(min_size=size // 4)
        try:
            previewed = settled(timed, timed.preview_frame)
            if limit is not None and limit.value is not None:
                in_preview = timed.setting(THROUGHPUT_LIMIT).value
                assert in_preview <= limit.value  # type: ignore[operator]
        finally:
            timed.stop_preview()
        assert previewed >= free * (1 - SIGNAL_TOLERANCE)
