# 2026-10-14: flicker and brightness against level and exposure

How steady a band is from frame to frame at each level and shutter speed, and how its
brightness tracks the level set.

## Setup

- Panel: one original panel, firmware 1.0.0 (the PWM code is unchanged in 2.0.0 and
    2.1.0). Which unit wasn't recorded.
- Band: 530 nm.
- Camera: Nikon Z 7II, photographing Spectralon, 10 RAW frames per level and shutter
    speed, from 1/60 s to 1 s.

## What was done

For each level and shutter speed, the frame-to-frame spread of the mean was compared
against the ~1% spread at 100%. With 10 frames, differences under about 1% are within
noise.

## Results

- **100%**: spread 0.7–1.4% at every shutter speed, with no rise at 1/40 s.
- **1/40 s** (about 1.5 PWM periods) flickered most: 18% at 50%, 2.5% at 90%.
- **1/60, 1/30 and 1/15 s** flickered by up to 7% between 50% and 80%.
- **Brightness against level, at 1 s**: 50% gave 51.4%, 90% gave 92.1%, 95% gave 97.8%,
    10% gave 8.4% and 5% gave 2.1%.
- A model of a 60 Hz PWM with 1.8 ms ramps predicted 0.47× at 5%, against 0.42×
    measured.

The limits and the explanation drawn from these are on the page, under
[Brightness and exposure](../../hardware/misha.md#brightness-and-exposure).
