# 8. FPS (Frames Per Second)

> FPS is how many frames are displayed in one second.

## Introduction

Why does one video look smooth and another look choppy? The answer is **FPS**: how many frames are shown every second.

## What is it?

**FPS (frames per second)** is **how many frames are displayed in one second**.

| FPS | Meaning |
|---|---|
| 1 FPS | 1 frame per second |
| 30 FPS | 30 frames per second |
| 60 FPS | 60 frames per second |
| 120 FPS | 120 frames per second |

## Why is it needed?

- Higher FPS = smoother motion.
- But higher FPS also means more frames, more pixels and more numbers to process and store.

## How does it work?

If a video has **30 FPS**, the screen shows **30 separate images every second**. Our eyes blend them together, so it looks like continuous movement.

How much data that is for a 1920 × 1080 video at 30 FPS:
- 1 frame ≈ 6.2 million numbers (pixels × 3 RGB)
- 1 second = 30 frames ≈ **186 million numbers**

That's why video needs a [GPU](02-gpu.md).

## Flow diagram

One second of a 30 FPS video:

```mermaid
flowchart LR
    subgraph SEC["1 second = 30 frames, one every 33 ms"]
        direction LR
        F1["Frame 1<br/>0 ms"] --> F2["Frame 2<br/>33 ms"] --> F3["Frame 3<br/>67 ms"] --> DOTS["…"] --> F30["Frame 30<br/>967 ms"]
    end
```

## Runnable example

FPS turns into a time budget per frame. This prints the budget and the data rate for common frame rates, then works out the robot's numbers: 240 Hz physics, 24 decisions a second and a 12 fps video view.

Standard library only · [how to run the examples](README.md#running-the-examples)

```python
import math

for fps in (24, 30, 60, 120):
    numbers = 1920 * 1080 * 3 * fps
    print(f"{fps:>3} FPS: a frame every {1000 / fps:4.1f} ms, {numbers / 1e6:5.1f} million numbers a second at 1920 x 1080")

physics_hz, control_hz = 240, 24
tick_ms = 1000 / control_hz
print(f"robot: {physics_hz // control_hz} physics steps per decision, a decision every {tick_ms:.1f} ms")
render_ms = 54                                        # drawing one 480 x 360 video frame on the server's CPU
ticks = math.ceil(render_ms / tick_ms)
print(f"one video frame takes {render_ms} ms = {ticks} ticks -> the video view runs at {control_hz // ticks} fps")
```

Output:

```text
 24 FPS: a frame every 41.7 ms, 149.3 million numbers a second at 1920 x 1080
 30 FPS: a frame every 33.3 ms, 186.6 million numbers a second at 1920 x 1080
 60 FPS: a frame every 16.7 ms, 373.2 million numbers a second at 1920 x 1080
120 FPS: a frame every  8.3 ms, 746.5 million numbers a second at 1920 x 1080
robot: 10 physics steps per decision, a decision every 41.7 ms
one video frame takes 54 ms = 2 ticks -> the video view runs at 12 fps
```

A frame that takes longer than one tick (54 ms against 41.7 ms) uses two, so the video view runs at half the control rate.

## Real-world use cases

- Movies (often 24 FPS)
- Standard video (30 FPS)
- Gaming and smooth video (60–120 FPS)
- Slow-motion video (recorded at high FPS)

## In our project

### Vision-RL Pick-and-Place

**Used: the robot project runs at several rates, each chosen for its job.**

| What | Rate | Why |
|---|---|---|
| Physics | 240 steps a second | Small steps keep contacts (fingers on the cube) stable |
| Control: the policy decides, the browser gets a state | **24 a second** (every 41.7 ms) | 10 physics steps per decision |
| Video view | 12 fps | Drawing a 480 × 360 frame takes 54 ms, more than one tick |
| AI camera inset | Up to 6 fps (about 2.7 measured) | Only while someone watches; the page acknowledges each frame |
| 3D view | The screen's own rate (for example 60 fps) | The browser smoothly interpolates between the 24 states a second |
| README demo | 24 fps (MP4), 15 fps (GIF) | A smaller GIF |

On a slow connection the rate drops instead of the delay growing: the server only sends the newest state or frame, and only a few ahead of what the page has acknowledged.

```text
240 Hz physics → 24 Hz control and states → browser draws at 60 fps (interpolated)
```

Code: [`default.yaml`](../projects/vision-rl-pickplace/config/default.yaml) (`sim:`, `remote.stream_fps`, `autopilot.camera_fps`), measurements in [Remote control](../projects/vision-rl-pickplace/docs/remote-control.md)

### Telugu Voice AI Assistant

**Not used yet.** Our project works with voice and text only, so it doesn't process video yet.

---

**Previous:** [← Frame](07-frame.md) · [Home](../README.md) · **Next:** [NLP →](09-nlp.md)
