# 2026-10-29: first hardware run, a broken Z limit switch, and the repair

The manual check and the motion hardware tests on the rig's X-Carve, before and after the Z limit switch was repaired, and again after the PR #21 review fixes.

## Setup

2026-10-29, macOS, X-Controller `XCONTROLLER3HPX2Z`, GRBL 1.1g.

## Results

- `el-devices xcarve status`: banner and alarm lock on open, settings as in [Settings](../../hardware/xcarve-grbl.md#settings), position
    0, 0, 0 in `Alarm`. No motion.
- `el-devices xcarve home`: homed Z, then X and Y, ending at X −699, Y −699, Z −1, as
    predicted. No alarms.
- `el-devices xcarve check`: all six 10 mm moves at 10 mm/s arrived within 0.05 mm.
- `pytest -m hardware` with motion allowed: the first `$H` ended in `ALARM:8` (pull-off
    failed to clear the limit switch).

    - The **Z limit switch had broken** and read as triggered (`Pn:Z`) from then on.
    - The test fixture homed again for each test, and the driver took the late `ok` to the
        failed `$H` as the next one's reply. The driver now drops that late reply.
    - The other motion tests failed with `error:8` (not idle) and moved nothing.
- Recovery: with hard limits on, an unlocked jog alarmed at once (`ALARM:1`).

    - With the switch unplugged, `Pn:Z` cleared. Z was unlocked with `$X` and jogged down
        10 mm, to −9.998.
    - The maintainer then reported the switch fixed.
- Repaired switch: with nothing moving, the Z pin read clear. It showed `Pn:Z` each time
    the switch was pressed by hand. `el-devices xcarve home` then homed to X −699,
    Y −699, Z −1.
- `pytest -m hardware` with motion allowed, after the repair: 11 passed.

    - Homing from near home: 6.6 s.
    - 10 mm at 10 mm/s: X 1.16 s, Y 1.15 s, Z 1.37 s; the extra over 1 s is
        acceleration, slower on Z (`$122` 50 mm/s² against 500).
    - `stop()` 1 s into a 40 mm X move: stopped 10.3 mm in, at −688.725.
    - A 0.5 s Y jog then `stop()`: moved 5.48 mm, deceleration included.
    - A 40 mm X move with a 1 s timeout: cancelled 11.8 mm in, at −687.225.
    - A target past the limit (X +1): refused, nothing moved.
- After the PR #21 review fixes, the same day:

    - `pytest -m hardware` with motion allowed: 11 passed in 22 s.
    - A 0.5 s X jog at 10 mm/s, then `stop()`: stopped 5.0 mm in. The state right after was
        still `Jog`.
    - A move to home + 20 mm sent at once waited for the cancel, then arrived at −679 in
        1.7 s.
    - A move during a running jog: refused with `DeviceBusy`, nothing queued.
    - Ctrl-C 2 s into `el-devices xcarve home`: the driver sent a soft reset, GRBL
        answered `ALARM:6` (reset during homing), and the axis stopped at once.
