<div align="center">

# My AI Engineering Journey

**Production LLM applications and robot learning, built end to end, with the engineering notes behind them.**

Rishi Sasanala · [Email](mailto:rishisasanala@gmail.com)

[Projects](#featured-projects) · [Skills](#skills-and-technologies) · [Engineering notes](#engineering-notes) · [Roadmap](#roadmap) · [Contact](#contact)

</div>

---

## About

This repository is my AI engineering portfolio. Both projects are my own work: I designed, built and tested both, and deployed Yodha to production.

- **[Yodha](#yodha-telugu-voice-ai-assistant)**, a Telugu voice assistant built to answer vehicle questions from the manuals, is in production on Azure (its manual retrieval is currently switched off in the live deployment, see below). Its application and model-training code live in a [separate repository](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson); the write-up is here.
- **[Vision-RL Pick-and-Place](#vision-rl-pick-and-place)**, a robot-learning prototype in simulation, lives entirely in this repository: code, trained model, tests and CI.
- **[34 engineering notes](#engineering-notes)** explain the concepts the projects rely on, from GPUs to RAG. Each ends with where the concept appears in the code.

## Featured projects

### Yodha: Telugu Voice AI Assistant

[![Service status](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Ftelugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io%2F&query=%24.status&label=service&color=16a34a)](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/assistant)
[![API version](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Ftelugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io%2F&query=%24.version&label=API%20version&color=0078d4)](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/openapi.json)

**Ask a vehicle question out loud in Telugu and hear the answer in Telugu, grounded in the vehicle manuals.** In production on Azure Container Apps; sign-in required.

**Current status of the live deployment:** it runs with its manual knowledge base switched off (the service reports `"kb": "disabled"` at `GET /`, checked 1 December 2026), so live answers currently come from the language model without retrieval from the manuals. The retrieval pipeline is implemented; turning it back on needs the knowledge-base volume attached to the container ([details](projects/telugu-voice-assistant/README.md#architecture-and-deployment)).

```mermaid
flowchart LR
    A["Question spoken<br/>in Telugu"] --> B["Speech<br/>to text"] --> C["Search the manuals<br/>ChromaDB + e5"] --> D["Gemini answers<br/>from the manual"] --> E["Spoken answer<br/>in Telugu"]
```

- **Problem:** vehicle manuals are long and written in English, so answers are slow to find for Telugu speakers.
- **What I built:** a browser voice interface, a FastAPI service that retrieves the relevant manual section and has Gemini answer from it, and Telugu speech output. It runs on Azure, and tests gate every deployment.
- **Engineering:** Telugu questions are searched directly and translated to English only when that misses · three-model LLM fallback with retry · answers streamed token by token, spoken sentence by sentence · PBKDF2 password hashing, signed tokens and rate limiting · HSTS, clickjacking protection and a Content-Security-Policy.
- **Next:** a retrieval evaluation set to measure answer quality and latency ([roadmap](ROADMAP.md)).

[Project write-up](projects/telugu-voice-assistant/README.md) · [Live assistant](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/assistant) (sign-in required) · [API specification](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/openapi.json) · [Implementation & Source Code → Tiny LLM on NVIDIA Jetson](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson)

### Vision-RL Pick-and-Place

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/vision-rl-pickplace.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/vision-rl-pickplace.yml)

**A simulated robot arm finds a cube on the floor with a depth camera, picks it up using a control policy learned by reinforcement learning in about 18 minutes on a 4-core CPU, and sets it back down at a different spot on the floor.** Research prototype: simulation only, not yet tested on a physical robot.

<a href="projects/vision-rl-pickplace/assets/pick-and-place-demo.mp4"><img src="projects/vision-rl-pickplace/assets/pick-and-place-demo-poster.jpg" width="640" alt="Poster frame of a 71-second screen recording of the live demo: the 3D view shows the robot arm above the red cube and the green goal, with the AI camera inset, and a label reading Watch the 71 s demo. Select it to play the video."></a>

*Video, 71 s, no sound (1.4 MB; opens in GitHub's viewer): a screen recording of the live demo. The trained AI picks up the cube and sets it on the green goal, at half speed, with an inset of what its camera sees; then a person takes over and drives the arm by hand. Simulation only.*

```mermaid
flowchart LR
    A["Depth<br/>camera"] --> B["Computer vision<br/>locates the cube"] --> C["State estimator<br/>tracks it when hidden"] --> D["Learned policy<br/>picks it up"] --> E["Carry and place<br/>sets it down at the goal"] --> F["Camera<br/>checks where it landed"]
```

Results on 100 held-out test episodes, each with a random start spot and a goal spot at least 13 cm away. Success means the cube was picked up, carried and set down upright within 3 cm of the goal:

| Controller | Success |
|---|---|
| Learned pick + scripted carry and place, acting on the camera | **100%** (4.4 mm mean placement error) |
| Fully learned: learned pick + learned place, acting on the camera | **98%** (12.8 mm) |
| Hand-written baseline, no learning | **100%** (3.2 mm) |
| The learned pick on its own, acting on the camera | **99%** |
| The learned pick on its own, cube rotated up to ±45°, never seen in training (cube position from the simulator) | **100%** |

- **Perception:** 1.8 mm mean 3D localisation error over 100 placements.
- **About the baseline:** a hand-written controller also solves every test case, which shows the task is solvable. The learned pick matches it within one episode while learning the behaviour from rewards alone.
- **Engineering:** diagnosed and fixed reward hacking · a camera-plus-joint-sensor state estimator raised camera-driven success from 21% to 98% on development seeds · found and fixed an 18 mm placement bias in the simulated gripper · physics rebuilt each episode for bit-identical runs · 632 tests in CI, plus regression gates on the trained policy and the full pick-and-place pipeline.
- **Learning the place too:** a single end-to-end policy for the whole task did not converge in three CPU training runs, but two learned skills did: a second policy, trained from a held cube, learned the place step in 95 minutes. The write-up covers what was tried and why the split worked.
- **Play it in your browser:** [open the live demo](https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/): watch the trained AI pick and place live (in slow motion, with an inset of what its camera sees; checked on a laptop and on a phone over mobile data), then take over and drive the arm yourself with keyboard, touch or gamepad. The browser draws the robot in 3D at the screen's own resolution, about 0.1 s from key press to picture even live from Azure, and the delay stays bounded on slow links. It deploys to Azure Container Apps with HTTPS and scales to zero when idle.
- **Instructions:** type *"place the block in the green zone"* in the live page and the arm carries out the plan step by step with the same learned skills. A planner service turns the words into a plan through a fixed, tested format; a rule-based stand-in plays the planner today, and a trained language model attaches through the same interface later. On 100 instructions with random cube positions the block ended in the correct zone 99/100 and 100/100 on two independent sets (simulation, rule-based planner). [How it works](projects/vision-rl-pickplace/docs/instructions.md).
- **Reproducible:** every episode is a pure function of its seed; from a clean install, every success rate of the learned pick reproduced exactly, and retraining produced a bit-identical policy (re-checked November 2026).

[Project write-up](projects/vision-rl-pickplace/README.md) · [Results](projects/vision-rl-pickplace/docs/results.md) · [Play it in your browser](projects/vision-rl-pickplace/docs/remote-control.md) · [Engineering challenges](projects/vision-rl-pickplace/docs/engineering-challenges.md) · [Quickstart](projects/vision-rl-pickplace/README.md#quickstart) · [Source code](projects/vision-rl-pickplace)

## Skills and technologies

| Area | Demonstrated with |
|---|---|
| **LLM applications** | Retrieval-augmented generation with ChromaDB and multilingual-e5 embeddings · prompt design · model fallback · Gemini API (Yodha) |
| **Backend and deployment** | Python · FastAPI · Pydantic · Server-Sent Events · Docker · GitHub Actions · Azure Container Registry and Container Apps (Yodha) |
| **Security** | PBKDF2-SHA256 password hashing · HMAC-signed, expiring tokens · rate limiting · CSP and HSTS headers (Yodha) |
| **Model training** | Transformers written from scratch in PyTorch · bf16 and gradient checkpointing · GPU memory planning on a Jetson Orin Nano and an A100 ([Telugu model and scaling study](docs/02-gpu.md#in-our-project)) |
| **Robot learning** | Gymnasium environment design · SAC with Stable-Baselines3 · reward shaping · held-out evaluation protocol (Vision-RL) |
| **Computer vision and robotics** | OpenCV RGB-D perception · pinhole camera model · state estimation · inverse kinematics in PyBullet (Vision-RL) |
| **Engineering practice** | pytest · CI regression gates on a trained model · seed-deterministic simulation · validated configuration (Vision-RL) |

## Engineering notes

34 short pages on the concepts behind the projects, meant to be read in order. Every page follows the same format and ends with **In our project**, which shows where the concept is used in the code. [Full index with summaries and the learning path →](docs/README.md)

| Area | Topics |
|---|---|
| Hardware | [CPU](docs/01-cpu.md) · [GPU](docs/02-gpu.md) |
| Text, images and video | [Text](docs/03-text.md) · [Image](docs/04-image.md) · [Image Resolution](docs/05-image-resolution.md) · [Video](docs/06-video.md) · [Frame](docs/07-frame.md) · [FPS](docs/08-fps.md) |
| Language, vision and robotics | [NLP](docs/09-nlp.md) · [VLM](docs/10-vlm.md) · [VLA](docs/11-vla.md) · [LLM](docs/12-llm.md) · [ROS](docs/13-ros.md) |
| Tech stack | [RAG](docs/14-rag.md) · [API](docs/15-api.md) · [FastAPI](docs/16-fastapi.md) |
| Machine learning foundations | [ML](docs/17-ml.md) · [Supervised](docs/18-supervised-learning.md) · [Unsupervised](docs/19-unsupervised-learning.md) · [Semi-Supervised](docs/20-semi-supervised-learning.md) · [Reinforcement Learning](docs/21-reinforcement-learning.md) |
| Machine learning algorithms | [Linear Regression](docs/22-linear-regression.md) · [Logistic Regression](docs/23-logistic-regression.md) · [Decision Tree](docs/24-decision-tree.md) · [Random Forest](docs/25-random-forest.md) · [Gradient Boosting](docs/26-gradient-boosting.md) · [KNN](docs/27-knn.md) · [K-Means](docs/28-k-means.md) · [Naive Bayes](docs/29-naive-bayes.md) |
| Deep learning | [DL](docs/30-dl.md) · [Transformers](docs/31-transformers.md) |
| LLMs | [Prompt Engineering](docs/32-prompt-engineering.md) · [Hallucination](docs/33-hallucination.md) · [Tokenization](docs/34-tokenization.md) |

## Roadmap

| Status | Work |
|---|---|
| **Done** | Yodha v10.1 in production · Vision-RL Pick-and-Place prototype with reproducible results · 34 engineering notes |
| **In progress** | Compressing a 3B model to run Yodha offline: Telugu LoRA fine-tune and ternary quantisation ([code](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson/tree/main/compression)) |
| **Next** | Retrieval evaluation set for Yodha · Yodha running offline on a Jetson Orin Nano · domain randomisation, the first step from simulation toward a real robot arm |

Details, including the learning topics planned next: [ROADMAP.md](ROADMAP.md).

## Repository structure

- [`projects/telugu-voice-assistant/`](projects/telugu-voice-assistant): the Yodha write-up; its code lives in `tiny-llm-jetson`
- [`projects/vision-rl-pickplace/`](projects/vision-rl-pickplace): the robot-learning project's code, trained model and tests
- [`docs/`](docs): the 34 engineering notes, numbered in reading order
- [`assets/`](assets): diagrams used in the notes
- [`.github/`](.github): CI for the robotics tests and policy gates, and the docs link check
- [`ROADMAP.md`](ROADMAP.md): done, in progress and planned work

## Contact

I'm Rishi Sasanala. I build AI systems end to end, from training and evaluating models to shipping secure, tested services. Questions about any of this work are welcome.

[rishisasanala@gmail.com](mailto:rishisasanala@gmail.com) · Yodha AI, SEVT Logistics Private Limited
