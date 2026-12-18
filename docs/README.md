# Engineering notes

[Home](../README.md)

34 short pages on the concepts behind my projects, from processors to LLMs, written to be read in order. Each page explains one idea in plain words, draws it as a diagram, gives a Python example you can run, and ends by showing where that idea runs in real code.

**Every page has the same eight sections:**

**Introduction · What it is · Why it is needed · How it works · Flow diagram · Runnable example · Real-world use cases · In our project**

**In our project** links the concept to the code of the [Vision-RL Pick-and-Place](../projects/vision-rl-pickplace/README.md) robot and the [Telugu Voice AI Assistant (Yodha)](../projects/telugu-voice-assistant/README.md). **21 of the 34 topics are applied:** 16 in the robot (one partly), 14 in the voice assistant, and 9 in both. The *Applied in* column below shows which; the other pages say what it would take to use them.

## How to read these notes

| If you are… | Start with | Then |
|---|---|---|
| **New to AI** | [CPU](01-cpu.md) and read in order | Each page links to the next, and each builds on the one before |
| **Interested in robotics** | [Image](04-image.md) → [FPS](08-fps.md) → [VLA](11-vla.md) → [Reinforcement Learning](21-reinforcement-learning.md) | The [robot project](../projects/vision-rl-pickplace/README.md) |
| **Interested in LLM apps** | [LLM](12-llm.md) → [RAG](14-rag.md) → [Transformers](31-transformers.md) → [Tokenization](34-tokenization.md) | The [voice assistant project](../projects/telugu-voice-assistant/README.md) |
| **Interested in serving models** | [API](15-api.md) → [FastAPI](16-fastapi.md) → [GPU](02-gpu.md) | Each project's deployment runbook |

## Running the examples

Each **Runnable example** is a short, self-contained Python script, followed by the exact output it prints. CI runs all 34 on every change and fails if a script errors, prints a warning, or prints anything other than what its note shows, so the examples can't drift out of date. Examples that use NumPy run a second time with NumPy limited to its most basic processor instructions, so an output that would differ on another computer is caught too.

15 of the 34 examples use only Python's standard library; the others need NumPy, scikit-learn or FastAPI. To run them yourself with Python 3.13 (the version CI uses), from the repository root:

```bash
python3.13 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install --require-hashes -r docs/requirements.txt
```

Then save any example as a file and run it with `python example.py`, or check every note at once:

```bash
python .github/scripts/check_notes.py                    # all 34 notes
python .github/scripts/check_notes.py docs/14-rag.md     # one note
```

The packages are pinned with hashes in [requirements.txt](requirements.txt). To update them, edit [requirements.in](requirements.in) and run [lock.sh](lock.sh); Dependabot proposes updates too.

## Learning path

Topics are designed to be read in order. Each group builds on the one before it.

```mermaid
flowchart TB
    subgraph ROW1["Part 1: how computers see, read and serve AI (notes 1–16)"]
        direction LR
        HW["<b>Hardware</b><br/>CPU → GPU"] --> MEDIA["<b>Text, images, video</b><br/>Text → Image → Resolution<br/>→ Video → Frame → FPS"] --> MODELS["<b>Language, vision,<br/>robotics</b><br/>NLP → VLM → VLA<br/>→ LLM → ROS"] --> STACK["<b>Tech stack</b><br/>RAG → API<br/>→ FastAPI"]
    end
    subgraph ROW2["Part 2: how models learn (notes 17–34)"]
        direction LR
        MLF["<b>ML foundations</b><br/>ML → Supervised<br/>→ Unsupervised<br/>→ Semi-supervised<br/>→ Reinforcement"] --> ALGO["<b>ML algorithms</b><br/>Linear, Logistic Regression<br/>→ Decision Tree, Random Forest<br/>→ Gradient Boosting<br/>→ KNN, K-Means, Naive Bayes"] --> DL["<b>Deep learning</b><br/>DL → Transformers"] --> LLM["<b>LLMs in practice</b><br/>Prompt Engineering<br/>→ Hallucination<br/>→ Tokenization"]
    end
    ROW1 --> ROW2
```

