# 6. Video

> A video is a collection of images played continuously.

## Introduction

If you understand images, you already understand most of video. A video is simply many images shown one after another, fast enough that our eyes see movement.

## What is it?

**Video** is a **collection of images (frames) played continuously**.

| Term | Meaning |
|---|---|
| Image | One photograph |
| Frame | One image inside a video |
| Pixel | One tiny square of an image (images are made of millions of them) |
| Video | A collection of frames played continuously |

## Why is it needed?

Understanding how video is stored explains why videos are so large, and why video needs a GPU.

## How does it work?

### How is a video stored inside a computer?

A video is broken down into frames, each frame into pixels, and each pixel into RGB values. So in the end, a video is just numbers.

![Six frames from a one-second video](images/video-frames.png)

## Flow diagram

```mermaid
flowchart LR
    A["Video"] --> B["Frames"] --> C["Pixels"] --> D["RGB values"]
```

## Runnable example

A video is an array of frames. This builds a 2-second clip with NumPy, takes one frame out of it, and works out the raw size of one second of Full HD video.

Needs NumPy · [how to run the examples](README.md#running-the-examples)

```python
import numpy as np

fps, seconds, height, width = 30, 2, 120, 160
video = np.zeros((fps * seconds, height, width, 3), dtype=np.uint8)   # frames x height x width x RGB
for t in range(len(video)):                                            # a red square moving right
    x = 10 + 2 * t
    video[t, 50:70, x:x + 20] = (255, 0, 0)

print("video shape:", video.shape)
print(f"{video.shape[0]} frames, {video.size:,} numbers, {video.nbytes / 1e6:.1f} MB raw")
frame = video[45]                                                       # one frame is just an image
print("frame 45:", frame.shape, "| the square starts at column", int(np.argmax(frame[60, :, 0] > 0)))

full_hd = 1920 * 1080 * 3 * 30
print(f"1 s of raw 1920 x 1080 video at 30 FPS: {full_hd / 1e6:.1f} million numbers ({full_hd / 1e6:.1f} MB)")
```

Output:

```text
video shape: (60, 120, 160, 3)
60 frames, 3,456,000 numbers, 3.5 MB raw
frame 45: (120, 160, 3) | the square starts at column 100
1 s of raw 1920 x 1080 video at 30 FPS: 186.6 million numbers (186.6 MB)
```

Raw video is large (186.6 MB for one second of Full HD), which is why video is compressed and why AI systems often look at a sample of frames rather than every one.

## Real-world use cases

- YouTube, Netflix and other streaming
- CCTV and security cameras
- Video calls
- Self-driving cars (cameras record video all the time)

## In our project

### Vision-RL Pick-and-Place

**Used: the live demo shows the simulation in your browser, in one of two ways.**

| | Video view (fallback) | 3D view (default) |
|---|---|---|
| What the server sends | Pictures: 480 × 360 JPEG frames, 12 a second | What moved: the pose of every robot link and of the cube, 24 times a second |
| Data per viewer | About 119 KB/s (1 Mbit/s) | About 21 KB/s (0.17 Mbit/s) |
| Who draws the picture | The server's CPU | The browser, with three.js |
| Sharpness | Fixed at 480 × 360 | The viewer's own screen |

Sending *what moved* instead of *what it looks like* cut the data about six times and made the picture as sharp as the screen. The video view remains for browsers without WebGL.

The README's demo is a video too, made without a screen recorder: logged sessions are played back through the real page on a virtual clock, one frame at a time ([`render_replay.js`](../projects/vision-rl-pickplace/scripts/render_replay.js)).

```text
Video view: simulation → render a frame → JPEG → WebSocket → browser shows the picture
3D view:    simulation → link poses → WebSocket → browser draws the robot (three.js)
```

Details: [Remote control](../projects/vision-rl-pickplace/docs/remote-control.md)

### Telugu Voice AI Assistant

**Not used yet.** Our project works with voice and text only, so it doesn't process video yet.

---

**Previous:** [← Image Resolution](05-image-resolution.md) · [Home](../README.md) · **Next:** [Frame →](07-frame.md)
