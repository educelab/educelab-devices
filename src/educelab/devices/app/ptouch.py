"""``el-devices ptouch``: check a Brother PT-1950/1960 label printer."""

import argparse
import functools
import sys
from collections.abc import Callable
from typing import TYPE_CHECKING

# Imported where it's used, so other subcommands don't load the driver or numpy.
if TYPE_CHECKING:
    import numpy as np

    from educelab.devices.printers.ptouch import PTouchPrinter

TEST_LENGTH_MM = 50.0


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser(
        "ptouch",
        help="list Brother PT-1950/1960 label printers, show the loaded tape, or "
        "print a calibration strip",
        description="Check a Brother PT-1950/1960. Without an action, shows the "
        "one printer attached and its tape.",
    )
    parser.set_defaults(func=_status, serial_number=None)
    actions = parser.add_subparsers(title="actions", metavar="ACTION")

    actions.add_parser("list", help="list attached printers").set_defaults(func=_list)

    status = actions.add_parser("status", help="show a printer and its tape")
    _add_serial_number(status)
    status.set_defaults(func=_status)

    test = actions.add_parser(
        "test",
        help="print a 50 mm calibration strip",
        description="Print a strip with a line along each edge of the printable "
        "area, a 5 mm ruler, and a bar where printing starts. It uses about "
        "75 mm of tape, with the leader.",
    )
    _add_serial_number(test)
    test.set_defaults(func=_test)


def _add_serial_number(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--serial-number",
        help="the printer's USB serial number; needed when several are attached",
    )


def _needs_pyusb(
    action: Callable[[argparse.Namespace], int],
) -> Callable[[argparse.Namespace], int]:
    """Report missing pyusb or libusb without a traceback."""

    @functools.wraps(action)
    def wrapper(args: argparse.Namespace) -> int:
        try:
            return action(args)
        except ImportError as exc:
            print(f"el-devices: {exc}", file=sys.stderr)
            return 1

    return wrapper


@_needs_pyusb
def _list(args: argparse.Namespace) -> int:
    from educelab.devices.printers.ptouch import MODEL, PTouchPrinter

    found = PTouchPrinter.discover()
    for info in found:
        serial = info.serial_number or "unreadable (see the udev rule)"
        print(f"{info.model}, serial {serial}")
    if not found:
        print(f"No {MODEL} printers found.")
    return 0


@_needs_pyusb
def _status(args: argparse.Namespace) -> int:
    from educelab.devices.printers.ptouch import PTouchPrinter

    with PTouchPrinter(args.serial_number) as printer:
        _print_status(printer)
    return 0


@_needs_pyusb
def _test(args: argparse.Namespace) -> int:
    from educelab.devices.printers import CutMode
    from educelab.devices.printers.ptouch import PTouchPrinter

    with PTouchPrinter(args.serial_number) as printer:
        _print_status(printer)
        media = printer.media()
        if media is None:
            print("el-devices: no media loaded; load a tape cassette", file=sys.stderr)
            return 1
        dpi = printer.capabilities.resolution_dpi[1]
        pattern = calibration_pattern(media.printable_height, dpi, TEST_LENGTH_MM)
        printer.print([pattern], cut=CutMode.EACH)
    print(
        f"Printed a {TEST_LENGTH_MM:g} mm calibration strip. Check that both edge "
        "lines are on the tape, the ruler's ticks are 5 mm apart, and the bar at "
        "the start is solid."
    )
    return 0


def calibration_pattern(
    height: int, dpi: float, length_mm: float = TEST_LENGTH_MM
) -> "np.ndarray":
    """A bilevel test strip: edge lines, a start bar, and a 5 mm ruler.

    The ruler's ticks rise from the bottom edge, a third of the height every
    5 mm and two thirds every 10 mm.
    """
    import numpy as np

    columns = round(length_mm / 25.4 * dpi)
    pattern = np.zeros((height, columns), dtype=bool)
    pattern[0] = pattern[-1] = True
    pattern[:, :4] = True
    for mm in range(5, int(length_mm), 5):
        column = round(mm / 25.4 * dpi)
        top = height // 3 if mm % 10 == 0 else 2 * height // 3
        pattern[top:, column] = True
    return pattern


def _print_status(printer: "PTouchPrinter") -> None:
    info = printer.info
    print(f"{info.model}, serial {info.serial_number}")
    media = printer.media()
    if media is None:
        print("  no tape loaded")
        return
    dpi = printer.capabilities.resolution_dpi[0]
    print(
        f"  {media.width_mm:g} mm {media.kind}, {media.printable_height} dots "
        f"printable ({media.printable_height / dpi * 25.4:.1f} mm)"
    )
