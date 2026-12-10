# Several cameras on one rig

This page is for rigs with several [GenICam cameras](genicam.md). It covers sharing a USB link, keeping idle cameras quiet, shooting them together, and what switching modes costs. Each camera keeps the exposure guarantees in [Exposure](exposure.md) whatever the others do.

## Share the link

Cameras on one hub share its upstream link, about 400 MB/s for USB 3 on the lab rigs. A
free-running camera sends every frame whether or not anyone captures. Cap each
camera's `throughput_limit` so the caps add up to about 400 MB/s per link: 80 MB/s each
for five CM3-U3-50S5Ms. The measurements, and how far to go either way, are in
[USB3 Vision, Sharing a USB link](../hardware/usb3-vision.md#sharing-a-usb-link).

- **Set the limit after `pixel_format`.** A CM3 resets its limit to the new format's
  maximum on a format change.
- **Set limits up front, or while exposures are short.** Lowering a CM3's limit silences
  it for up to about 40 frame periods: over a minute at a 2 s exposure and the minimum
  limit. A capture that times out in that time raises `DeviceTimeout` naming the write
  ([Spinnaker cameras, Hazards](../hardware/spinnaker.md#hazards)).
- **The IDS doesn't fit an 80 MB/s share.** Its minimum is 108 MB/s, and at 280 MB/s or
  more beside a streaming camera its frames come in incomplete. Keep it at 240 MB/s or
  below.

## Idle cameras on their trigger

A camera on `trigger = "Software"` sends nothing until it's triggered. Cameras you aren't capturing from then leave the whole link to the others. Switch a camera to `"Software"`
when it goes idle rather than lowering its limit, which silences a CM3 for many frames.
On its trigger, a CM3 whose limit is lowered and raised again with no frame between
makes its next frame too bright. The driver prevents that by writing a triggered
camera's limit with acquisition paused, at about 145 ms per write.

Exposures are kept through the switch, with one exception: the IDS can't expose longer
than about 0.6–0.7 s on its trigger, so switching it with a longer exposure raises
`CommandRejected` and leaves it free-running ([Exposure](exposure.md)).

## Shooting together

On the software trigger, `camera.trigger()` fires a camera now, and its next
`capture_frame()` collects that frame. Fire every camera, then collect. Here `cameras` is a list of cameras already on the software trigger:

```python
for camera in cameras:
    camera.trigger()
frames = [camera.capture_frame() for camera in cameras]
```

Each exposure starts at its camera's `trigger()` call plus the camera's trigger
latency, and each frame's `timestamp` is its own exposure's start.

## What a mode switch costs

Measured on the lab Mac through Aravis (2026-11-23):

| Switch | CM3-U3-50S5M | IDS U3-36PxXCP-M |
| --- | --- | --- |
| `trigger` to `"Software"`, one camera | 180 ms | 323–327 ms |
| `trigger` to `"Off"`, one camera | 95 ms | 96–99 ms |
| Four CM3s to `"Software"` together | 1.3–1.4 s | — |

Most of a switch is stopping acquisition, which waits out the frame in flight, and the
first trigger after it. Four cameras switching together took longer because each
ignored its first trigger. A `throughput_limit` write on a triggered camera adds about
145 ms. Switching frees no bandwidth until it's done, so switch idle cameras before the
shot, not as part of it.
