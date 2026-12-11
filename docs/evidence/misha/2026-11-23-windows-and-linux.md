# 2026-11-23: panels on Windows and Linux

The first checks of MISHA panels away from macOS: port names, permissions, the Windows
driver, naming, and a panel with its supply off.

## Setup

- Panel on Windows: `MISHA_5d5bbef1` (original set), with Silicon Labs' CP210x driver.
    Its 9 V supply was off for the supply check.
- pyserial 3.5.
- The Windows and Linux machines weren't recorded.

## Results

- **Linux**: the port was `/dev/ttyUSB<n>`. `id` lacked `dialout` until a reboot, after
    the user was added to the group.
- **Windows, port description**: with the driver, the port's description is the
    driver's name (`Silicon Labs CP210x USB to UART Bridge (COM<n>)`), not the product
    string.
- **Windows, naming**: a panel named with a hyphen wasn't found by discovery. Renamed
    with an underscore, it was.
- **Windows, supply off**: `MISHA_5d5bbef1` didn't answer at any baud rate, and opening
    failed with "no MISHA answered". Its port still appeared, discovery listed it, and
    its bridge could be renamed.
