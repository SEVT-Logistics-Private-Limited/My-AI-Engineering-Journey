# 5. Image Resolution

> Resolution is the number of pixels in an image, written as width × height.

## Introduction

Two photos of the same scene can look very different: one sharp, one blurry. The difference is how many pixels each one contains.

## What is it?

**Image resolution** is the **number of pixels present in an image**, expressed as **width × height**.

- It tells you how many pixels an image contains.
- More pixels let the image keep finer details.

## Why is it needed?

- Higher resolution means a sharper, more detailed image.
- But more pixels also means **more numbers** to store and process, so it needs more memory and a more powerful GPU.

## How does it work?

A **1920 × 1080** image has 1920 pixels across (width) and 1080 pixels down (height).

```text
          ←——— 1920 px (width) ———→
    ↑   ┌───────────────────────────┐
    │   │ • • • • • • • • • • • • • │
 1080   │ •                         │
  px    │ •      1920 × 1080        │
    │   │ •                         │
    ↓   └───────────────────────────┘
```

- **1 MP (megapixel) = 1,000,000 pixels**
- 1920 × 1080 = 2,073,600 pixels ≈ **2 MP**
- Each pixel has 3 numbers (RGB), so one 1920 × 1080 image ≈ **6.2 million numbers**

![The same scene at three resolutions](images/resolution.png)

## Flow diagram

```mermaid
flowchart LR
    A["Width (pixels)<br/>× Height (pixels)"] --> B["Total number<br/>of pixels"] --> C["× 3<br/>(R, G, B)"] --> D["Total numbers<br/>the computer stores"]
```

## Runnable example

Resolution decides how many numbers one image holds. This compares our robot camera with HD, Full HD and 4K.

Standard library only · [how to run the examples](README.md#running-the-examples)

```python
resolutions = {"Robot camera": (320, 240), "HD": (1280, 720), "Full HD": (1920, 1080), "4K": (3840, 2160)}
for name, (width, height) in resolutions.items():
    pixels = width * height
    numbers = pixels * 3                                   # R, G, B per pixel, one byte each
    print(f"{name:>12}: {width} x {height} = {pixels:>9,} pixels = {pixels / 1e6:4.2f} MP, "
          f"{numbers / 1e6:4.1f} million numbers ({numbers / 1e6:.1f} MB)")
```

Output:

```text
Robot camera: 320 x 240 =    76,800 pixels = 0.08 MP,  0.2 million numbers (0.2 MB)
          HD: 1280 x 720 =   921,600 pixels = 0.92 MP,  2.8 million numbers (2.8 MB)
     Full HD: 1920 x 1080 = 2,073,600 pixels = 2.07 MP,  6.2 million numbers (6.2 MB)
          4K: 3840 x 2160 = 8,294,400 pixels = 8.29 MP, 24.9 million numbers (24.9 MB)
```

A 4K frame holds over 100 times as many numbers as the robot camera's 320 × 240 frame.

## Real-world use cases

- Camera megapixels (12 MP, 48 MP phones)
- Screen resolutions (HD, Full HD 1920 × 1080, 4K)
- AI models resize images to a fixed resolution before processing

## In our project

### Vision-RL Pick-and-Place

**Used: every resolution in the robot project is a choice between detail and speed.**

| Image | Resolution | Why |
|---|---|---|
| **Robot camera** | 320 × 240 (0.08 MP) | Each pixel covers about 2.3 mm of the table, so the 4 cm cube is about 17 pixels wide: enough to locate it to 1.8 mm, and fast to draw on a CPU |
| **Video stream** (fallback view) | 480 × 360 JPEG | Drawing it takes 54 ms (33 ms at 320 × 240): longer than one 41.7 ms tick, so it streams at 12 fps |
| **3D view** (default) | The viewer's screen, capped at a 4K picture (3840 × 2160) | The browser draws the robot itself from its poses, so a sharper picture costs the viewer's GPU, not the server |
| **README demo** | Rendered at 2560 × 1600; published at 1920 × 1200 (MP4) and 960 × 600 (GIF) | Rendered frame by frame from logged sessions, then scaled down for size |

```text
More pixels → more detail, but more work per frame
Robot camera: 320 × 240 is enough detail for 1.8 mm, and keeps 24 ticks a second on a CPU
```

Code: [`default.yaml`](../projects/vision-rl-pickplace/config/default.yaml) (`camera:`, `remote.frame_size`), [`viewer3d.js`](../projects/vision-rl-pickplace/web/viewer3d.js) (the 4K cap)

### Telugu Voice AI Assistant

**Not used yet.** Our project works with voice and text only, so it doesn't process images yet.

---

**Previous:** [← Image](04-image.md) · [Home](../README.md) · **Next:** [Video →](06-video.md)
