"""A fake GenICam camera, and an in-memory backend that reaches it.

`FakeCamera` simulates an SFNC camera independently of any library: its node
map, acquisition, software trigger, timestamp latch, and buffer pool. It
raises `FakeCameraError` with a `kind` that each library's fake translates
into that library's errors. `FakeBackend` puts it behind the seam in
`cameras._genicam` directly, so the shared core can be tested on its own.

Like ``fakes.pyspin``, it is strict where real cameras punish mistakes:
frames in trigger mode need a ``TriggerSoftware``, ``TriggerSource`` is
writable only while ``TriggerMode`` is off, ``PixelFormat`` only while
stopped, and once every buffer is held a grab times out. Released buffers'
pixels are overwritten, so arrays used without a copy show garbage.
"""

import math
import time
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

import numpy as np
import numpy.typing as npt

from educelab.devices.cameras import _genicam
from educelab.devices.cameras._genicam import BufferStatus
from educelab.devices.device import DeviceInfo
from educelab.devices.errors import DeviceBusy, DeviceError, DeviceTimeout

if TYPE_CHECKING:
    from fakes.timing import Timing

__all__ = [
    "PFNC",
    "SCENE",
    "FakeBackend",
    "FakeBuffer",
    "FakeCamera",
    "FakeCameraError",
    "FakeConnection",
    "FakeFrame",
    "FrameSpec",
    "Node",
    "cm3_31s4c",
    "cm3_50s5m",
    "frame_bytes",
    "frame_shape",
    "ids_u3_36p",
    "log_scene",
    "payload_size",
]

Kind = Literal["float", "int", "string", "enum", "command", "bool"]
Access = Literal["RW", "RO", "WO", "NA"]
ErrorKind = Literal["not_found", "access", "range", "timeout", "state", "busy"]

# The CM3's ChunkSelector entries (usb3-vision.md, Chunk data).
CHUNK_ENTRIES = (
    "Image",
    "CRC",
    "FrameCounter",
    "OffsetX",
    "OffsetY",
    "Width",
    "Height",
    "ExposureTime",
    "Gain",
    "BlackLevel",
    "PixelFormat",
    "Timestamp",
)

ENUMS = {
    "ExposureAuto": ("Off", "Once", "Continuous"),
    "GainAuto": ("Off", "Once", "Continuous"),
    "ExposureMode": ("Timed", "TriggerWidth"),
    "AcquisitionMode": ("Continuous", "SingleFrame", "MultiFrame"),
    "TriggerMode": ("Off", "On"),
    "TriggerSelector": ("FrameStart", "AcquisitionStart", "FrameBurstStart"),
    "TriggerSource": ("Software", "Line0", "Line1", "Line2", "Line3"),
    "DeviceLinkThroughputLimitMode": ("Off", "On"),
    "AcquisitionFrameRateAuto": ("Off", "Continuous"),
    "BalanceWhiteAuto": ("Off", "Once", "Continuous"),
    "BalanceRatioSelector": ("Red", "Blue"),
    "SharpnessAuto": ("Off", "Once", "Continuous"),
    "ChunkSelector": CHUNK_ENTRIES,
    "PixelColorFilter": ("None", "BayerRG", "BayerGB", "BayerGR", "BayerBG"),
    "U3VCurrentSpeed": ("LowSpeed", "FullSpeed", "HighSpeed", "SuperSpeed"),
}

_BAYER = ("RG", "GB", "GR", "BG")
_PACKED_12 = (
    "Mono12Packed",
    "Mono12p",
    *(f"Bayer{order}12{packing}" for order in _BAYER for packing in ("Packed", "p")),
)

# (dtype, channels) of each pixel format's array, as the core shapes it.
LAYOUTS: dict[str, tuple[type[np.unsignedinteger[Any]], int]] = {
    "Mono8": (np.uint8, 1),
    "Mono16": (np.uint16, 1),
    "RGB8": (np.uint8, 3),
    **{f"Bayer{order}8": (np.uint8, 1) for order in _BAYER},
    **{f"Bayer{order}16": (np.uint16, 1) for order in _BAYER},
    # Packed formats are unpacked here; frame_bytes() packs them as the camera
    # sends them.
    **dict.fromkeys(_PACKED_12, (np.uint16, 1)),
    "Mono10g40IDS": (np.uint16, 1),
    "YCbCr8_CbYCr": (np.uint8, 3),
    "YCbCr422_8_CbYCrY": (np.uint8, 2),
    # No per-pixel shape (6 bytes per 4 pixels): rows of raw bytes, 1.5 per pixel.
    "YCbCr411_8_CbYYCrYY": (np.uint8, 1),
}


# PFNC codes of the formats above, for library fakes that report numbers. The
# YCbCr formats carry the codes the CM3-U3-31S4C sends, the PFNC's YUV8_UYV
# and friends, rather than the YCbCr ones (spinnaker.md).
PFNC = {
    "Mono8": 0x01080001,
    "Mono16": 0x01100007,
    "RGB8": 0x02180014,
    "BayerGR8": 0x01080008,
    "BayerRG8": 0x01080009,
    "BayerGB8": 0x0108000A,
    "BayerBG8": 0x0108000B,
    "BayerGR16": 0x0110002E,
    "BayerRG16": 0x0110002F,
    "BayerGB16": 0x01100030,
    "BayerBG16": 0x01100031,
    "Mono12Packed": 0x010C0006,
    "Mono12p": 0x010C0047,
    "BayerGR12Packed": 0x010C002A,
    "BayerRG12Packed": 0x010C002B,
    "BayerGB12Packed": 0x010C002C,
    "BayerBG12Packed": 0x010C002D,
    "BayerBG12p": 0x010C0053,
    "BayerGB12p": 0x010C0055,
    "BayerGR12p": 0x010C0057,
    "BayerRG12p": 0x010C0059,
    "YCbCr411_8_CbYYCrYY": 0x020C001E,
    "YCbCr422_8_CbYCrY": 0x0210001F,
    "YCbCr8_CbYCr": 0x02180020,
    "Mono10g40IDS": 0x4000000F,
}

# A scene that the default 10 ms exposure shows at a quarter of full scale.
SCENE = 25.0


def log_scene(width: int, height: int) -> npt.NDArray[np.float64]:
    """A scene from dark to bright, so some pixels are mid-scale at any
    exposure from about 1 ms to 2 s (as a fraction of full scale per second)."""
    return np.geomspace(0.05, 5000.0, width * height).reshape(height, width)


# The CM3-U3-50S5M's PixelFormat entries (spinnaker.md).
CM3_50S5M_FORMATS = ("Mono8", "Mono12Packed", "Mono12p", "Mono16")


# The CM3-U3-31S4C's PixelFormat entries, in its order (spinnaker.md).
CM3_31S4C_FORMATS = (
    "Mono8",
    "Mono12Packed",
    "Mono12p",
    "Mono16",
    "BayerRG8",
    "BayerRG16",
    "YCbCr411_8_CbYYCrYY",
    "YCbCr422_8_CbYCrY",
    "YCbCr8_CbYCr",
    "RGB8",
)


