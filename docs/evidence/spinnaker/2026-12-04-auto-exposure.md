# 2026-12-04: auto exposure checks on the rig (#59)

Three rounds of checks on one camera (issue [#59](https://github.com/educelab/educelab-devices/issues/59)) behind the auto exposure notes in [Exposure limits](../../hardware/spinnaker.md#exposure-limits). Newest round first.

## Setup

- Camera: CM3-U3-50S5M `0135BAD4` (20298452, as Aravis lists it in hex), through Aravis. Firmware not
    recorded.
- Host: Fedora Asahi, aarch64.
- Mono16, dim room, the same scene throughout.

## Results

- **Third round.** Preview sets its limit under auto exposure:

    - **The contract case passed** at 180.86 MB/s: the limit 88.48 in preview (35 steps of
        2.528), preview 217.23 ms against 216.89 free-running. At 80.38: 37.92 in preview,
        506.75 ms against 487.76, since the step below 40.19 is 37.92.
    - **A region (0.25, 0.25, 0.5, 0.5):** the limit 38.40, the step at or below
        40.45 for 1232 × 1026; 503.42 ms against 487.76.
    - **`pytest -m hardware` through Aravis:** 41 passed, 0 failed, 5 skipped, both
        region tests among the skips on the dim scene.
    - Not yet run through Spinnaker or GenTL, nor on a CM3-U3-31S4C.
- **Second round.** The limit was scaled by width but only lowered:

    - **The contract case passed** at 80.38 and 180.86 MB/s: free-running 487.76 and
        216.89 ms, preview 506.75 ms both times, each settled after 9 frames (3.6-7.7 s).
        The limit read 37.92 in preview both times, the camera's own choice, and was back
        after stopping.
    - **Auto exposure switched on mid-preview:** 0.02 s, first frame 0.04 s later,
        settled at 506.75 ms.
    - **A region (0.25, 0.25, 0.5, 0.5) without decimation:** Width 1232, the limit at
        38.40 (the camera's again; the driver's would be 40.45), maximum 503.42 ms against
        a capture's 487.76.
    - **`open()`** brought back 80.38 after a decimation write left it, and couldn't
        after a `Width`/`Height` write had raised it to 195.94 before the process died: it
        held 190.91, what it found.
    - **`pytest -m hardware` through Aravis:** 42 passed, 1 failed, 3 skipped. The
        region-move test failed at correlation 0.77 on a nearly flat dim frame. The region
        tests skip a region a second capture doesn't match.
- **First round.** The limit was fitted from maximum × limit read at the capture
    geometry and in preview:

    - **Preview reached a capture's auto exposure:** 506.75 ms in a 2×2 preview at
        37.92 MB/s against 487.76 ms free-running at 80.38. The limit was back at 80.38
        after stopping.
    - **The fit ignored the limit set:** from 180.86 MB/s it also landed at 37.92 instead
        of about 88, reaching 506.75 ms against a capture's 216.89 ms. The decimation write
        set 37.92 itself, and the fit only lowered the limit.
    - **Auto exposure switched on mid-preview:** settled at 506.75 ms, with frames gone
        for 1.45 s after the switch, because the preview was rebuilt.
    - **Auto exposure switched off:** kept 487.76 ms with the rate off; ten frames' signal
        matched the frame before within 0.1 %.
    - **A manual 2 s exposure in a 2×2 preview:** kept at 1999.7 ms, the limit at
        37.92 MB/s in preview and 80.38 after.
    - **First preview frame** after a 2×2 preview starts under auto exposure: 1.2-4.1 s.
        A lowered limit silences the camera for a few frame periods ([Hazards](../../hardware/spinnaker.md#hazards)).
