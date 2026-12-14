# 2026-12-14: VIS-NIR white driver temperature at 70%

Three holds of white at 70%, reading the white position's STCS2A (and the resistor
beside it) with a handheld IR thermometer, to find how much margin 70% leaves as a
working light. This is check 1 of
[#82](https://github.com/educelab/educelab-devices/issues/82). No camera watched for
dropouts.

## Setup

- Panel: `MISHA_VISNIR_bc4a3981` (the lab's only VIS-NIR panel), firmware 2.1.0,
  hardware 1.1, on its 9 V 4 A supply. No fan fitted. Mounted in an open room at
  22–23 °C, read from the back of the boards.
- Host: MacBook Pro, macOS 27.2, Python 3.12, through `MishaVisNirLight`. A scratch
  script lit white at 70%, prompted for readings every 5 minutes, and turned the panel
  off at the end. The script and its CSV logs weren't kept in the repo.
- Thermometer: Fluke 62 Max, distance-to-spot 10:1, emissivity at its default
  (**assumed** 0.95, not checked). Held almost touching the board.
- Parts read, on both boards: U3_LEDs_395, the STCS2A for position 3 (white on a
  VIS-NIR board), and R39, the 120 Ω resistor beside it. The silkscreen names each
  driver block after the band its position drove on the original panels.

## Board, as built

From a photo of the back of a board and the RIT schematic (rev 1.1, sheet 5, "Current
Driver"):

- The driver is an STCS2ASPR in a PowerSO-10. Its heat slug (pin 11, ThPad) is soldered
  to ground copper, which shows as tinned pads above and below the package.
- R1, marked `R200`, is 0.2 Ω, as the bill of materials says.
- R39 (120 Ω, marked `1200`) and D2 (BAT46W) feed the driver's own VCC pin from the
  supply, filtered by C2 (0.47 µF). The LED current doesn't pass through them. The LED
  string runs from the supply to DRAIN, and the current returns through R1.
- So R39 carries only the driver's supply current and can't heat itself much. When it
  reads hot, the heat is conducted from the driver through the copper.

## Results

Readings in °C. "Main" is the board with the Nano.

| Run | Start | Lit for | Main | Second | What was read |
|---|---|---|---|---|---|
| 1 | 09:41, from cold, room 23.0 | 0 | 21.2 | 21.2 | chip, unlit |
| | | 5 min | 32.5 | 32.8 | chip; the second board varied, sometimes 35–36 |
| | | 10 min | 33 | 34 | chip |
| | | 15 min | 33 | 35 | chip; 45–50 on both with the gun turned sideways |
| | | 20 min | 33 / 40 | 35 / 45 | chip, gun upright / sideways |
| 2 | 10:10, room 22.2 | 0 | 22.3 | 22.3 | chip, unlit |
| | | 5 min | 71 | 70 | R39. Stopped here. |
| 3 | 10:22, still warm from run 2, room 22.2 | 0 | 28.9 | 28.8 | chip, unlit |
| | | 5 min | 48 / 75 | 52 / 76 | chip / R39, aimed by the laser |
| | | 10 min | 82 | 81.5 | chip, aimed by lining up the gun's body with a corner of the chip |
| | | 15 min | 84 | 82.7 | chip, as at 10 min |
| | | 20 min | 83 | 83 | chip, as at 10 min |

What they show:

- **Aimed by its laser, the gun misses most of the chip.** Runs 1 and 3 (5 min) read
  the chip at 33–52 °C, below R39 beside it, and the reading changed with how the gun
  was held. Lined up by the gun's body, the chip read about 82 °C. The laser and the
  sensor don't point at the same spot this close.
- **The readings are a floor, not the junction temperature.** Even lined up, the spot
  probably took in some of the tinned pads, which read low. The junction is hotter
  than 83 °C. How much hotter wasn't measured.
- **The drivers settle within about 10 minutes at 70%.** From 10 to 20 minutes in run 3,
  both boards stayed between 81.5 and 84 °C.
- **The two boards ran within about 1.5 °C of each other** at every reading, so these
  runs don't show which board's driver runs hotter.

## Which board dropped out first in the earlier holds

In the [hold tests of 2026-12-09 and 10](2026-12-09-visnir-hold-tests.md), the board
that dropped out first was the "right" one as the camera saw it. The maintainer
recalls that this was the main board, the one with the Nano. The panel has been
remounted since, so this is from memory (**assumed**).
