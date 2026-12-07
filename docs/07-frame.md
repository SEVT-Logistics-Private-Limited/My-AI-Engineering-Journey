# 7. Frame

> A frame is a single individual image inside a video.

## Introduction

When you pause a video, the picture you see on screen is one **frame**.

## What is it?

A **frame** is a **single individual image inside a video**.

| Image | Frame |
|---|---|
| One photograph on its own | One image that is part of a video |

## Why is it needed?

Frames are the building blocks of video. AI models that understand video usually look at selected frames, because each frame is just an image they can process.

## How does it work?

- A video is a sequence of frames.
- Each frame is an image, so it's made of pixels, and each pixel has RGB values.
- Frames are shown one after another at a fixed speed, measured in [FPS](08-fps.md).

## Flow diagram

```mermaid
flowchart LR
    subgraph V["Video"]
        direction LR
        F1["Frame 1"] --> F2["Frame 2"] --> F3["Frame 3"] --> F4["Frame 4"] --> FN["..."]
    end
    F1 --> I["Each frame is an image"] --> P["Pixels"] --> R["RGB values"]
```

## Real-world use cases

- Taking a screenshot (a single frame) from a video
- Thumbnails on YouTube
- AI video analysis: picking a few frames per second to analyse

## In our project

### Vision-RL Pick-and-Place

**Used: the robot sees the world one frame at a time.**

- **Each control step, one camera frame** (colour + depth) goes through perception, which finds the cube in that frame alone ([Image](04-image.md#vision-rl-pick-and-place)).
- **When the arm hides the cube in a frame**, there is nothing to detect. A state estimator keeps tracking it from the joint sensors and the gripper width until the cube is seen again.
- **The page's "AI camera" inset** shows the frames the AI acts on, sent a few times a second while someone watches.
- **The README's demo** is built frame by frame: each frame of the page is rendered on a virtual clock and saved as a PNG, then the frames are joined into the GIF and MP4.

```text
Frame t → find the cube → seen? → yes: update its position
                                → no (the arm hides it): keep tracking from the arm's own sensors
```

Code: [`perception.py`](../projects/vision-rl-pickplace/src/pickplace/perception.py) (`detect`, the state estimator's `update`), [`render_replay.js`](../projects/vision-rl-pickplace/scripts/render_replay.js)

### Telugu Voice AI Assistant

**Not used yet.** Our project works with voice and text only, so it doesn't process video frames yet.

---

**Previous:** [← Video](06-video.md) · [Home](../README.md) · **Next:** [FPS →](08-fps.md)
