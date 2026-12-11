# 2026-12-09 and 10: VIS-NIR hold tests and band brightness

Holds of 1040 nm and white, watched with a camera to see whether the LEDs stay lit, and
a comparison of the near-IR bands' brightness on Spectralon. No temperature reading was
taken; that is [#82](https://github.com/educelab/educelab-devices/issues/82).

## Setup

- Panel: `MISHA_VISNIR_bc4a3981`, firmware 2.1.0, hardware 1.1, on its 9 V 4 A supply.
  Room temperature, not recorded. No fan fitted.
- Camera: IDS U3-36PxXCP-M through Aravis (`AravisCamera`), Mono8, gain 0, on a MacBook
  Pro running macOS.
- Holds: the camera faced the panel, with both boards in view. Runs 1 and 2 had the lens
  wide open. From run 3 it was stopped down with ND gel in front of the lens (one
  layer; three from run 7). The gel barely attenuates 1040 nm.

## Method

- Light one band at a level, then capture a frame about once a second for the hold.
- Find each LED in the first lit frame, and sum the light in a box around it, minus a
  dark frame. Each LED's output is relative to its own first five frames.
- A **dropout** is a frame where an LED gave less than 90% of its starting light. Save
  every such frame.
- Ask the panel `STATE` with every frame.
- Below 100%, expose for 1/60 s or a multiple, so each frame covers whole cycles of the
  ~60 Hz PWM. At 100% the drive is steady, so short exposures work (checked down to
  95 µs).
- The camera core rejects incomplete frames, so a dropout isn't a transfer fault. A
  25% control (run 1) stayed within 1% throughout.

## Holds

LEDs are named as the camera saw them. Each 1040 nm run tracked four LEDs (two per
board), each white run two (one per board).

| Run | Start | Band and level | Hold | Camera | Result |
|---|---|---|---|---|---|
| 1 | 12-09 14:20 | 1040 nm at 25% | 2 min | wide open, 1/60 s | Every LED within 1%. The control. |
| 2 | 12-09 14:24 | 1040 nm at 100% | 2 min | wide open, 1/60 s (cores saturate) | First dropout at 33 s, on the right board. All four LEDs dropping out by about 55 s. Started warm, straight after run 1. |
| 3 | 12-09 14:46 | 1040 nm at 100% | 2 min | stopped down and gel, 100 µs | First dropout at 48 s. Every dropout read 0%: the LED was fully off. Lit output dimmed smoothly to about 96.5%. |
| 4 | 12-09 14:56 | 1040 nm at 75% | 2 min | stopped down and gel, 1/60 s (cores saturate) | No dropouts. Lowest frame 98.3%. Started after 8 minutes off. |
| 5 | 12-09 15:08 | 1040 nm at 75% | 5 min | as run 4 | First dropout at 135 s on the right board's right LED, its left LED from 235 s. The left board never dropped out. |
| 6 | 12-09 15:24 | white at 100% | 5 min | stopped down and gel, 63 µs | The right board's white dropped out from 127 s, then in 10–17% of frames, visibly flickering. The left board's first dropout was at 297 s. Lit output dimmed to about 97.5%. |
| 7 | 12-09 16:20 | white at 60% | 20 min | three gel layers, 1/60 s (cores saturate) | No dropouts on either board. Both ended within 0.5% of their start. |
| 8 | 12-10 09:14 | white at 70% | 20 min | as run 7 | No dropouts on either board. Lowest frame 99.5%. Started after the panel was off overnight. |

`STATE` reported the set level in every frame of every run.

Why the dropouts are the drivers' thermal shutdown and not the camera or supply:

- the 25% control was steady;
- each LED dropped out on its own, so it isn't the shared supply;
- unsaturated dropouts read 0%, an LED fully off, as the STCS2A does at 155 °C;
- dropouts came sooner at higher dissipation, and later after the panel had cooled.

## Band brightness on Spectralon

On 2026-12-10, the camera was turned to a 99% Spectralon disc on a wall, lit by the
panel, with the room dark and no gel. Each band at 100%, exposure set so a patch at the
disc's centre read about 165 of 255, with a dark frame subtracted:

| Band | Exposure | Signal per ms | 1040 nm needs this much longer |
|---|---|---|---|
| 730 nm | 94 ms | 1.76 | 4.9× |
| 850 nm | 32 ms | 5.18 | 14.5× |
| 940 nm | 31 ms | 5.36 | 15.0× |
| 1040 nm | 447 ms | 0.36 | — |
| white | 106 ms | 1.55 | 4.3× |

An earlier pass aimed at the panel itself (2026-12-09, through one gel layer) gave at
least 3×, 11× and 14×: the shorter bands saturated even at the camera's shortest
exposure, so those were lower bounds.

### Scaled to the Nikon Z 7II

The PGS Spectral captures of 2026-11-05 (Nikon Z 7II, f/11, ISO 400, 60 mm, the
original panel `MISHA_2108d7a8`, every band at 100%) used 250 ms at 730 nm, 167 ms at
850 nm and 250 ms at 940 nm. Scaling each by the ratios above gives 1.2 s, 2.4 s and
3.8 s for 1040 nm.

The Nikon loses sensitivity toward the infrared faster than the IDS camera. From 850 nm
to 940 nm, its white-reference signal per ms fell about a quarter more than the IDS
camera's. If it keeps falling that way to 1040 nm, a 1040 nm capture needs about 2–5 s,
depending on how bright the target should read. This is an estimate: the panels differ, and the
Nikon's response at 1040 nm wasn't measured.
