# 2026-12-09: VIS-NIR hardware checks

The first checks of the VIS-NIR MISHA system after naming its bridge and flashing
firmware 2.1.0 built for the VIS-NIR set.

## Setup

- Panel: `MISHA_VISNIR_bc4a3981` (product string `MISHA LED Panels (VIS-NIR)`),
  firmware 2.1.0, hardware 1.1, on its 9 V 4 A supply.
- Host: MacBook Pro, macOS. The panel was on port 7 of an Acroname USBHub3p, at
  `/dev/cu.usbserial-21310`.
- Bridge named and firmware flashed on 2026-12-08 (Arduino IDE).

## Results

- **The first run was dark.** No band lit, but the board answered `ID` and acknowledged
  every command. The supply cable wasn't fully seated in the jack. Seated, every band
  lit. So the board runs on USB power and the 9 V only lights the LEDs.
- `el-devices discover` listed the panel under `misha-visnir`, model `MISHA VIS-NIR`.
- `el-devices misha` read back every band at 25%. Without `--visnir`, given the port,
  it refused the panel and said to add `--visnir`.
- `pytest -m hardware tests/test_misha_hardware.py`: 26 passed, 32 skipped. The skips
  were the original set's tests (no original panel attached) and its UV bands.
- **Band positions, checked by eye**, each band lit at 25% in turn:

    - Each band from 420 to 940 nm lit the expected colour at the same position on both
      boards, in order.
    - `1040nm`, seen through a phone camera, lit two positions per board.
    - `white` lit the white LED on both boards.
