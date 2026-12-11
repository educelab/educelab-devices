# 2026-12-03: timing contract on macOS (cm3-exposure_20261120)

The timing contract and the hardware tests on the five CM3-U3-50S5Ms and the IDS.

## Setup

These runs used the lab Mac (macOS 27.2.1, Python 3.12.15, Aravis 0.8.36, Spinnaker 4.4.0.246 and its
GenTL producer): five CM3-U3-50S5M and the IDS on one Acroname hub. They were aimed at a 75 % Spectralon lit by the
XLC2's white channel (0.03 for the CM3s, 0.15 for the IDS), gain at minimum. [V for each
point]

## Results

- **The timing contract passed** on all five 50S5Ms and the IDS through Aravis.

    - It covered exposures to 2 s kept by node and by signal, free-running and triggered, under `AUTO`
        and a held rate, through pixel-format, trigger and throughput-limit writes.
    - Signal stayed within 3 % across mode history.
    - The CM3-U3-31S4C wasn't run (it passed on 2026-12-08, above).
- **`pytest -m hardware`:** the 50S5M `0135D4E2` (`20305122`) passed 40 through Aravis,
    41 through Spinnaker and 40 through GenTL (FLIR's producer). The IDS passed 39.

    - The only failure, the 12-bit layout check on the 50S5M, came from the featureless target:
        Mono12Packed differed from Mono16 by exactly its frame-to-frame noise.
    - The check now skips when the scene has too little detail, as the two preview region-position
        checks already did.
- **A frame in flight when the exposure was shortened** carried the new exposure past
    `not_before` (56 ms to 2 ms). Fixed; see [exposure.md](../../cameras/exposure.md).
- **A lowered throughput limit silences a CM3** for up to about 40 frame periods
    ([spinnaker.md](../../hardware/spinnaker.md#hazards)).
- **Preview by hand** (`el-devices preview`, both cameras): exposure kept through zoom
    and pan, the rate recovered after short exposures, and there was no stutter.