def frame_shape(pixel_format: str, width: int, height: int) -> tuple[int, ...]:
    """The shape of a frame's array in `FakeFrame.pixels`."""
    if pixel_format == "YCbCr411_8_CbYYCrYY":
        return (height, width * 3 // 2)
    channels = LAYOUTS[pixel_format][1]
    return (height, width) if channels == 1 else (height, width, channels)


def frame_bytes(pixels: npt.NDArray[Any], pixel_format: str) -> bytes:
    """A frame's pixels as the camera sends them, packed where the format is."""
    if pixel_format == "Mono10g40IDS":
        groups = pixels.ravel().reshape(-1, 4).astype(np.uint16)
        upper = (groups >> 2).astype(np.uint8)
        low = np.zeros(len(groups), dtype=np.uint8)
        for i in range(4):
            low |= ((groups[:, i] & 3) << (2 * i)).astype(np.uint8)
        return np.column_stack([upper, low]).tobytes()
    if pixel_format in _PACKED_12:
        pairs = pixels.ravel().reshape(-1, 2).astype(np.uint16)
        p0, p1 = pairs[:, 0], pairs[:, 1]
        if pixel_format.endswith("Packed"):
            # GigE Vision's: the high bytes around a byte of both low nibbles.
            packed = [p0 >> 4, ((p1 & 0xF) << 4) | (p0 & 0xF), p1 >> 4]
        else:
            # The PFNC's "p" packing: LSB first.
            packed = [p0 & 0xFF, (p0 >> 8) | ((p1 & 0xF) << 4), p1 >> 4]
        return np.column_stack(packed).astype(np.uint8).tobytes()
    return pixels.tobytes()


def payload_size(sim: "FakeCamera") -> int:
    """Bytes in one frame in the camera's current pixel format."""
    fmt = sim.get("PixelFormat")
    shape = frame_shape(fmt, sim.width, sim.height)
    return len(frame_bytes(np.zeros(shape, dtype=LAYOUTS[fmt][0]), fmt))


def cm3_31s4c(
    serial: str = "19299005", *, width: int = 16, height: int = 12, **options: Any
) -> "FakeCamera":
    """A Chameleon3 CM3-U3-31S4C as the 2026-11-19 probes found it: open in
    ``BayerRG8``, white balance on ``Continuous``, sharpening only in processed
    formats (spinnaker.md). Small by default, so frames stay cheap."""
    options.setdefault("formats", CM3_31S4C_FORMATS)
    options.setdefault("vendor", "Point Grey Research")
    options.setdefault("firmware", "1.12.3.00")
    options.setdefault("usb_speed", "SuperSpeed")
    options.setdefault("without", ("DeviceLinkSpeed",))
    options.setdefault("color_filter", "BayerRG")
    options.setdefault("white_balance", True)
    processed = [f for f in CM3_31S4C_FORMATS if not f.startswith("Bayer")]
    options.setdefault("sharpness", processed)
    options.setdefault("chunks", True)
    options.setdefault(
        "processing",
        {
            "gamma": processed,
            "sharpness": processed,
            "color": [f for f in processed if not f.startswith("Mono")],
            "lut": [f for f in processed if f == "Mono8" or not f.startswith("Mono")],
            "defect": CM3_31S4C_FORMATS,
        },
    )
    if options.get("black_level") is True:
        options["black_level"] = "percent"
    camera = FakeCamera(
        serial, "Chameleon3 CM3-U3-31S4C", width=width, height=height, **options
    )
    if "BayerRG8" in camera.entries("PixelFormat"):
        camera.set("PixelFormat", "BayerRG8")
    return camera


def cm3_50s5m(
    serial: str = "20298452", *, width: int = 16, height: int = 12, **options: Any
) -> "FakeCamera":
    """A Chameleon3 CM3-U3-50S5M (spinnaker.md), small by default."""
    options.setdefault("formats", CM3_50S5M_FORMATS)
    options.setdefault("vendor", "Point Grey Research")
    options.setdefault("firmware", "1.12.3.00")
    options.setdefault("usb_speed", "SuperSpeed")
    options.setdefault("without", ("DeviceLinkSpeed",))
    deeper = ("Mono12Packed", "Mono12p", "Mono16")
    options.setdefault("sharpness", deeper)
    options.setdefault("chunks", True)
    options.setdefault(
        "processing",
        {"gamma": deeper, "sharpness": deeper, "defect": CM3_50S5M_FORMATS},
    )
    if options.get("black_level") is True:
        options["black_level"] = "percent"
    return FakeCamera(
        serial, "Chameleon3 CM3-U3-50S5M", width=width, height=height, **options
    )


def ids_u3_36p(
    serial: str = "4110091493", *, width: int = 16, height: int = 12, **options: Any
) -> "FakeCamera":
    """An IDS U3-36PxXCP-M (ids-u3-36p0xcp.md), small by default."""
    options.setdefault("formats", ("Mono8", "Mono10g40IDS"))
    options.setdefault("vendor", "IDS Imaging Development Systems GmbH")
    options.setdefault("firmware", "3.90.27889")
    options.setdefault("auto", False)
    options.setdefault("ids_nodes", True)
    if options.get("black_level") is True:
        options["black_level"] = "counts"
    return FakeCamera(serial, "U3-36PxXCP-M", width=width, height=height, **options)


class FakeCameraError(Exception):
    """A library-neutral failure, translated by each library's fake."""

    def __init__(self, kind: ErrorKind, message: str) -> None:
        super().__init__(message)
        self.kind = kind


@dataclass
class Node:
    """One node of a fake camera's node map, in its native units."""

    name: str
    kind: Kind
    value: Any = None
    minimum: float | None = None
    maximum: float | None = None
    # None for an XML without <Inc>: GenICam's default of 1, but Aravis raises.
    inc: int | None = 1
    entries: tuple[str, ...] = ()
    access: Access | Callable[[], Access] = "RW"
    action: Callable[[], None] | None = None
    compute: Callable[[], Any] | None = None
    # A selector node whose entry picks which of ``value``'s entries (a dict)
    # this node reads and writes, as BalanceRatioSelector does BalanceRatio.
    selector: str | None = None

    def current_access(self) -> Access:
        return self.access() if callable(self.access) else self.access


@dataclass(frozen=True)
class FrameSpec:
    """A frame to hand out next, instead of a fresh one.

    Attributes:
        timestamp_ns: The device timestamp, or None to stamp it as a fresh
            frame (end of exposure, now or at the pending trigger).
        status: Whether the frame arrived whole.
        exposure_us: The exposure the frame integrated, e.g. the one before a
            write for a frame in flight at it (#56); None for the node's.
        missing_chunks: Chunks left out of the frame, though enabled.
    """

    timestamp_ns: int | None = None
    status: BufferStatus = BufferStatus.COMPLETE
    exposure_us: float | None = None
    missing_chunks: tuple[str, ...] = ()


@dataclass(eq=False)
class FakeFrame:
    """A grabbed frame, held in one of the camera's buffers until released."""

    camera: "FakeCamera"
    frame_id: int
    timestamp_ns: int
    status: BufferStatus
    pixel_format: str
    pixels: npt.NDArray[Any] = field(repr=False)
    arrival_ns: int | None = None
    # The exposure the sensor integrated, which a known fault can make differ
    # from the node.
    exposure_us: float = 0.0
    # Chunk values by ChunkSelector entry, in the nodes' units; empty outside
    # chunk mode.
    chunks: dict[str, Any] = field(default_factory=dict)
    released: bool = False

    # Written over a buffer's pixels when it is released.
    RELEASED_FILL = 0xAB

    def release(self) -> None:
        if self.released:
            raise FakeCameraError("state", "buffer was already released")
        self.released = True
        self.pixels.fill(self.RELEASED_FILL)
        self.camera.held.remove(self)


class FakeCamera:
    """A simulated SFNC camera, with knobs and counters for tests.

    Args:
        serial: ``DeviceSerialNumber``.
        model: ``DeviceModelName``.
        vendor: ``DeviceVendorName``.
        color: Whether the sensor has a Bayer filter, which adds color formats.
        width: Image width in pixels.
        height: Image height in pixels.
        sensor_size: ``SensorWidth`` and ``SensorHeight``, the full sensor.
            Defaults to the image size.
        buffer_count: Buffers in the stream; grabs time out once all are held.
        clock: Host clock, in seconds since the epoch. Defaults to the
            core's `host_time()`, which is fine-grained on every platform.
        uptime: Seconds the camera's timestamp counter has been running.
        timestamp_node: ``"Timestamp"`` or the older ``"TimestampLatchValue"``.
        exposure_node: ``"ExposureTime"`` or the older ``"ExposureTimeAbs"``.
        firmware: ``DeviceFirmwareVersion``.
        formats: ``PixelFormat`` entries, first one current. Defaults to the
            usual mono or color set.
        auto: Whether auto exposure and auto gain start on.
        throughput_mode: Whether ``DeviceLinkThroughputLimitMode`` exists,
            starting Off; the limit is read-only until the mode is On.
        throughput_while_streaming: Whether the limit is writable while acquiring.
        without: Names of nodes the camera lacks, e.g. ``["TriggerSoftware"]``.
        arrival_latency: Seconds from a frame's device timestamp to the host
            seeing it arrive, or None if the library reports no arrival time.
        ready_after: In trigger mode, stamp each frame this many seconds after
            the previous frame's trigger, when the camera is ready for it, as
            the IDS U3-36PxXCP stamps a frame's leader before its own trigger.
            None stamps frames at the end of their exposure.
        busy_after_frame: Seconds after handing out a frame during which the
            camera ignores triggers, as the IDS U3-36PxXCP does for about 3 ms.
        usb_speed: Add ``U3VCurrentSpeed`` with this entry current, as the
            CM3-U3-50S5M has in place of ``DeviceLinkSpeed``.
        ids_nodes: Behave as the IDS U3-36PxXCP's nodes do: ``Gain`` is a
            factor from 1 to 8.042, rounded down to 4 binary places, and a writable ``AcquisitionFrameRate``
            drops to fit a longer exposure and stays there after a shorter one.
            There is no ``AcquisitionResultingFrameRate``.
        roi: Make ``Width`` and ``Height`` writable while stopped, and add
            ``OffsetX`` and ``OffsetY``, on the increments ``size_inc`` and
            ``offset_inc`` (the CM3-U3-50S5M's by default).
        decimation: The largest ``DecimationVertical``; above 1 adds the
            decimation nodes, writable while stopped.
        decimation_horizontal_follows: ``DecimationHorizontal`` is read-only
            and follows the vertical node, as on the CM3-U3-50S5M.
        offsets_while_streaming: Whether the offsets are writable while
            acquiring (not through IDS peak's GenTL producer).
        limit_shrinks: The throughput limit and its maximum drop with the
            payload and only a pixel format write resets them, as on the CM3.
        rate_caps_exposure: The longest exposure is one frame period, which
            shrinks with the image's height and cuts a longer exposure short,
            as on the CM3.
        rate_auto: Add the CM3's ``AcquisitionFrameRateAuto``, on, and an
            ``AcquisitionFrameRate`` that is writable while it's off. Implies
            ``rate_caps_exposure``: the frame period is then the set rate's.
        sharpness: Add the CM3's ``SharpnessEnabled``, on. True makes it
            available only in 16-bit pixel formats, as on the CM3-U3-50S5M; a
            collection names the formats it's available in.
        color_filter: Add ``PixelColorFilter``, read-only, with this entry in
            every pixel format.
        white_balance: Add ``BalanceWhiteAuto`` (on ``Continuous``) and
            ``BalanceRatio`` behind ``BalanceRatioSelector`` (``Red`` and
            ``Blue``), as on the CM3-U3-31S4C: the ratios run from 0.25 to 4,
            are writable only while auto is ``Off``, and every node is
            unavailable in Mono formats.
        timing: A model's timing profile (`fakes.timing`): its exposure
            ceiling in each state, cut silently as the camera does, and its
            known faults. Replaces ``rate_auto``, ``rate_caps_exposure`` and
            ``limit_shrinks``.
        chunks: Add the CM3's chunk nodes (``ChunkModeActive``, off and
            writable only while stopped, and ``ChunkEnable`` behind
            ``ChunkSelector``). In chunk mode each frame carries its enabled
            ``ExposureTime``, ``Gain``, ``BlackLevel`` and ``Timestamp``
            chunks. The CM3 factories add them.
        processing: The CM3's processing nodes, by group, each with the formats
            that offer it (spinnaker.md, Color): ``"gamma"`` (``GammaEnabled``,
            off, and ``Gamma``), ``"sharpness"`` (``SharpnessAuto``, on
            ``Continuous``, and ``Sharpness``; ``sharpness`` adds the switch),
            ``"color"`` (``HueEnabled``, off, ``SaturationEnabled``, on, and
            their values), ``"lut"`` (``LUTEnable``, off) and ``"defect"``
            (``pgrDefectPixelCorrectionEnable``, off). A value is writable only
            while its switches allow; a format change resets nothing, but auto
            sharpness picks again. The model factories add their own.
        black_level: Add ``BlackLevel`` and a pedestal in scene frames, as the
            probe measured it (spinnaker.md, ids-u3-36p0xcp.md). ``"percent"``
            is the CM3's: a percentage of each format's range, opening at
            5.859 %. ``"counts"`` is the IDS's: counts of the current format,
            one value per format behind ``BlackLevelSelector``, opening at 0.
            The model factories take True for their own.
        scene: What the sensor sees, as a fraction of full scale per second at
            unity gain: one level, or an array the size of the whole image.
            Pixels are then scene × integrated exposure × gain, clipped at
            the model's full scale. None paints each frame with its number.
    """

    # Made-up figures, roughly a USB3 camera; nothing tests them against hardware.
    MAX_FRAME_RATE = 35.0
    THROUGHPUT_MIN = 10_000_000
    THROUGHPUT_MAX = 500_000_000
    THROUGHPUT_INC = 8_000
    LINK_SPEED = 625_000_000  # USB 3 Gen 1, bytes/s

    def __init__(
        self,
        serial: str = "4108000001",
        model: str = "U3-36P0XCP-M",
        *,
        vendor: str = "IDS Imaging",
        color: bool = False,
        width: int = 8,
        height: int = 6,
        sensor_size: tuple[int, int] | None = None,
        buffer_count: int = 10,
        clock: Callable[[], float] | None = None,
        uptime: float = 1000.0,
        timestamp_node: str = "Timestamp",
        exposure_node: str = "ExposureTime",
        firmware: str = "1.0.0",
        formats: Iterable[str] | None = None,
        auto: bool = True,
        throughput_mode: bool = False,
        throughput_while_streaming: bool = True,
        without: Iterable[str] = (),
        arrival_latency: float | None = None,
        ready_after: float | None = None,
        busy_after_frame: float = 0.0,
        usb_speed: str | None = None,
        ids_nodes: bool = False,
        roi: bool = False,
        size_inc: tuple[int, int] = (8, 2),
        offset_inc: tuple[int, int] = (2, 2),
        decimation: int = 1,
        decimation_horizontal_follows: bool = False,
        offsets_while_streaming: bool = True,
        limit_shrinks: bool = False,
        rate_caps_exposure: bool = False,
        rate_auto: bool = False,
        sharpness: bool | Iterable[str] = False,
        color_filter: str | None = None,
        white_balance: bool = False,
        processing: Mapping[str, Iterable[str]] | None = None,
        chunks: bool = False,
        black_level: str | None = None,
        timing: "Timing | None" = None,
        scene: float | npt.NDArray[Any] | None = None,
    ) -> None:
        if timing is not None and (rate_auto or rate_caps_exposure or limit_shrinks):
            raise ValueError("a timing profile replaces the made-up rate models")
        self.timing = timing
        self.scene = scene
        self.black_level = black_level
        # Throughput limits written on the trigger since the last frame, and
        # the limit at that frame, for the CM3's round-trip fault.
        self.limit_writes: list[int] = []
        self.limit_at_frame: int | None = None
        # What a timing profile remembers between writes.
        self.timing_state: dict[str, Any] = {}
        self.arrival_latency = arrival_latency
        self.ids_nodes = ids_nodes
        self.ready_after = ready_after
        self.last_trigger_ns: int | None = None
        self.busy_after_frame = busy_after_frame
        self.frame_handed_out_at = -math.inf
        self.serial = serial
        self.model = model
        self.vendor = vendor
        self.size_inc = size_inc
        self.limit_shrinks = limit_shrinks
        self.rate_caps_exposure = rate_caps_exposure or rate_auto
        self.decimation_horizontal_follows = decimation_horizontal_follows
        # Every node write, in order, for tests that count camera traffic.
        self.writes: list[tuple[str, Any]] = []
        self.buffer_count = buffer_count
        self.clock = clock or (lambda: _genicam.host_time())
        self.device_epoch = self.clock() - uptime
        self.timestamp_node = timestamp_node
        self.exposure_node = exposure_node
        self.attached = True
        self.busy = False
        self.opened = False
        self.streaming = False
        self.queue: deque[FrameSpec] = deque()
        self.held: list[FakeFrame] = []
        self.pending_triggers: deque[int] = deque()
        self.frames_grabbed = 0
        self.open_calls = 0
        self.latch_calls = 0
        self.latched_ns = 0
        self.trigger_calls = 0
        # Triggers to ignore before answering again, as a real camera ignores
        # one it isn't ready for.
        self.ignore_triggers = 0
        # Triggers to ignore by number, counting from 1.
        self.ignored_trigger_calls: set[int] = set()
        self.ignored_while_busy = 0
        self.respond_to_triggers = True
        # False stops frames while still acquiring, as a stalled camera does, or
        # one stopped behind the driver's back; the next start sends again.
        self.sending = True
        # Operations to fail, e.g. {"write Gain": FakeCameraError(...)}. Keys are
        # "read <node>", "write <node>", "execute <node>", "start", "stop", "close".
        self.failures: dict[str, FakeCameraError] = {}

        if formats is None:
            formats = ["Mono8", "Mono16", "Mono12Packed"]
            if color:
                formats = ["RGB8", "BayerRG8", "BayerRG16", *formats]
                formats.append("YCbCr411_8_CbYYCrYY")
        formats = tuple(formats)
        auto_mode = "Continuous" if auto else "Off"
        sensor_width, sensor_height = sensor_size or (width, height)

        def unless_streaming() -> Access:
            return "RO" if self.streaming else "RW"

        def when_off(name: str) -> Callable[[], Access]:
            # A camera without the switch (e.g. no ExposureAuto) is always manual.
            return lambda: (
                "RW" if not self.has(name) or self.get(name) == "Off" else "RO"
            )

        def limit_access() -> Access:
            if throughput_mode and self.get("DeviceLinkThroughputLimitMode") != "On":
                return "RO"
            if self.streaming and not throughput_while_streaming:
                return "RO"
            return "RW"

        def limit_cap() -> float:
            if not self.has("DeviceLinkThroughputLimit"):
                return self.THROUGHPUT_MAX
            on = (
                not throughput_mode or self.get("DeviceLinkThroughputLimitMode") == "On"
            )
            return self.get("DeviceLinkThroughputLimit") if on else self.THROUGHPUT_MAX

        def full_rate() -> float:
            # Like the CM3, a smaller frame reads out proportionally faster.
            return self.MAX_FRAME_RATE * (width * height) / (self.width * self.height)

        def frame_rate() -> float:
            return min(full_rate(), limit_cap() / (self.width * self.height))

        def current_throughput() -> int:
            if not self.streaming:
                return 0
            return round(min(limit_cap(), full_rate() * self.width * self.height))

        def offset_access() -> Access:
            return "RO" if self.streaming and not offsets_while_streaming else "RW"

        def enum(name: str, value: str, **kwargs: Any) -> Node:
            return Node(name, "enum", value, entries=ENUMS[name], **kwargs)

        nodes = [
            Node("DeviceSerialNumber", "string", serial, access="RO"),
            Node("DeviceModelName", "string", model, access="RO"),
            Node("DeviceVendorName", "string", vendor, access="RO"),
            Node("DeviceFirmwareVersion", "string", firmware, access="RO"),
            Node(
                "Width",
                "int",
                width,
                size_inc[0] if roi else width,
                width,
                size_inc[0] if roi else 1,
                access=unless_streaming if roi else "RO",
            ),
            Node(
                "Height",
                "int",
                height,
                size_inc[1] if roi else height,
                height,
                size_inc[1] if roi else 1,
                access=unless_streaming if roi else "RO",
            ),
            Node("SensorWidth", "int", sensor_width, access="RO"),
            Node("SensorHeight", "int", sensor_height, access="RO"),
            Node(
                "PixelFormat",
                "enum",
                formats[0],
                entries=formats,
                access=unless_streaming,
            ),
            enum("AcquisitionMode", "Continuous", access=unless_streaming),
            enum("ExposureMode", "Timed"),
            enum("ExposureAuto", auto_mode),
            Node(
                exposure_node,
                "float",
                10_000.0,
                minimum=6.0,
                maximum=30_000_000.0,
                access=when_off("ExposureAuto"),
            ),
            enum("GainAuto", auto_mode),
            Node(
                "Gain",
                "float",
                *((1.0, 1.0, 8.042) if ids_nodes else (0.0, 0.0, 47.99)),
                access=when_off("GainAuto"),
            ),
            enum("TriggerSelector", "FrameStart"),
            enum("TriggerMode", "Off"),
            enum("TriggerSource", "Line0", access=when_off("TriggerMode")),
            Node("TriggerSoftware", "command", access="WO", action=self._trigger),
            # What a GenTL consumer executes on the camera itself; PySpin and
            # Aravis do it for the driver.
            Node("AcquisitionStart", "command", access="WO", action=self.start),
            Node("AcquisitionStop", "command", access="WO", action=self.stop),
            Node("TLParamsLocked", "int", 0, 0, 1, access="RW"),
            Node("TimestampLatch", "command", access="WO", action=self._latch),
            Node(
                timestamp_node,
                "int",
                minimum=0,
                maximum=2**63 - 1,
                access="RO",
                compute=lambda: self.latched_ns,
            ),
            Node(
                "DeviceLinkThroughputLimit",
                "int",
                self.THROUGHPUT_MAX,
                minimum=self.THROUGHPUT_MIN,
                maximum=self.THROUGHPUT_MAX,
                inc=self.THROUGHPUT_INC,
                access=limit_access,
            ),
            Node(
                "DeviceLinkCurrentThroughput",
                "int",
                access="RO",
                compute=current_throughput,
            ),
            Node(
                "AcquisitionResultingFrameRate",
                "float",
                access="RO",
                compute=frame_rate,
            ),
            Node("DeviceLinkSpeed", "int", self.LINK_SPEED, access="RO"),
            Node("TransmitFailureCount", "int", 0, access="RO"),
            Node("USB3LinkRecoveryCount", "int", 0, access="RO"),
        ]
        if roi:
            for name, inc in zip(("OffsetX", "OffsetY"), offset_inc, strict=True):
                nodes.append(Node(name, "int", 0, 0, 0, inc, access=offset_access))
        if decimation > 1:
            follows = decimation_horizontal_follows
            nodes += [
                Node(
                    "DecimationVertical",
                    "int",
                    1,
                    1,
                    decimation,
                    access=unless_streaming,
                ),
                Node(
                    "DecimationHorizontal",
                    "int",
                    1,
                    1,
                    decimation,
                    access="RO" if follows else unless_streaming,
                ),
            ]
        if usb_speed is not None:
            speeds = ("LowSpeed", "FullSpeed", "HighSpeed", "SuperSpeed")
            entries = speeds if usb_speed in speeds else (*speeds, usb_speed)
            nodes.append(
                Node("U3VCurrentSpeed", "enum", usb_speed, entries=entries, access="RO")
            )
        if throughput_mode:
            nodes.append(enum("DeviceLinkThroughputLimitMode", "Off"))
        if ids_nodes:
            rate = self.MAX_FRAME_RATE
            nodes.append(Node("AcquisitionFrameRate", "float", rate, 0.1, rate))
        if sharpness:
            sharpened = None if sharpness is True else frozenset(sharpness)

            def sharpness_access() -> Access:
                fmt = self.get("PixelFormat")
                on = fmt.endswith("16") if sharpened is None else fmt in sharpened
                return "RW" if on else "NA"

            nodes.append(
                Node("SharpnessEnabled", "bool", True, access=sharpness_access)
            )
        if color_filter is not None:
            nodes.append(enum("PixelColorFilter", color_filter, access="RO"))
        if white_balance:

            def unless_mono(
                access: Access | Callable[[], Access],
            ) -> Callable[[], Access]:
                def found() -> Access:
                    if self.get("PixelFormat").startswith("Mono"):
                        return "NA"
                    return access() if callable(access) else access

                return found

            nodes += [
                enum("BalanceWhiteAuto", "Continuous", access=unless_mono("RW")),
                enum("BalanceRatioSelector", "Red", access=unless_mono("RW")),
                Node(
                    "BalanceRatio",
                    "float",
                    # Made-up figures; the probe read Red 2.199.
                    {"Red": 2.0, "Blue": 1.5},
                    0.25,
                    4.0,
                    access=unless_mono(when_off("BalanceWhiteAuto")),
                    selector="BalanceRatioSelector",
                ),
            ]
        if chunks:
            nodes += [
                Node("ChunkModeActive", "bool", False, access=unless_streaming),
                enum("ChunkSelector", "Image"),
                Node(
                    "ChunkEnable",
                    "bool",
                    {e: e == "Image" for e in CHUNK_ENTRIES},
                    selector="ChunkSelector",
                ),
            ]
        if processing:
            nodes += self._processing_nodes(
                {group: frozenset(fmts) for group, fmts in processing.items()}
            )
        if black_level == "percent":
            nodes.append(Node("BlackLevel", "float", 5.859375, 0.0, 12.4755859375))
        elif black_level == "counts":
            nodes += [
                Node(
                    "BlackLevelSelector",
                    "enum",
                    entries=("Offset8Bit", "Offset10Bit"),
                    access="RO",
                    compute=lambda: (
                        "Offset8Bit"
                        if self.get("PixelFormat") == "Mono8"
                        else "Offset10Bit"
                    ),
                ),
                Node(
                    "BlackLevel",
                    "float",
                    {"Offset8Bit": 0.0, "Offset10Bit": 0.0},
                    0.0,
                    1023.0,
                    selector="BlackLevelSelector",
                ),
            ]
        elif black_level is not None:
            raise ValueError(f"unknown black_level rule {black_level!r}")
        if rate_auto:
            rate = self.MAX_FRAME_RATE
            nodes.append(enum("AcquisitionFrameRateAuto", "Continuous"))
            nodes.append(
                Node(
                    "AcquisitionFrameRate",
                    "float",
                    rate,
                    1.0,
                    rate,
                    access=when_off("AcquisitionFrameRateAuto"),
                )
            )
        if timing is not None:
            nodes += timing.nodes(self)
        dropped = set(without)
        if ids_nodes:
            dropped.add("AcquisitionResultingFrameRate")
        self.nodes = {n.name: n for n in nodes if n.name not in dropped}
        # The image area at decimation 1, which the sensor nodes may exceed.
        self.full_size = (width, height)
        if timing is not None:
            timing.retime(self, None)

    def __repr__(self) -> str:
        return f"<FakeCamera {self.serial}>"

    def _processing_nodes(self, groups: Mapping[str, frozenset[str]]) -> list[Node]:
        def gated(group: str, *switches: tuple[str, Any]) -> Callable[[], Access]:
            def found() -> Access:
                if self.get("PixelFormat") not in groups[group]:
                    return "NA"
                on = all(self.get(name) == want for name, want in switches)
                return "RW" if on else "RO"

            return found

        nodes: list[Node] = []
        if "gamma" in groups:
            nodes += [
                Node("GammaEnabled", "bool", False, access=gated("gamma")),
                Node(
                    "Gamma",
                    "float",
                    1.0,
                    0.5,
                    3.9990234375,
                    access=gated("gamma", ("GammaEnabled", True)),
                ),
            ]
        if "sharpness" in groups:
            switches = (("SharpnessEnabled", True), ("SharpnessAuto", "Off"))
            nodes += [
                Node(
                    "SharpnessAuto",
                    "enum",
                    "Continuous",
                    entries=("Off", "Once", "Continuous"),
                    access=gated("sharpness", ("SharpnessEnabled", True)),
                ),
                Node(
                    "Sharpness",
                    "int",
                    self._picked_sharpness(),
                    0,
                    4095,
                    None,  # the CM3's XML has no <Inc> (2026-12-08)
                    access=gated("sharpness", *switches),
                ),
            ]
        if "color" in groups:
            nodes += [
                Node("HueEnabled", "bool", False, access=gated("color")),
                Node(
                    "Hue",
                    "float",
                    0.0,
                    -180.0,
                    180.0,
                    access=gated("color", ("HueEnabled", True)),
                ),
                Node("SaturationEnabled", "bool", True, access=gated("color")),
                Node(
                    "Saturation",
                    "float",
                    100.0,
                    0.0,
                    399.90234375,
                    access=gated("color", ("SaturationEnabled", True)),
                ),
            ]
        if "lut" in groups:
            nodes.append(Node("LUTEnable", "bool", False, access=gated("lut")))
        if "defect" in groups:
            nodes.append(
                Node(
                    "pgrDefectPixelCorrectionEnable",
                    "bool",
                    False,
                    access=gated("defect"),
                )
            )
        return nodes

    def _picked_sharpness(self) -> int:
        """What auto sharpness settles on in the current format (made up)."""
        fmt = self.nodes["PixelFormat"].value if hasattr(self, "nodes") else ""
        return 1024 if fmt.endswith("16") else 1449

    @property
    def width(self) -> int:
        return int(self.nodes["Width"].value)

    @property
    def height(self) -> int:
        return int(self.nodes["Height"].value)

    # --- Test knobs (no access checks) ------------------------------------------

    def get(self, name: str) -> Any:
        node = self._node(name)
        if node.compute:
            return node.compute()
        if node.selector is not None:
            return node.value[self.get(node.selector)]
        return node.value

    def set(self, name: str, value: Any) -> None:
        node = self._node(name)
        if node.selector is not None:
            node.value[self.get(node.selector)] = value
        else:
            node.value = value

    def range(self, name: str) -> tuple[Any, ...]:
        node = self._node(name)
        if node.kind == "int":
            return (node.minimum, node.maximum, node.inc or 1)
        return (node.minimum, node.maximum)

    def entries(self, name: str) -> tuple[str, ...]:
        return self._node(name).entries

    def device_time_ns(self) -> int:
        """The camera's timestamp counter now, in nanoseconds."""
        return round((self.clock() - self.device_epoch) * 1e9)

    def queue_frames(self, *frames: FrameSpec) -> None:
        """Hand out these frames, in order, before any fresh ones."""
        self.queue.extend(frames)

    @property
    def triggered(self) -> bool:
        """Whether frames wait for a software trigger."""
        if not (self.has("TriggerMode") and self.has("TriggerSource")):
            return False
        return self.get("TriggerMode") == "On" and self.get("TriggerSource") == (
            "Software"
        )

    # --- What a library sees ------------------------------------------------------

    def open(self) -> None:
        self._require_attached()
        if self.busy:
            raise FakeCameraError("busy", f"camera {self.serial} is held elsewhere")
        if self.opened:
            raise FakeCameraError("busy", f"camera {self.serial} is already open")
        self.open_calls += 1
        self.opened = True

    def close(self) -> None:
        self._maybe_fail("close")
        if self.streaming:
            raise FakeCameraError("state", f"camera {self.serial} is still acquiring")
        self.opened = False

    def has(self, name: str) -> bool:
        return name in self.nodes

    def access(self, name: str) -> Access:
        node = self.nodes.get(name)
        if node is None or not self.opened:
            return "NA"
        return node.current_access()

    def kind(self, name: str) -> Kind:
        return self._node(name).kind

    def read(self, name: str) -> Any:
        self._require_open()
        self._maybe_fail(f"read {name}")
        if self.access(name) not in ("RW", "RO"):
            raise FakeCameraError("access", f"{name} isn't readable")
        return self.get(name)

    def write(self, name: str, value: Any) -> None:
        self._require_open()
        node = self._node(name)
        if self.access(name) not in ("RW", "WO"):
            raise FakeCameraError("access", f"{name} isn't writable")
        self._maybe_fail(f"write {name}")
        if node.kind == "enum":
            if value not in node.entries:
                raise FakeCameraError("range", f"{name} has no entry {value!r}")
        elif node.kind == "bool" and not isinstance(value, bool):
            raise FakeCameraError("range", f"{name} takes a bool, not {value!r}")
        elif node.kind in ("float", "int"):
            assert node.minimum is not None and node.maximum is not None
            if not node.minimum <= value <= node.maximum:
                raise FakeCameraError(
                    "range",
                    f"{name} {value} is outside {node.minimum}..{node.maximum}",
                )
            if node.kind == "int" and (value - node.minimum) % (node.inc or 1):
                raise FakeCameraError("range", f"{name} {value} is off its increment")
        if name == "Gain" and self.ids_nodes:
            step = 2.0 ** (math.floor(math.log2(value)) - 4)
            value = math.floor(value / step) * step
        self.set(name, value)
        self.writes.append((name, value))
        if name == self.exposure_node and self.ids_nodes:
            self._fit_frame_rate(value)
        if name.startswith("AcquisitionFrameRate") and self.rate_caps_exposure:
            self._fit_geometry()
        if name.startswith("Decimation"):
            self._decimate(name, value)
        if name in ("Width", "Height", "OffsetX", "OffsetY") or name.startswith("Dec"):
            self._fit_geometry()
        if (
            name == "PixelFormat"
            and self.has("SharpnessAuto")
            and self.get("SharpnessAuto") == "Continuous"
        ):
            self.nodes["Sharpness"].value = self._picked_sharpness()
        if name == "PixelFormat" and self.limit_shrinks:
            limit = self.nodes["DeviceLinkThroughputLimit"]
            limit.maximum = limit.value = self.THROUGHPUT_MAX
        if self.timing is not None:
            self.timing.retime(self, name)
            if (
                name == "DeviceLinkThroughputLimit"
                and self.timing.round_trip_fault
                and self.streaming
                and self.triggered
            ):
                self.limit_writes.append(self.get(name))

    def execute(self, name: str) -> None:
        self._require_open()
        node = self._node(name)
        if node.kind != "command" or self.access(name) not in ("RW", "WO"):
            raise FakeCameraError("access", f"{name} can't be executed")
        self._maybe_fail(f"execute {name}")
        assert node.action is not None
        node.action()

    def start(self) -> None:
        self._require_open()
        self._maybe_fail("start")
        if self.streaming:
            raise FakeCameraError("state", f"camera {self.serial} is already acquiring")
        self.streaming = True
        self.sending = True
        self._mark_frame()

    def stop(self) -> None:
        self._maybe_fail("stop")
        if not self.streaming:
            raise FakeCameraError("state", f"camera {self.serial} isn't acquiring")
        self.streaming = False

    def frame_waiting(self) -> bool:
        """Whether `next_frame()` would return without waiting."""
        if not (self.streaming and self.sending) or len(self.held) >= self.buffer_count:
            return False
        if self.queue and self.queue[0].timestamp_ns is not None:
            return True
        return not self.triggered or bool(self.pending_triggers)

    def next_frame(self) -> FakeFrame:
        """The next frame, or a ``timeout`` error if none would come.

        Real cameras block until the grab timeout; failing at once keeps tests
        fast.
        """
        self._require_open()
        if not self.streaming:
            raise FakeCameraError("state", f"camera {self.serial} isn't acquiring")
        if not self.frame_waiting():
            raise FakeCameraError("timeout", f"camera {self.serial}: no frame")
        waiting = self.queue and self.queue[0].timestamp_ns is not None
        if self.triggered and not waiting:
            fresh = self.pending_triggers.popleft()
        else:
            fresh = self.device_time_ns()
        spec = self.queue.popleft() if self.queue else FrameSpec()
        timestamp = spec.timestamp_ns
        if self.triggered and not waiting:
            previous, self.last_trigger_ns = self.last_trigger_ns, fresh
            if timestamp is None and self.ready_after is not None:
                ready = fresh if previous is None else previous
                timestamp = ready + round(self.ready_after * 1e9)
        exposure_us = (
            self.get(self.exposure_node) if self.has(self.exposure_node) else 0
        )
        if spec.exposure_us is not None:
            exposure_us = spec.exposure_us
        set_exposure_us = exposure_us
        exposure_us *= self._round_trip_factor()
        if timestamp is None:
            timestamp = fresh + round(exposure_us * 1000)
        self.frames_grabbed += 1
        pixel_format = self.get("PixelFormat")
        dtype = LAYOUTS[pixel_format][0]
        shape = frame_shape(pixel_format, self.width, self.height)
        if self.scene is None:
            pixels = np.full(shape, self.frames_grabbed % 200, dtype=dtype)
        else:
            pixels = self._scene_pixels(pixel_format, shape, exposure_us)
        arrival_ns = None
        if self.arrival_latency is not None:
            arrival_ns = round(
                (self.device_epoch + timestamp / 1e9 + self.arrival_latency) * 1e9
            )
        frame = FakeFrame(
            self,
            self.frames_grabbed,
            timestamp,
            spec.status,
            pixel_format,
            pixels,
            arrival_ns,
            exposure_us,
            self._chunks(set_exposure_us, timestamp, spec.missing_chunks),
        )
        self.held.append(frame)
        self.frame_handed_out_at = time.perf_counter()
        return frame

    # --- Internals ----------------------------------------------------------------

    def _chunks(
        self, exposure_us: float, timestamp: int, missing: tuple[str, ...]
    ) -> dict[str, Any]:
        """The chunks a frame carries: those enabled, in chunk mode."""
        if not (self.has("ChunkModeActive") and self.get("ChunkModeActive")):
            return {}
        values = {
            "ExposureTime": exposure_us,
            "Gain": self.get("Gain") if self.has("Gain") else None,
            "BlackLevel": self.get("BlackLevel") if self.has("BlackLevel") else None,
            "Timestamp": timestamp,
        }
        enabled = self.nodes["ChunkEnable"].value
        return {
            name: value
            for name, value in values.items()
            if enabled.get(name) and name not in missing and value is not None
        }

    def _node(self, name: str) -> Node:
        try:
            return self.nodes[name]
        except KeyError:
            raise FakeCameraError("not_found", f"no node {name}") from None

    def _maybe_fail(self, operation: str) -> None:
        if operation in self.failures:
            raise self.failures[operation]

    def _require_attached(self) -> None:
        if not self.attached:
            raise FakeCameraError("state", f"camera {self.serial} was unplugged")

    def _require_open(self) -> None:
        self._require_attached()
        if not self.opened:
            raise FakeCameraError("state", f"camera {self.serial} isn't open")

    def _mark_frame(self) -> None:
        self.limit_writes = []
        if self.has("DeviceLinkThroughputLimit"):
            self.limit_at_frame = self.get("DeviceLinkThroughputLimit")

    def _round_trip_factor(self) -> float:
        """How much longer the sensor integrates than the node says, after the
        CM3's throughput-limit round trip on its trigger (plan.md, The bright
        state): the limit returned to over the one written before it."""
        writes, at = self.limit_writes, self.limit_at_frame
        self._mark_frame()
        if len(writes) >= 2 and writes[-1] == at and writes[-2] < writes[-1]:
            return writes[-1] / writes[-2]
        return 1.0

    def _scene_pixels(
        self, pixel_format: str, shape: tuple[int, ...], exposure_us: float
    ) -> npt.NDArray[Any]:
        gain = self.get("Gain") if self.has("Gain") else (1.0 if self.ids_nodes else 0)
        factor = gain if self.ids_nodes else 10 ** (gain / 20)
        scene = np.asarray(self.scene, dtype=float)
        if scene.ndim:
            dv, dh, y, x = (
                self.get(n) if self.has(n) else d
                for n, d in (
                    ("DecimationVertical", 1),
                    ("DecimationHorizontal", 1),
                    ("OffsetY", 0),
                    ("OffsetX", 0),
                )
            )
            scene = scene[::dv, ::dh][y : y + self.height, x : x + self.width]
        full = _genicam.full_scale(pixel_format, self.model)
        level = np.rint(np.clip(scene * exposure_us / 1e6 * factor, 0, 1) * full)
        if level.ndim and level.shape == shape[:2]:
            level = level.reshape(level.shape + (1,) * (len(shape) - 2))
        elif level.ndim:
            level = np.rint(level.mean())
        pixels = np.broadcast_to(level, shape).astype(float)
        if self.black_level is not None:
            pedestal = self._pedestal(pixel_format)
            if pixel_format.startswith("YCbCr"):
                pixels[..., 1] += pedestal  # luma only
            else:
                pixels += pedestal
        return np.minimum(pixels, full).astype(LAYOUTS[pixel_format][0])

    def _pedestal(self, pixel_format: str) -> int:
        """What a dark pixel reads in this format, as the probe measured it."""
        value = self.get("BlackLevel")
        if self.black_level == "counts":
            return math.floor(value)
        codes = round(value * 4096 / 100)  # 12-bit codes
        if pixel_format.startswith("YCbCr"):
            return round(16 + codes * 219 / 4096)
        bits = _genicam.bit_depth(pixel_format)
        return codes << (bits - 12) if bits >= 12 else codes >> (12 - bits)

    def _fit_frame_rate(self, exposure_us: float) -> None:
        """Lower the frame rate to fit the exposure, but never raise it."""
        rate = self.nodes["AcquisitionFrameRate"]
        rate.maximum = min(self.MAX_FRAME_RATE, 1e6 / exposure_us)
        rate.value = min(rate.value, rate.maximum)

    def _decimate(self, name: str, value: int) -> None:
        """Show the whole decimated image, as cameras do after a decimation
        write (assumed; the driver doesn't rely on it)."""
        if name == "DecimationVertical" and self.decimation_horizontal_follows:
            self.nodes["DecimationHorizontal"].value = value
        for axis, (size, offset, dec) in enumerate(
            (
                ("Width", "OffsetX", "DecimationHorizontal"),
                ("Height", "OffsetY", "DecimationVertical"),
            )
        ):
            full = self.full_size[axis] // self.get(dec)
            self.nodes[size].value = full // self.size_inc[axis] * self.size_inc[axis]
            if self.has(offset):
                self.nodes[offset].value = 0

    def _fit_geometry(self) -> None:
        """Keep each size and offset maximum inside the decimated image."""
        for axis, (size, offset, dec) in enumerate(
            (
                ("Width", "OffsetX", "DecimationHorizontal"),
                ("Height", "OffsetY", "DecimationVertical"),
            )
        ):
            full = self.full_size[axis] // (self.get(dec) if self.has(dec) else 1)
            at = self.get(offset) if self.has(offset) else 0
            inc = self.nodes[size].inc
            self.nodes[size].maximum = (full - at) // inc * inc
            if self.has(offset):
                self.nodes[offset].maximum = full - self.get(size)
        if self.rate_caps_exposure:
            fastest = self.MAX_FRAME_RATE * self.full_size[1] / self.get("Height")
            if self.has("AcquisitionFrameRateAuto"):
                rate = self.nodes["AcquisitionFrameRate"]
                rate.maximum = fastest
                if self.get("AcquisitionFrameRateAuto") == "Off":
                    fastest = rate.value = min(rate.value, fastest)
                else:
                    rate.value = fastest
            exposure = self.nodes[self.exposure_node]
            exposure.maximum = 1e6 / fastest
            exposure.value = min(exposure.value, exposure.maximum)
        if self.limit_shrinks:
            limit = self.nodes["DeviceLinkThroughputLimit"]
            needed = payload_size(self) * self.MAX_FRAME_RATE * 2
            top = (
                self.THROUGHPUT_MIN
                + ((int(needed) - self.THROUGHPUT_MIN) // self.THROUGHPUT_INC + 1)
                * self.THROUGHPUT_INC
            )
            limit.maximum = min(limit.maximum, max(top, self.THROUGHPUT_MIN))
            limit.value = min(limit.value, limit.maximum)

    def _latch(self) -> None:
        self.latch_calls += 1
        self.latched_ns = self.device_time_ns()

    def _trigger(self) -> None:
        if not (self.streaming and self.triggered):
            raise FakeCameraError(
                "access", f"camera {self.serial} isn't acquiring in trigger mode"
            )
        self.trigger_calls += 1
        if time.perf_counter() - self.frame_handed_out_at < self.busy_after_frame:
            self.ignored_while_busy += 1
        elif self.ignore_triggers:
            self.ignore_triggers -= 1
        elif self.trigger_calls in self.ignored_trigger_calls:
            pass
        elif self.respond_to_triggers:
            self.pending_triggers.append(self.device_time_ns())


# --- The seam, straight onto FakeCamera -------------------------------------------

_ERRORS: dict[ErrorKind, type[DeviceError]] = {
    "timeout": DeviceTimeout,
    "busy": DeviceBusy,
}


def _translated(exc: FakeCameraError) -> DeviceError:
    return _ERRORS.get(exc.kind, DeviceError)(str(exc))


class FakeBuffer:
    """A `Buffer` over one `FakeFrame`."""

    def __init__(self, frame: FakeFrame) -> None:
        self._frame = frame

    def _held(self) -> FakeFrame:
        if self._frame.released:
            raise DeviceError("buffer was released")
        return self._frame

    def status(self) -> BufferStatus:
        return self._held().status

    def status_text(self) -> str:
        return self._held().status.value

    def device_timestamp_ns(self) -> int:
        return self._held().timestamp_ns

    def frame_id(self) -> int:
        return self._held().frame_id

    def host_timestamp_ns(self) -> int | None:
        return self._held().arrival_ns

    def pixel_format(self) -> str:
        return self._held().pixel_format

    def pixels(self) -> npt.NDArray[Any]:
        return self._held().pixels.copy()

    def chunks(self) -> Mapping[str, float]:
        found = self._held().chunks
        return {name: found[name] for name in _genicam.CHUNKS if name in found}

    def release(self) -> None:
        try:
            self._frame.release()
        except FakeCameraError as exc:
            raise _translated(exc) from None


class FakeConnection:
    """A `Connection` straight onto a `FakeCamera`."""

    def __init__(self, camera: FakeCamera) -> None:
        self.camera = camera
        self.closed = False
        self.grab_timeouts: list[float | None] = []
        # Every node whose access, value, range or entries the core asked for.
        self.node_reads: list[str] = []
        # Whether the core should hand over the exposure time, as for Aravis.
        self.drains_on_stop = True
        # The exposure_time given to each start, and to each stop and close.
        self.start_exposure_times: list[float] = []
        self.stop_exposure_times: list[float] = []
        # What stream_counters() returns, as a GenTL stream's would.
        self.stream_counters_now: dict[str, int] = {}

    @property
    def times_arrivals(self) -> bool:
        return self.camera.arrival_latency is not None

    def _do(self, fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except FakeCameraError as exc:
            raise _translated(exc) from None

    def has(self, name: str) -> bool:
        return self.camera.has(name)

    def is_readable(self, name: str) -> bool:
        self.node_reads.append(name)
        return self.camera.access(name) in ("RW", "RO")

    def is_writable(self, name: str) -> bool:
        self.node_reads.append(name)
        return self.camera.access(name) in ("RW", "WO")

    def _read(self, name: str) -> Any:
        self.node_reads.append(name)
        return self._do(lambda: self.camera.read(name))

    def get_float(self, name: str) -> float:
        return float(self._read(name))

    def get_int(self, name: str) -> int:
        return int(self._read(name))

    def get_string(self, name: str) -> str:
        return str(self._read(name))

    def get_enum(self, name: str) -> str:
        return str(self._read(name))

    def get_bool(self, name: str) -> bool:
        return bool(self._read(name))

    def float_range(self, name: str) -> tuple[float, float]:
        self.node_reads.append(name)
        low, high = self._do(lambda: self.camera.range(name))
        return float(low), float(high)

    def int_range(self, name: str) -> tuple[int, int, int]:
        self.node_reads.append(name)
        low, high, inc = self._do(lambda: self.camera.range(name))
        return int(low), int(high), int(inc)

    def enum_entries(self, name: str) -> tuple[str, ...]:
        self.node_reads.append(name)
        return tuple(self._do(lambda: self.camera.entries(name)))

    def set_float(self, name: str, value: float) -> None:
        self._do(lambda: self.camera.write(name, float(value)))

    def set_int(self, name: str, value: int) -> None:
        self._do(lambda: self.camera.write(name, int(value)))

    def set_enum(self, name: str, symbol: str) -> None:
        self._do(lambda: self.camera.write(name, symbol))

    def set_bool(self, name: str, value: bool) -> None:
        self._do(lambda: self.camera.write(name, bool(value)))

    def execute(self, name: str) -> None:
        self._do(lambda: self.camera.execute(name))

    def start_acquisition(self, exposure_time: float = 0.0) -> None:
        self.start_exposure_times.append(exposure_time)
        self._do(self.camera.start)

    def stop_acquisition(self, exposure_time: float = 0.0) -> None:
        self.stop_exposure_times.append(exposure_time)
        if self.camera.streaming:
            self._do(self.camera.stop)

    def stream_counters(self) -> dict[str, int]:
        return dict(self.stream_counters_now)

    def grab(self, timeout: float | None) -> FakeBuffer:
        self.grab_timeouts.append(timeout)
        return FakeBuffer(self._do(self.camera.next_frame))

    def close(self, exposure_time: float = 0.0) -> None:
        if self.closed:
            return
        self.closed = True
        problems = []
        steps = (
            lambda: self.stop_acquisition(exposure_time),
            lambda: self._do(self.camera.close),
        )
        for step in steps:
            try:
                step()
            except DeviceError as exc:
                problems.append(str(exc))
        if problems:
            raise DeviceError("; ".join(problems))


class FakeBackend:
    """A `Backend` whose cameras are `FakeCamera`s.

    Args:
        cameras: The cameras attached.
    """

    name = "fake"

    def __init__(self, cameras: Iterable[FakeCamera] = ()) -> None:
        self.cameras = list(cameras)
        self.connections: list[FakeConnection] = []

    def discover(self) -> list[DeviceInfo]:
        return [
            DeviceInfo(self.name, c.model, serial_number=c.serial, vendor=c.vendor)
            for c in self.cameras
            if c.attached
        ]

    def open(self, serial: str) -> FakeConnection | None:
        camera = next(
            (c for c in self.cameras if c.serial == serial and c.attached), None
        )
        if camera is None:
            return None
        try:
            camera.open()
        except FakeCameraError as exc:
            raise _translated(exc) from None
        connection = FakeConnection(camera)
        self.connections.append(connection)
        return connection