Applied in: **R** = Vision-RL Pick-and-Place robot · **V** = Telugu voice assistant · **R (partly)** = partly used · **–** = background, not used in the code yet

## All topics

### Hardware

Every AI model runs on a processor. This section covers the two that matter most: the CPU, which works step by step, and the GPU, which does many calculations at once and makes training practical.

| # | Topic | Summary | Topics inside | Applied in |
|---|---|---|---|---|
| 1 | [CPU](01-cpu.md) | Step-by-step processing, binary, and how far LLM training can go on a CPU | Step-by-step (sequential) processing · Binary: the language of the CPU · Training an LLM on a CPU: how far you can go | R · V |
| 2 | [GPU](02-gpu.md) | Parallel processing, number formats, and how far we trained on a GPU | Parallel processing · Number formats (bits per number) · How far you can train on a GPU · GPU memory usage | V |

### Text, images and video

Computers cannot read letters or see pictures, only numbers. This section starts with text, where every character is stored as a number. It then shows how an image is stored as a grid of pixels, where each pixel holds red, green and blue values, and how resolution decides how much detail an image keeps. It then builds up to video: a sequence of images (frames) shown at a fixed speed (FPS). These basics explain how AI models are able to "see".

| # | Topic | Summary | Topics inside | Applied in |
|---|---|---|---|---|
| 3 | [Text](03-text.md) | Characters stored as numbers | Characters · ASCII and Unicode · UTF-8 bytes · How a computer processes text · Text vs image vs video | V |
| 4 | [Image](04-image.md) | Pixels and RGB values | Pixels · RGB colour values · How a computer processes an image | R |
| 5 | [Image Resolution](05-image-resolution.md) | Width × height in pixels | Width × height · Megapixels (MP) · Resolution vs memory and GPU needs | R |
| 6 | [Video](06-video.md) | Images played continuously | Video as a sequence of images · How a video is stored in a computer | R |
| 7 | [Frame](07-frame.md) | One image inside a video | Image vs frame · Frames as the building blocks of video | R |
| 8 | [FPS](08-fps.md) | Frames shown per second | Frames per second · 30 / 60 / 120 FPS · How much data one second of video holds | R |

### Language, vision and robotics

The main families of AI models: ones that understand language, ones that also see, and ones that also act. The section ends with ROS, the software that connects a robot's parts to those models.

| # | Topic | Summary | Topics inside | Applied in |
|---|---|---|---|---|
| 9 | [NLP](09-nlp.md) | Branch of AI that understands human language | What NLP is · What you are asking · What action you want · What information it needs | R · V |
| 10 | [VLM](10-vlm.md) | Sees and understands (image + text) | Image + text understanding · How a VLM reads an image | – |
| 11 | [VLA](11-vla.md) | Sees, understands and acts | Vision → language → action · VLM vs VLA | R (partly) |
| 12 | [LLM](12-llm.md) | Trained on huge text to understand and generate language | GPT-style models · How an LLM reads text · How it generates an answer · Temperature | R · V |
| 13 | [ROS](13-ros.md) | Connects and coordinates a robot's parts | What ROS does · How it fits with the other AI models | – |

### Tech stack

The building blocks used to turn a model into a working product: grounding answers in documents, and serving them over an API.

| # | Topic | Summary | Topics inside | Applied in |
|---|---|---|---|---|
| 14 | [RAG](14-rag.md) | Retrieve documents, then let the LLM answer | RAG vs fine-tuning · Document ingestion · Chunking · Embedding · Retrieval · Evaluating a RAG system | V |
| 15 | [API](15-api.md) | How two software systems talk: request → response | Request → response · Types of APIs · REST and its methods · SOAP · REST vs SOAP | R · V |
| 16 | [FastAPI](16-fastapi.md) | Building APIs in Python | Python functions as endpoints · Automatic `/docs` · Input checking · Request flow | R · V |

### Machine learning foundations

What machine learning is, and the four ways a model can learn, depending on what kind of data and feedback it gets.

