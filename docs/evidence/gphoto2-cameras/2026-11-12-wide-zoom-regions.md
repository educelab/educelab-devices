# 2026-11-12: zoom regions wider than a quarter of the frame

A review of how the driver previews wide regions, and the change that followed.

## Setup

- Camera: Nikon Z7 II, image area FX. Host not recorded.

## Results

The driver zoomed regions wider than 0.25 of the FX width and showed their middle for a
short while; the maintainer ruled that out, and the driver now crops such regions from the
unzoomed image on the host. The rule is on the page, under
[Live view](../../hardware/gphoto2-cameras.md#live-view).
