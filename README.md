<div align="center">

# My AI Engineering Journey

**AI engineering from first principles to working systems: 34 engineering notes with runnable examples, three robot simulations live on Azure, and a Telugu voice assistant in production.**

By **Rishi Sasanala** · Yodha AI, SEVT Logistics Private Limited

[![docs](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/docs.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/docs.yml)
[![security](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/security.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/security.yml)

[Projects](#projects) · [Engineering notes](#engineering-notes) · [Start here](#start-here) · [Repository map](#repository-map) · [Roadmap](ROADMAP.md) · [Contact](#contact)

</div>

---

| Project | What it does | Status | Try it |
|---|---|---|---|
| **[Vision-RL Pick-and-Place](#vision-rl-pick-and-place)** | A robot arm that sees a cube, picks it up with a policy learned by reinforcement learning, and follows typed instructions planned by a 551M-parameter Transformer | Live simulation on Azure | [Live demo](https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/), no sign-in |
| **[Pick & Place ABCD](#pick--place-abcd)** | Tell a robot arm in plain words which of four stations to move a block to, or drive it by hand: it finds, picks, swings and places it | Live simulation on Azure | [Live demo](https://abcd.yellowsea-1b2af215.centralindia.azurecontainerapps.io/), no sign-in |
| **[House Fetch](#house-fetch)** | Type "bring the red block from the kitchen": our own trained 551M-parameter model reads the sentence, and a robot on wheels drives there, finds the block and brings it back. Or drive it by hand | Live simulation on Azure | [Live demo](https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/), no sign-in |
| **[Farm Robot](#farm-robot)** | Type "score rows 1 to 5 of the okra F2": a robot on wheels drives through the field, photographs and scores every plant, and sends the results to our web app for farms | In development | Not yet |
| **[Yodha](#yodha-telugu-voice-ai-assistant)** | A Telugu voice assistant that answers vehicle questions out loud | In production on Azure | [Open](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/assistant), sign-in required |
| **[Engineering notes](#engineering-notes)** | 34 short pages from CPUs to Transformers, each with a diagram and a runnable Python example | 34 of 34 written, every example run in CI | [Start reading](docs/01-cpu.md) |

## Projects

### Vision-RL Pick-and-Place

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/vision-rl-pickplace.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/vision-rl-pickplace.yml)

**A robot arm that finds a cube with its camera, picks it up with a policy it learned by reinforcement learning, and sets it down on a goal. Watch it live, give it a typed instruction, or take over from a laptop or phone. Robot: Franka Emika Panda arm. Simulation: PyBullet.**

<img src="projects/vision-rl-pickplace/assets/pick-and-place-demo.gif" width="800" alt="The live page on a laptop, playing in a loop: the 3D view spans the full width above the instruction box. The trained AI picks up the red cube and sets it on the green goal twice, with an inset of what its camera sees and a banner reading AI placed on the goal; then the instruction put the red block in the blue zone is typed, a plan appears (Find the red block, Pick up the red block, Place it in the blue zone, Done) and each step is ticked off as the arm carries it out; then the arm is driven from the keyboard and sets the cube down on the goal">

| Held-out test episodes | First release | After the enhancements (Dec 2026) |
|---|---|---|
| Fully learned pick-and-place, from the camera | 98% | **300/300** |
| Typed instructions, end to end | 199/200 | **300/300** |
| All 12 test conditions, 300 runs each | – | **3,600/3,600** |

```mermaid
flowchart LR
    A["Typed<br/>instruction"] --> B["Planner service<br/>551M Transformer"] --> C["Plan<br/>FIND → PICK → PLACE → END"] --> D["Validate + ground<br/>camera finds the block"] --> E["Execute in the sim<br/>each step checked"]
```

- **Brain and body kept apart:** a separate [planner service](https://github.com/SEVT-Logistics-Private-Limited/Robot_Planner_v2-500M-Parameter-Version) turns words into a plan; the simulation checks every plan before it moves. They share only a versioned JSON plan spec.
- **Every step checks itself:** a success check, a time limit and a bounded retry; if the planner is slow or down, a rule-based stand-in answers.
- **A robot each:** everyone who opens the link gets their own simulation, up to 10 people at once.
- **Costs nothing when idle:** both services scale to zero on Azure Container Apps. Median 2.3 s from instruction to done.

**[Try the live demo](https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/)** · [Write-up](projects/vision-rl-pickplace/README.md) · [Before and after](projects/vision-rl-pickplace/README.md#enhancements-before-and-after) · [Results](projects/vision-rl-pickplace/docs/results.md) · [Code](projects/vision-rl-pickplace)

PyTorch · Stable-Baselines3 (SAC) · Gymnasium · PyBullet · OpenCV · FastAPI · WebSockets · three.js · Docker · Azure

### Pick & Place ABCD

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/pickplace-abcd.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/pickplace-abcd.yml)

**Tell a robot arm which of four stations to move a block to. It finds the block with four cameras, picks it up, swings it round and places it, and refuses anything it can't do. Robot: Franka Emika Panda arm. Simulation: PyBullet.**

<img src="projects/pickplace-abcd/assets/abcd-demo.gif" width="800" alt="The ABCD web page, playing in a loop: a Panda arm between four stations, A (green), B (blue), C (purple) and D (yellow), with the red block at A. Move the block to station C is typed; a plan (Find, Pick, Place at C, End) from the planner service is ticked off as the arm picks the block, swings round and sets it down at C. Make me a cup of tea is refused and nothing moves. Put it in the yellow zone moves the block to D, and please take the red block to the back-left corner moves it to B">

| Test | Result |
|---|---|
| Full chain, all 12 station pairs × 300, flat and rotated blocks | **7,200/7,200** |
| Mixed commands in a row | **3,000/3,000** |
| New typed sentences through the planner service | **1,200/1,200** moves, **144/144** refusals |
| Driving by hand, then a typed command | **300/300** |
| 10 visitors at once, a robot each | **330/330** commands, **330/330** hand drives |

```mermaid
flowchart LR
    A["Typed<br/>sentence"] --> B["Planner service<br/>Plan Spec v2.1"] --> C["Check the plan<br/>or refuse"] --> D["FIND<br/>four cameras"] --> E["PICK"] --> F["SWING"] --> G["PLACE"]
```

- **Reuses Vision-RL's pick and place unchanged** at all four stations; the new parts (turns, swings, checks) are maths tested exactly.
- **Drive it by hand** on a laptop (keyboard), a phone (touch) or a gamepad, with a 360° camera; every move goes through safety limits in code.
- **A robot each:** up to 10 people at once; the next visitor waits in line.
- **Next, learned policies:** a LeRobot-format recorder and an expert dataset are ready (Stage 2 done); the staged plan is in the [Physical AI direction](projects/pickplace-abcd/docs/physical_ai_direction.md).

**[Try the live demo](https://abcd.yellowsea-1b2af215.centralindia.azurecontainerapps.io/)** · [Write-up](projects/pickplace-abcd/README.md) · [Results](projects/pickplace-abcd/docs/results.md) · [Web demo](projects/pickplace-abcd/docs/web_demo.md) · [Code](projects/pickplace-abcd)

PyBullet · NumPy · OpenCV · FastAPI · WebSockets · three.js · JSON Schema · LeRobot format · Docker · Azure

### House Fetch

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/house-fetch.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/house-fetch.yml)

**A robot with wheels and an arm in a two-bedroom house. Type which block to bring from which room: a model we trained ourselves reads the sentence, a camera above shows where the block is, and the robot drives straight there and brings it to the table in the hall. Robot: Stanford TidyBot, a wheeled base with a Kinova Gen3 arm. Simulation: MuJoCo.**

<img src="projects/house-fetch/assets/house-fetch-demo.gif" width="800" alt="The House Fetch page, playing in a loop: a white robot with one arm stands in the hall of a house, beside it the text field and the plan. Bring the blue block from the kitchen is typed; the robot drives through the door, takes the blue block from the counter, drives back and puts it on the table in the hall while six steps are ticked off. Make me a cup of tea is refused and nothing moves. Then it fetches the green block from the bed in bedroom 1. Asked for the red block from the kitchen, the page answers that the block from the kitchen was fetched already and that the red one is in bedroom 2">

| Test | Result |
|---|---|
| Block on a table in any of three rooms: each step on its own, and full commands | **9,444/9,444** |
| Also on the counter, the bed and the floor | **4,800/4,800** |
| A block anywhere in the room, with wheels that slip | **6,735/6,735** |
| Driving by hand, then a typed command | **900/900** |
| A difficult visitor: asks again for what was fetched, clicks twice, presses Reset on the way | **300/300** |
| 10 visitors at once, a robot each | **300/300** |
| Our own trained model reads new sentences, the robot carries them out | **1,444/1,444** |
| **All release tests of the newest version,** recordings and takeovers included | **24,523/24,523 (100%)**, 0 failures |

```mermaid
flowchart LR
    A["Typed<br/>sentence"] --> B["Planner service<br/>our 551M model"] --> C["Check the plan<br/>or refuse"] --> D["Ceiling camera<br/>finds the block"] --> E["DRIVE<br/>there"] --> F["PICK"] --> G["DRIVE home,<br/>PLACE"]
```

- **Our own model reads the sentences:** 551 million parameters, trained in five rounds on Google Colab. Every round's mistakes got a cause and a fix, until it read 6,000 of 6,000 new sentences right ([the rounds](projects/house-fetch/README.md#the-planner-trained-on-colab)).
- **Drives straight to the block:** a camera on the ceiling of each room shows where it lies. A fetch takes about a minute.
- **One robot body for everything:** typed commands and driving by hand use the same skills and the same safety limits, checked in code 50 times a second.
- **Knows where it is:** wheels slip, so it corrects itself with markers on the floor and keeps more distance when unsure.

**[Try the live demo](https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/)** · [Write-up](projects/house-fetch/README.md) · [Results](projects/house-fetch/docs/results.md) · [Design](projects/house-fetch/docs/design.md) · [Code](projects/house-fetch)

PyTorch · Google Colab · MuJoCo · mink · OpenCV · FastAPI · WebSockets · three.js · JSON Schema · LeRobot format · Docker · Azure Container Apps

*All three robots are research prototypes: simulation only, not yet run on a physical robot.*

### Farm Robot

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/farm-robot.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/farm-robot.yml)

**House Fetch's robot in a field of okra: it will photograph and score every plant that a typed sentence asks for, so that a breeder can choose the best ones.** In development: the robot drives through the field and takes the photos, next it learns to tell the plants apart.

![The robot in the simulated okra field](projects/farm-robot/docs/images/robot_in_lane.jpg)

[Plan](projects/farm-robot/docs/PLAN.md) · [Roadmap](projects/farm-robot/ROADMAP.md) · [Code](projects/farm-robot)

### Yodha: Telugu Voice AI Assistant

[![Status: in production on Azure](https://img.shields.io/badge/status-in%20production%20on%20Azure-16a34a)](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/assistant)

**Ask a vehicle question out loud in Telugu and hear the answer in Telugu, drawn from the vehicle manuals.**

```mermaid
flowchart LR
    A["Question spoken<br/>in Telugu"] --> B["Speech<br/>to text"] --> C["Search the manuals<br/>ChromaDB + e5"] --> D["Gemini answers<br/>from the manual"] --> E["Spoken answer<br/>in Telugu"]
```

- In production on Azure, with tests gating every deploy.
- A 3-model LLM fallback chain; answers are streamed and spoken sentence by sentence.
- A 25M-parameter Telugu language model, trained from scratch.

**[Open the assistant](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/assistant)** (sign-in required) · [Write-up](projects/telugu-voice-assistant/README.md) · [Code](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson)

Python · FastAPI · Gemini API · ChromaDB · multilingual-e5 · RAG · Server-Sent Events · Docker · Azure

*Status: the live deployment currently runs with manual retrieval switched off; answers come from the model alone until it is turned back on.*

## Engineering notes

34 pages, one concept each, read in order. Every note explains the idea, draws it as a diagram, gives a Python example you can run, and shows where it runs in the projects above. CI runs every example and checks it prints exactly what the note shows. [Index and how to run the examples](docs/README.md).

| Part | Notes |
|---|---|
| **Hardware** | [CPU](docs/01-cpu.md) · [GPU](docs/02-gpu.md) |
| **Text, images and video** | [Text](docs/03-text.md) · [Image](docs/04-image.md) · [Image Resolution](docs/05-image-resolution.md) · [Video](docs/06-video.md) · [Frame](docs/07-frame.md) · [FPS](docs/08-fps.md) |
| **Language, vision and robotics** | [NLP](docs/09-nlp.md) · [VLM](docs/10-vlm.md) · [VLA](docs/11-vla.md) · [LLM](docs/12-llm.md) · [ROS](docs/13-ros.md) |
| **Tech stack** | [RAG](docs/14-rag.md) · [API](docs/15-api.md) · [FastAPI](docs/16-fastapi.md) |
| **ML foundations** | [ML](docs/17-ml.md) · [Supervised](docs/18-supervised-learning.md) · [Unsupervised](docs/19-unsupervised-learning.md) · [Semi-Supervised](docs/20-semi-supervised-learning.md) · [Reinforcement](docs/21-reinforcement-learning.md) |
| **ML algorithms** | [Linear Regression](docs/22-linear-regression.md) · [Logistic Regression](docs/23-logistic-regression.md) · [Decision Tree](docs/24-decision-tree.md) · [Random Forest](docs/25-random-forest.md) · [Gradient Boosting](docs/26-gradient-boosting.md) · [KNN](docs/27-knn.md) · [K-Means](docs/28-k-means.md) · [Naive Bayes](docs/29-naive-bayes.md) |
| **Deep learning** | [DL](docs/30-dl.md) · [Transformers](docs/31-transformers.md) |
| **LLMs** | [Prompt Engineering](docs/32-prompt-engineering.md) · [Hallucination](docs/33-hallucination.md) · [Tokenization](docs/34-tokenization.md) |

## Start here

| If you are… | Read this first | Then |
|---|---|---|
| **Learning AI from the basics** | [Engineering notes](docs/README.md), from [CPU](docs/01-cpu.md) | Run each example, then read its *In our project* section |
| **Looking at the robot** | [Vision-RL write-up](projects/vision-rl-pickplace/README.md) | [Engineering challenges](projects/vision-rl-pickplace/docs/engineering-challenges.md): problems, root causes and measured fixes |
| **Interested in reliability** | [ABCD write-up](projects/pickplace-abcd/README.md) → [Results](projects/pickplace-abcd/docs/results.md) | [Engineering log](projects/pickplace-abcd/docs/failures.md): problems, root causes and fixes |
| **Interested in language-to-robot** | [Instructions and the planner link](projects/vision-rl-pickplace/docs/instructions.md) | The shared [plan spec](projects/vision-rl-pickplace/tests/fixtures/plan_spec_v1/PLAN_SPEC.md) |
| **Looking at LLM apps** | [Yodha write-up](projects/telugu-voice-assistant/README.md) | [Security](projects/telugu-voice-assistant/docs/security.md) and the [Telugu model](projects/telugu-voice-assistant/docs/telugu-model.md) |
| **Short on time** | The demos above | The [roadmap](ROADMAP.md) |

## Repository map

```text
My-AI-Engineering-Journey/
├── README.md                   you are here
├── ROADMAP.md                  quality bar; done, in progress, planned
├── SECURITY.md                 reporting a vulnerability, what CI checks
├── docs/                       34 engineering notes, index, locked example packages
├── projects/
│   ├── vision-rl-pickplace/    the robot: code, tests, trained models, deployment
│   ├── pickplace-abcd/         the robot at four stations: code, gates, web demo, deployment
│   ├── house-fetch/            the robot that drives through a house: code, gates, page
│   ├── farm-robot/             the robot that scores plants in a field: in development
│   └── telugu-voice-assistant/ Yodha: write-up and docs (code in its own repository)
└── .github/                    CI workflows, checks, Dependabot
```

**Checked on every change:** every note's sections and examples, every internal link and image, every Mermaid diagram, all three robots' test suites (775, 701 and 415 tests), CodeQL and pip-audit. Results are reported as measured, under the [quality bar](ROADMAP.md#quality-bar-zero-failures).

## Contact

**Rishi Sasanala** · [rishisasanala@gmail.com](mailto:rishisasanala@gmail.com) · Yodha AI, SEVT Logistics Private Limited
