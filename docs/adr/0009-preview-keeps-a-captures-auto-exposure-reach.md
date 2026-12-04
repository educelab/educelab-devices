# Preview keeps a capture's auto-exposure reach

The `throughput_limit` a caller sets is a ceiling: the driver may run the link below it, never above, in captures and in preview. Under auto exposure with `frame_rate = AUTO`, a CM3's rate is switched off, so the period follows the exposure the camera picks. In preview the driver lowers the limit until auto exposure can reach as long an exposure as in a capture. A held `frame_rate` is how a caller chooses speed instead. We chose this because the CM3's auto exposure stops at its `ExposureTime` maximum, which the frame rate, the image and the limit all set. Under the camera's own automatic rate, a decimated pgs-scan preview held auto exposure to 14.11 ms in a dim room, where a capture reached 124.03 ms. With the rate off, the maximum goes as line width over the limit, so preview at the limit set × its width ÷ the capture's matches a capture: about half at 2×2. Resizing the image with the rate off also made the camera raise its own limit, as far as the maximum, past a rig's link budget (2026-12-04).

The driver sets that limit, raising it where the camera chose a lower one: a resize with the rate off sets the CM3's limit to a value of its own choosing, 176.96 MB/s one day and 37.92 the next, and a fit that only lowered stayed at 37.92 whatever limit was set. It scales by the width ratio rather than measuring the maximum at both images: the rig showed the product follows line width across decimation and regions within 5 %, and a ratio needs no trip back to the capture image when auto exposure comes on mid-preview.

## Considered Options

- **Hold the limit set and promise less**: preview runs faster, but in a dim room auto exposure reaches half of what a capture does, so a value read or locked in preview isn't the capture's.
- **No decimation under auto exposure**: matches exactly, but gives up what makes preview cheap.
- **Fall back to whole frames when the limit is at its minimum**: preview would switch modes on its own at the bottom of the range. A caller who needs an exact match there asks for no `max_size` or `min_size`.
- **Lower the limit whenever auto exposure sits at its ceiling, and raise it back for short exposures**: reaches the longest exposure the camera allows without losing speed, but it changes captures as well as preview and stalls the camera at each lowering. An app that wants it can lower `throughput_limit` itself.
- **Measure the maximum at the capture and preview images and scale by their ratio**: needs no model, but auto exposure switched on mid-preview needs a trip back to the capture image to measure (a restart, and frames gone for 1.45 s on the rig).
- **Only lower the limit**: leaves preview at whatever lower limit the camera chose on the resize, with more reach than a capture and fewer frames.

## Consequences

- Under auto exposure, a decimated CM3 preview runs at about half the frame rate the limit would allow in a bright scene.
- Lowering a CM3's limit silences it for a few frame periods, so starting or resizing such a preview takes longer.
- During preview, `throughput_limit` can read lower than the one set; stopping puts it back.
- Under auto exposure, the limit sets how long a CM3 can expose, in captures too: a lower limit reaches longer.