| # | Topic | Summary | Topics inside | Applied in |
|---|---|---|---|---|
| 17 | [ML](17-ml.md) | Systems that learn patterns from data | AI vs ML · Rules vs learning from data · Types of ML (supervised, unsupervised, semi-supervised, reinforcement) | R · V |
| 18 | [Supervised Learning](18-supervised-learning.md) | Learns from inputs with known outputs: classification and regression | Inputs + known target outputs · House-price example · Classification · Regression | – |
| 19 | [Unsupervised Learning](19-unsupervised-learning.md) | Finds patterns in data without known outputs | No known target outputs · Customer-data example · Clustering · Anomaly detection · Supervised vs unsupervised | – |
| 20 | [Semi-Supervised Learning](20-semi-supervised-learning.md) | Learns from a little labelled data plus a lot of unlabelled data | Labelled vs unlabelled data · 1000-emails example · How labels spread to unlabelled data · Supervised vs semi-supervised vs unsupervised | – |
| 21 | [Reinforcement Learning](21-reinforcement-learning.md) | An agent learns decisions from rewards and penalties | Agent · Environment · Action · Reward and penalty · Bicycle example · The learning loop | R |

### Machine learning algorithms

The previous section covered the types of learning. Each page here is one classic algorithm. All are supervised except K-Means, which is unsupervised.

| # | Topic | Summary | Topics inside | Applied in |
|---|---|---|---|---|
| 22 | [Linear Regression](22-linear-regression.md) | Predicts a continuous number by fitting a straight line | Regression · Experience → salary example · Fitting a line · Predicting a new value | – |
| 23 | [Logistic Regression](23-logistic-regression.md) | Predicts the probability of a class, then classifies | Classification · 1000-emails spam example · Features and learned weights · Probability → decision | – |
| 24 | [Decision Tree](24-decision-tree.md) | Reaches a decision by asking a series of questions | Series of questions · Play outside or stay inside example · Learning from historical examples | – |
| 25 | [Random Forest](25-random-forest.md) | Many independent Decision Trees combined | Multiple trees · Voting (classification) · Averaging (regression) · Independent trees | – |
| 26 | [Gradient Boosting / XGBoost](26-gradient-boosting.md) | Models built one after another, each fixing earlier mistakes | Sequential models · 25 × 4 maths example · Random Forest vs boosting · XGBoost | – |
| 27 | [KNN](27-knn.md) | Predicts from the nearest existing examples | Nearest examples · Movie example · What K means | – |
| 28 | [K-Means](28-k-means.md) | Groups similar data points into K clusters | Clustering · Supermarket-customers example · Low / medium / high spenders · K-Means vs KNN | – |
| 29 | [Naive Bayes](29-naive-bayes.md) | Uses probability to pick the most likely category | Probability per category · Email-words example · Naive Bayes vs Logistic Regression | – |

### Deep learning

Neural networks with many layers, how they are trained, and the Transformer architecture that modern LLMs are built on.

| # | Topic | Summary | Topics inside | Applied in |
|---|---|---|---|---|
| 30 | [DL](30-dl.md) | Multi-layer neural networks; epochs, batches, training | Neural networks · Epoch · Batch · Batch size · The training loop | R · V |
| 31 | [Transformers](31-transformers.md) | The architecture behind LLMs: attention, Q/K/V, masking | Architecture · Embeddings · Encoder vs decoder · Self-attention · Query, Key, Value (Q/K/V) · Multi-head attention · Masking | R · V |

### LLMs

Working with large language models in practice: how to ask, why they sometimes make things up, and how text is turned into tokens.

| # | Topic | Summary | Topics inside | Applied in |
|---|---|---|---|---|
| 32 | [Prompt Engineering](32-prompt-engineering.md) | Zero/one/few-shot, chain of thought, role prompting | Zero-shot · One-shot · Few-shot · Chain of thought · Role prompting | V |
| 33 | [Hallucination](33-hallucination.md) | When an LLM makes things up, and how to reduce it | What hallucination is · Why it happens · How to reduce it (RAG, prompts, validation, temperature, citations) | R · V |
| 34 | [Tokenization](34-tokenization.md) | Text → tokens → token IDs | Token · Tokenization · Token IDs · Why tokens matter (limits and cost) | V |
