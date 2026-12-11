# Frames

A frame camera's `capture_frame()` returns a `Frame`: the image as a numpy array in `frame.pixels`, its `pixel_format`, when it was exposed (`frame.timestamp`), and what it was taken with (`frame.metadata`).

## Pixel values

Frames with more than 8 bits per value come as `uint16`. Packed formats are unpacked, with
the bits in the low end. `frame.metadata["bit_depth"]` is the format's depth. `frame.metadata["full_scale"]` is the value a saturated pixel reads: any pixel at or above
it is clipped. The two can disagree where the camera saturates below the format's top. A 10- or
12-bit format runs from 0 to 1023 or 4095, but the CM3's `Mono16` holds 12 bits at the
top and saturates at 65504.

## Black level

`frame.metadata["black_level"]` is what a dark pixel reads in the frame's format. `black_level_source` says where that came from. Both are `None` when the camera doesn't know.

Subtract the black level before comparing signal: `pixels - black_level` is proportional to exposure
and gain. GenICam cameras read it from their `BlackLevel` node through a rule measured
for each model (`"chunk"` from the frame's chunk data, else `"node"`), so a model that
hasn't been through onboarding reports `None`.

It's the pedestal the camera adds, not a dark frame. The measured cameras add more at
high gain (a CM3 at 48 dB adds up to about 700 counts in `Mono16`), and a CM3's black
clamp makes long exposures at high gain unpredictable (see
[Spinnaker cameras, Black level](../hardware/spinnaker.md#black-level)). For YCbCr frames it is the luma's black level.

## Layout and color

Frames come in the camera's layout; the library never converts color:

- Mono and Bayer formats are `(height, width)`. A Bayer frame is the raw mosaic, and
  `frame.metadata["color_filter"]` names it (`"BayerRG"` and so on). In every other
  format it's `None`, so it tells you whether a frame needs demosaicing. Demosaic it yourself.
  OpenCV's pattern names are shifted, so `"BayerRG"` is `cv2.COLOR_BayerBG2RGB`.
- `RGB8` is `(height, width, 3)` in R, G, B order.
- `YCbCr8_CbYCr` is `(height, width, 3)` in Cb, Y, Cr order, and `YCbCr422_8_CbYCrY` is
  `(height, width, 2)`: Y in channel 1, and Cb and Cr taking turns in channel 0, like
  OpenCV's `UYVY` (`cv2.COLOR_YUV2RGB_UYVY` converts it). Both use Y from 16 to 235.

## Timestamps

`frame.timestamp` is an aware `datetime` in host time. Which moment of the exposure it marks varies by camera; the camera's hardware notes say.

`capture_frame(not_before=...)` rejects frames with an earlier timestamp. Use it with free-running cameras. Pass the moment a light changed or a stage arrived, and the capture skips frames exposed before it.

On Windows before Python 3.13, `datetime.now()` and `time.time()` tick every 15.6 ms,
so a `not_before` taken from them can be up to 15.6 ms early, letting through a frame
exposed that much before the request. Python 3.13 and later don't have this problem.

## Metadata

GenICam cameras record what each frame was taken with, and what the capture skipped to get it. [Frame metadata](genicam.md#frame-metadata) lists the keys.

Next: [Live preview](preview.md) for framing and focusing, or [GenICam cameras](genicam.md) for what those cameras share.
