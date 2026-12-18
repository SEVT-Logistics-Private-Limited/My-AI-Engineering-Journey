# 10. VLM (Vision Language Model)

> A VLM is an AI model that can understand visual information and connect it with human language. It sees and understands.

## Introduction

An LLM only works with text. A VLM adds **eyes**: you can show it an image and ask questions about it.

## What is it?

A **VLM (Vision Language Model)** is an AI model that can **understand visual information and connect it with human language**. It **sees and understands**.

If you give it an image and ask a question, it analyses (reads) the image and gives the answer in our language.

A VLM is a **multimodal AI system**: it can process and respond to both **images (vision)** and **text (language)**.

| | Input | Output |
|---|---|---|
| LLM | Text | Text |
| VLM | Image + text | Text |

## Why is it needed?

Many real-world questions are visual: "What's in this photo?" or "Is this road clear?". A VLM can answer them.

## How does it work?

### How does a VLM read an image?

1. **Image input**
2. **Image processing:** resize the image, normalise the pixel values, prepare it for the model
3. **Divide into patches:** the image is divided into smaller pieces
4. **Vision encoder:** a neural network (often a Vision Transformer) analyses the patches
5. **Image embeddings:** convert the visual information into numbers the model understands
6. **Language model:** uses the image embeddings to answer the question

![A 224x224 image divided into 196 patches](images/image-patches.png)

## Flow diagram

```mermaid
flowchart TD
    A["Image input"] --> B["Image processing<br/>(resize, normalise, prepare)"] --> C["Divide into patches"] --> D["Vision encoder"] --> E["Image embeddings"] --> F["Language model"] --> G["Answer"]
```

Short version:

```mermaid
flowchart LR
    A["Image"] --> B["Vision encoder"] --> C["Projector / connector"] --> D["Multimodal LLM"] --> E["Answer"]
```

## Runnable example

The first step of a VLM's vision encoder: cut the image into patches and turn each patch into a vector. This does it with NumPy for a 224 × 224 image.

Needs NumPy · [how to run the examples](README.md#running-the-examples)

```python
import numpy as np

rng = np.random.default_rng(0)
image = rng.integers(0, 256, size=(224, 224, 3)) / 255      # a resized image, pixel values normalised to 0-1

patch = 16
grid = 224 // patch                                          # 14 patches across and 14 down
patches = image.reshape(grid, patch, grid, patch, 3).swapaxes(1, 2).reshape(grid * grid, -1)
print("patches:", patches.shape)                             # 196 patches of 16 x 16 x 3 = 768 numbers
print("first patch = top-left 16 x 16 pixels:", np.array_equal(patches[0], image[:16, :16].reshape(-1)))

# The vision encoder's first layer maps every patch to an embedding (random weights here, learned in a real VLM).
d_model = 64
W = rng.normal(0, 0.02, size=(patches.shape[1], d_model))
image_tokens = patches @ W
print("image tokens:", image_tokens.shape)                   # 196 "words" the language model can attend to
```

Output:

```text
patches: (196, 768)
first patch = top-left 16 x 16 pixels: True
image tokens: (196, 64)
```

The 196 vectors play the role of words: the language model attends to them alongside the text tokens.

## Real-world use cases

1. Self-driving cars
2. Robotics and automation
3. Healthcare

## In our project

### Telugu Voice AI Assistant

**Not used yet.** Our project works with voice and text only, so it doesn't process images yet.

The LLM we use (Gemini) can also accept images, so adding photo questions later would mean sending the image along with the question.

### Vision-RL Pick-and-Place

**Not used.** The robot finds the cube with a colour rule (OpenCV), not a learned vision model: one uniquely red cube under fixed lighting doesn't need one. Learned detection for cluttered scenes is on the [roadmap](../ROADMAP.md#planned). See [Image](04-image.md#vision-rl-pick-and-place).

---

**Previous:** [← NLP](09-nlp.md) · [Home](../README.md) · **Next:** [VLA →](11-vla.md)
