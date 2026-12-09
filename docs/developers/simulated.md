# Simulated devices

Every role has a simulated device in its subpackage: `SimulatedCamera`,
`SimulatedFileCamera`, and `SimulatedFocusDrive` in `cameras`, `SimulatedLight` in
`lights`, `SimulatedStage` in `stages`, `SimulatedHub` in `hubs`, and `SimulatedPrinter`
in `printers`. They behave like real devices: moves take time and can be stopped,
captures take the exposure time, and focus drives hit limits. They pass the same contract tests (`tests/contracts/`) as the real
drivers, so code that works against a simulation should work against the hardware.
`SimulatedPrinter` keeps each batch it prints in `printer.printed`, with its cut mode;
`load(media)` swaps the media, and `load(None)` empties it, so `print()` raises
`PrintError`. Its default takes bilevel images only, like the lab's label printer; pass
`capabilities=` to simulate a grayscale or colour printer.
`SimulatedFileCamera(bulb=True, auto_iso=True)` starts with `exposure_time` and `iso`
reading as `None`, like a DSLR at Bulb and Auto ISO. `SimulatedCamera(color=True)` acts
like a colour camera with a `BayerRG` mosaic: it also offers `RGB8`, `BayerRG8` and
`BayerRG16`, starts in `RGB8`, and offers `balance_ratio_red` and `balance_ratio_blue`,
which tint its frames. With `auto=True` it also offers `BalanceWhiteAuto`, starting at
`Continuous`, which evens its tint out. (A real colour camera may open in a Bayer format:
the CM3-U3-31S4C does.)
`SimulatedCamera(auto=True)` offers `ExposureAuto` and `GainAuto` (`Off` or `Continuous`)
under their GenICam names, starting at `Continuous`. While one is on, `exposure_time` or
`gain` is read-only and changes a little from frame to frame, as the frame metadata shows.
As on real cameras, exposure is adjusted first, so with both on, gain stays at its minimum;
turn `ExposureAuto` off to see gain move. `SimulatedCamera(sensor_size=(w, h))` reports a
sensor larger than its frames, like a camera that crops (the IDS U3-36P0XCP does).
Both simulated cameras take `pattern="chart"`, a test chart with detail down to single
pixels for checking previews by, and `focus=SimulatedFocusDrive(sharp_at=...)`, which
blurs the image by the lens's distance from sharp. `host_crop` previews a camera of
your own by cropping its frames, as the simulated ones do; see
[Developing off the rig](../cameras/preview.md#11-developing-off-the-rig).

`el-devices simulate` runs each one through a few operations, which is a quick way to
check an install.
