# 4. Image

> An image is a visual representation of something we see in the real world. To a computer, it's a grid of pixels, and each pixel is a set of numbers.

## Introduction

When you look at a photo you see a scene. When a computer looks at it, it sees **millions of numbers**.

## What is it?

- An **image** is a visual representation of something that we see in the real world.
- An image is made up of **millions of tiny squares** called **pixels**.
- **Pixel** = **Picture Element**.

## Why is it needed?

Understanding how images are stored as numbers is the first step to understanding how AI can "see": face recognition, self-driving cars and VLMs.

## How does it work?

### How does a computer represent colours?

It uses the **RGB colour model**:
- **R** = Red
- **G** = Green
- **B** = Blue

Every pixel has **3 numerical values**, one each for red, green and blue. Each value ranges from **0 to 255**.

| Colour | RGB value |
|---|---|
| Red | (255, 0, 0) |
| Green | (0, 255, 0) |
| Blue | (0, 0, 255) |
| White | (255, 255, 255) |
| Black | (0, 0, 0) |
| Yellow | (255, 255, 0) |
| Magenta | (255, 0, 255) |

![An image split into its red, green and blue channels](images/rgb-channels.png)

### How does a computer process an image?

1. **Image input:** a photo file (jpg / png)
2. **Image decoding:** the file is opened
3. **Pixel representation:** every pixel becomes RGB numbers
4. **Image as an array:** a big grid of numbers
5. **Image processing:** resize, filter, recognise
6. **Processed image**

## Flow diagram

```mermaid
flowchart LR
    A["Image input"] --> B["Image decoding"] --> C["Pixel representation"] --> D["Image as an array"] --> E["Image processing"] --> F["Processed image"]
```

## Runnable example

An image is a grid of numbers. This builds a tiny 6 × 8 colour image with NumPy, reads one pixel, and finds a red block the way the robot's perception does: a colour mask, then the centre of the matching pixels.

Needs NumPy · [how to run the examples](README.md#running-the-examples)

```python
import numpy as np

# A 6 x 8 image: 6 rows, 8 columns, 3 numbers (R, G, B) per pixel, each 0-255.
image = np.full((6, 8, 3), 255, dtype=np.uint8)     # white everywhere
image[2:4, 5:7] = (255, 0, 0)                       # a red 2 x 2 block

print("shape:", image.shape, "->", image.size, "numbers")
print("pixel at row 2, column 5:", image[2, 5].tolist())

# Find the red pixels. The robot does this in HSV with OpenCV; a plain RGB rule is enough here.
r, g, b = (image[..., i].astype(int) for i in range(3))
mask = (r > 150) & (g < 100) & (b < 100)
rows, cols = np.nonzero(mask)
print("red pixels:", int(mask.sum()), "| centre (row, column):", (float(rows.mean()), float(cols.mean())))
print(mask.astype(int))
```

Output:

```text
shape: (6, 8, 3) -> 144 numbers
pixel at row 2, column 5: [255, 0, 0]
red pixels: 4 | centre (row, column): (2.5, 5.5)
[[0 0 0 0 0 0 0 0]
 [0 0 0 0 0 0 0 0]
 [0 0 0 0 0 1 1 0]
 [0 0 0 0 0 1 1 0]
 [0 0 0 0 0 0 0 0]
 [0 0 0 0 0 0 0 0]]
```

The robot does the same on its 320 × 240 camera image, using HSV colours and the depth image (see [In our project](#in-our-project)).

## Real-world use cases

- Photo editing and filters
- Face recognition
- Medical images (X-ray, MRI)
- Input for AI models that understand images ([VLM](10-vlm.md))

## In our project

### Vision-RL Pick-and-Place

**Used. The camera is how the robot finds the cube.** An overhead camera above the table gives two images every control step, and computer vision (OpenCV) turns them into the cube's 3D position.

| Image | In our robot |
|---|---|
| **Colour (RGB) image** | 320 × 240 pixels, 3 channels: what the camera sees |
| **Depth image** | Same size, one number per pixel: how far away that surface is |
| **Finding the cube** | Convert RGB to HSV, keep the red pixels (`cv2.inRange`), clean the mask, take the largest blob |
| **Pixel → 3D** | The blob's centre pixel + its depth + the camera's settings (intrinsics) give a 3D point, accurate to **1.8 mm** on average |

![Three views of one camera frame: the camera image with the detected top face outlined and the estimate (0.618, 0.120, 0.040) m with 1.8 mm error; the segmentation, with the top face used and the side faces rejected; and the height map from depth, with the cube 4 cm above the floor](../projects/vision-rl-pickplace/assets/perception.png)

Depth does a second job: only pixels about 4 cm above the floor count as the cube's top face, so its sides, seen at an angle, don't pull the estimate off centre.

```text
Camera → RGB + depth images → red mask (HSV) → largest blob → centre pixel + depth → 3D position → policy
```

Code: [`perception.py`](../projects/vision-rl-pickplace/src/pickplace/perception.py) (`segment`, `detect`, `pixel_to_world`), [`camera.py`](../projects/vision-rl-pickplace/src/pickplace/camera.py)

### Telugu Voice AI Assistant

**Not used yet.** Our project works with voice and text only, so it doesn't process images yet.

A natural next step would be letting a user send a photo (for example, of a dashboard warning light) and answering about it with a [VLM](10-vlm.md).

---

**Previous:** [← Text](03-text.md) · [Home](../README.md) · **Next:** [Image Resolution →](05-image-resolution.md)
