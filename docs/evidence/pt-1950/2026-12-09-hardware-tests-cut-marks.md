# 2026-12-09: hardware tests with cut marks

The hardware tests again, after `CutMode.MARKS` was added.

## Setup

- Printer: Brother PT-1950, unit `A6G180619`, 12 mm white laminated tape.
- Host: macOS, Python 3.15. Same tape as [2026-12-07](2026-12-07-hardware-tests.md).

## Results

27 passed, 2 skipped (the same two). The `marks` batch came out as one strip with two short
dashes before each of its two labels, the first in the leader and the second in the gap
between them, and one cut after the last. The other strips were unchanged.
