<div align="center">

# My AI Engineering Journey

**Learning AI engineering from first principles, and proving it in working systems: 34 engineering notes with runnable examples, two robot simulations live on Azure, and a Telugu voice assistant in production.**

By **Rishi Sasanala** · Yodha AI, SEVT Logistics Private Limited

[![docs](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/docs.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/docs.yml)
[![security](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/security.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/security.yml)

[Purpose](#purpose) · [Topics](#topic-index) · [Learning roadmap](#learning-roadmap) · [Projects](#projects) · [Architecture](#architecture) · [Quality checks](#quality-checks) · [How to navigate](#how-to-navigate) · [Contact](#contact)

</div>

---

## Purpose

This repository is a learning record and an engineering knowledge base in one:

- **[Engineering notes](docs/README.md):** 34 pages, one concept each, from how a CPU stores a number to how a Transformer pays attention. Every page explains the idea in plain words, draws it as a diagram, gives a Python example you can run, and shows where the idea runs in the projects below.
- **[Projects](#projects):** the same ideas in working systems, built end to end: trained, evaluated, tested and deployed.
- **[Quality checks](#quality-checks):** every example, link, image and diagram is checked on every change, and the robots' test suites gate every merge. Results are reported as measured, failures included.

### Learning objectives

Working through the notes and the projects, you learn to:

1. Explain how computers represent text, images and video as numbers, and what that costs in memory and compute.
2. Tell apart the four ways a model learns (supervised, unsupervised, semi-supervised, reinforcement), apply the classic algorithms, and score them on data the model has never seen.
3. Explain how Transformers, LLMs, VLMs and VLAs work, from tokens and attention to prompting, RAG and guarding against hallucination.
4. Put a model behind a validated API, package it in a container and deploy it.
5. Find, fix and prevent failures in a real system: a root cause, a fix and a regression test for each one.

## Technologies and concepts

| Area | Concepts | Tools |
|---|---|---|
| **Computing foundations** | Binary and UTF-8, CPU vs GPU, memory per parameter, images, video and frame rates as numbers | Python, NumPy |
| **Machine learning** | Supervised, unsupervised, semi-supervised and reinforcement learning; regression, decision trees, ensembles, KNN, K-Means, Naive Bayes | scikit-learn, Stable-Baselines3 (SAC), Gymnasium |
| **Deep learning and LLMs** | Neural networks, Transformers, attention, tokenization, prompting, RAG, hallucination control | PyTorch, Gemini API, ChromaDB, multilingual-e5 |
| **Robotics and vision** | RGB-D perception, state estimation, inverse kinematics, VLM and VLA, ROS concepts | PyBullet, OpenCV, three.js, LeRobot format |
| **Production engineering** | APIs and validation, streaming, containers, CI/CD, dependency locking, security scanning | FastAPI, Pydantic, JSON Schema, WebSockets, Server-Sent Events, Docker, GitHub Actions, Azure Container Apps, CodeQL, pip-audit, Trivy |

## Topic index

Read in order: each part builds on the one before. Every note has the same eight sections: Introduction, What is it?, Why is it needed?, How does it work?, Flow diagram, Runnable example, Real-world use cases, and In our project. Summaries, and which project uses each idea, are in the [notes index](docs/README.md#all-topics).

| Part | Notes |
|---|---|
| **Hardware** | 1 [CPU](docs/01-cpu.md) · 2 [GPU](docs/02-gpu.md) |
| **Text, images and video** | 3 [Text](docs/03-text.md) · 4 [Image](docs/04-image.md) · 5 [Image Resolution](docs/05-image-resolution.md) · 6 [Video](docs/06-video.md) · 7 [Frame](docs/07-frame.md) · 8 [FPS](docs/08-fps.md) |
| **Language, vision and robotics** | 9 [NLP](docs/09-nlp.md) · 10 [VLM](docs/10-vlm.md) · 11 [VLA](docs/11-vla.md) · 12 [LLM](docs/12-llm.md) · 13 [ROS](docs/13-ros.md) |
| **Tech stack** | 14 [RAG](docs/14-rag.md) · 15 [API](docs/15-api.md) · 16 [FastAPI](docs/16-fastapi.md) |
| **Machine learning foundations** | 17 [ML](docs/17-ml.md) · 18 [Supervised Learning](docs/18-supervised-learning.md) · 19 [Unsupervised Learning](docs/19-unsupervised-learning.md) · 20 [Semi-Supervised Learning](docs/20-semi-supervised-learning.md) · 21 [Reinforcement Learning](docs/21-reinforcement-learning.md) |
| **Machine learning algorithms** | 22 [Linear Regression](docs/22-linear-regression.md) · 23 [Logistic Regression](docs/23-logistic-regression.md) · 24 [Decision Tree](docs/24-decision-tree.md) · 25 [Random Forest](docs/25-random-forest.md) · 26 [Gradient Boosting](docs/26-gradient-boosting.md) · 27 [KNN](docs/27-knn.md) · 28 [K-Means](docs/28-k-means.md) · 29 [Naive Bayes](docs/29-naive-bayes.md) |
| **Deep learning** | 30 [DL](docs/30-dl.md) · 31 [Transformers](docs/31-transformers.md) |
| **LLMs** | 32 [Prompt Engineering](docs/32-prompt-engineering.md) · 33 [Hallucination](docs/33-hallucination.md) · 34 [Tokenization](docs/34-tokenization.md) |

## Learning roadmap

```mermaid
flowchart LR
    S1["<b>1. Foundations</b><br/>notes 1–8<br/>how computers store<br/>and process data"] --> S2["<b>2. AI systems</b><br/>notes 9–16<br/>LLM, VLM, VLA, ROS,<br/>RAG and APIs"] --> S3["<b>3. Machine learning</b><br/>notes 17–29<br/>how models learn,<br/>classic algorithms"] --> S4["<b>4. Deep learning and LLMs</b><br/>notes 30–34<br/>Transformers, prompts,<br/>hallucination, tokens"] --> S5["<b>5. Build and ship</b><br/>the projects<br/>train, test, deploy"]
```

| Stage | You will be able to | See it applied in |
|---|---|---|
| **1. Foundations** | Work out the memory and data rates of models, images and video | The robot's camera and perception ([Image](docs/04-image.md#in-our-project), [FPS](docs/08-fps.md#in-our-project)) |
| **2. AI systems** | Explain what each model family does, and serve one over an API | Yodha's manual search and server ([RAG](docs/14-rag.md#in-our-project), [FastAPI](docs/16-fastapi.md#in-our-project)) |
| **3. Machine learning** | Choose an algorithm and score it honestly on unseen data | The robot's learned pick ([Reinforcement Learning](docs/21-reinforcement-learning.md#in-our-project)) |
| **4. Deep learning and LLMs** | Explain attention and tokens; prompt an LLM and check its output | Yodha's prompts and the robots' plan checks ([Prompt Engineering](docs/32-prompt-engineering.md#in-our-project), [Hallucination](docs/33-hallucination.md#in-our-project)) |
| **5. Build and ship** | Take a model from training to a tested, deployed service | [Vision-RL](#vision-rl-pick-and-place), [ABCD](#pick--place-abcd) and [Yodha](#yodha-telugu-voice-ai-assistant) |

What is done, in progress and planned, including the next steps toward learned robot policies: [roadmap](ROADMAP.md).

## Projects

| Project | What it does | Status | Try it |
|---|---|---|---|
| **[Vision-RL Pick-and-Place](#vision-rl-pick-and-place)** | A robot arm that sees a cube, picks it up with a policy learned by reinforcement learning, and follows typed instructions planned by a 551M-parameter Transformer | Live simulation on Azure | [Live demo](https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/), no sign-in |
| **[Pick & Place ABCD](#pick--place-abcd)** | Tell a robot arm in plain words which of four stations to move a block to: it finds, picks, swings and places it, all 12 station pairs, 0 failures in every gate | Live simulation on Azure | [Live demo](https://abcd.yellowsea-1b2af215.centralindia.azurecontainerapps.io/), no sign-in |
| **[Yodha](#yodha-telugu-voice-ai-assistant)** | A Telugu voice assistant that answers vehicle questions out loud | In production on Azure | [Open](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/assistant), sign-in required |
| **[Engineering notes](docs/README.md)** | 34 short pages from CPUs to Transformers, each with a diagram, a runnable Python example and a link to where the idea runs in these projects | 34 of 34 written, every example run in CI | [Start reading](docs/01-cpu.md) |

### Vision-RL Pick-and-Place

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/vision-rl-pickplace.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/vision-rl-pickplace.yml)

**A robot arm that finds a cube with its camera, picks it up with a policy it learned by reinforcement learning, and sets it down on a goal. Watch it live in your browser, then take over from a laptop or phone.**

<img src="projects/vision-rl-pickplace/assets/pick-and-place-demo.gif" width="800" alt="The live page on a laptop, playing in a loop: the 3D view spans the full width above the instruction box. The trained AI picks up the red cube and sets it on the green goal twice, with an inset of what its camera sees and a banner reading AI placed on the goal; then the instruction put the red block in the blue zone is typed, a plan appears (Find the red block, Pick up the red block, Place it in the blue zone, Done) and each step is ticked off as the arm carries it out; then the arm is driven from the keyboard and sets the cube down on the goal">

**Enhancements (December 2026): 0 failures.** Every remaining miss was traced to its root cause and fixed; the fixes are live.

| Held-out test episodes | Before | After |
|---|---|---|
| Fully learned pick-and-place, from the camera | 98% | **100%** (300/300) |
| Typed instructions, end to end | 199/200 | **100%** (300/300) |
| All 12 test conditions, 300 runs each | – | **3,600/3,600, 0 failures** |

[What changed, and the full before/after results](projects/vision-rl-pickplace/README.md#enhancements-before-and-after)

**Give it an instruction.** Type *"put the red block in the blue zone"* and a separate planner service, a [551M-parameter Transformer](https://github.com/SEVT-Logistics-Private-Limited/Robot_Planner_v2-500M-Parameter-Version), turns the words into a plan. This project checks the plan, ties it to the scene and carries it out in the simulation, ticking off each step on the page.

```mermaid
flowchart LR
    A["Typed<br/>instruction"] --> B["Planner service<br/>551M Transformer"] --> C["Plan<br/>FIND → PICK → PLACE → END"] --> D["Validate + ground<br/>camera finds the block,<br/>zone gives the goal"] --> E["Execute in the sim<br/>learned pick and place,<br/>each step checked"]
```

How the two are connected:

- **One contract, no shared code:** the planner (the "brain") never moves the arm, and the simulation (the "body") never reads English. They exchange only the plan, defined by a versioned JSON schema and a shared set of test cases that both repositories' test suites run. The only link is one setting, `PLANNER_URL`.
- **The model's output is never trusted blindly:** every plan is validated (real names, a sensible order) and grounded: the camera locates the block, and the named zone's centre becomes the place skill's goal. The steps then run on the same learned policies as the autonomous AI, each with a success check, a time limit and one retry.
- **Deployed side by side on Azure:** the planner runs as an internal-only service next to the simulation; both scale to zero, and the planner is woken as soon as someone opens the page. If it is slow or down, a rule-based stand-in with the same API answers, so the arm never waits.
- **Measured:** 300 of 300 instructions end with the block in the right zone (199 of 200 before the enhancements); median 2.3 s from instruction to done.

**[Try the live demo](https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/)** · [Write-up](projects/vision-rl-pickplace/README.md) · [Results](projects/vision-rl-pickplace/docs/results.md) · [Instructions and the planner link](projects/vision-rl-pickplace/docs/instructions.md) · [Code](projects/vision-rl-pickplace)

PyTorch · Stable-Baselines3 (SAC) · Gymnasium · PyBullet · OpenCV · FastAPI · WebSockets · three.js · Docker · Azure Container Apps

*Research prototype: simulation only, not yet run on a physical robot.*

### Pick & Place ABCD

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/pickplace-abcd.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/pickplace-abcd.yml)

**Tell a robot arm, in plain words, which of four stations to move a block to. It finds the block with its cameras, picks it up, swings it round and sets it down in the right zone, and refuses anything it can't do.**

<img src="projects/pickplace-abcd/assets/abcd-demo.gif" width="800" alt="The ABCD web page, playing in a loop: a Panda arm between four stations, A (green), B (blue), C (purple) and D (yellow), with the red block at A. Move the block to station C is typed; a plan (Find, Pick, Place at C, End) from the planner service is ticked off as the arm picks the block, swings round and sets it down at C. Make me a cup of tea is refused and nothing moves. Put it in the yellow zone moves the block to D, and please take the red block to the back-left corner moves it to B">

*The deployed web demo, re-rendered frame by frame from a logged session at 2× speed.*

It builds on the Vision-RL project: the same trained pick and place skills run unchanged at all four stations, seen through station frames, and everything new (turns, swings, checks) is maths that can be tested exactly.

| Gate, 0 failures allowed | Result |
|---|---|
| Full chain, all 12 station pairs × 300, flat and rotated blocks | **7,200/7,200** |
| Release run: the whole robot side at one commit, matrices plus mixed commands in a row | **3,000/3,000** in a row (plus 60/60, 34/34, 3,600/3,600 × 2) |
| Held-out typed sentences read by the planner service, end to end | **1,200/1,200** moves, **144/144** refusals |
| The web demo's own code path, commands in a row | **300/300** |

14 failures were found during development, and **all 14 are fixed**: each has a root cause, a fix and a regression test in CI, and every gate now passes with 0 failures. None are open ([failures](projects/pickplace-abcd/docs/failures.md)).

```mermaid
flowchart LR
    A["Typed<br/>sentence"] --> B["Planner service<br/>Plan Spec v2.1"] --> C["Check the plan<br/>or refuse"] --> D["FIND<br/>four cameras"] --> E["PICK at a<br/>learned pick + checks"] --> F["SWING<br/>scripted joint-1 move"] --> G["PLACE at b<br/>learned place + checks"]
```

- **Brain and body kept apart:** a separate planner service (the planner side's release `planner-v2.1.0`, a rule grammar) reads the sentence and answers with a plan in a shared, versioned spec; the robot checks every plan before it moves and refuses what it should not do, with nothing moved.
- **Every step checks itself:** pick, carry, place and let-go each have a bounded, logged recovery, then a labelled safe stop. A safe stop counts as a failure in every gate.
- **Costs nothing when idle:** its own Azure Container App next to the Vision-RL demo, scaled to zero; the first visit after a quiet spell takes about 25 s.
- **Ready for learning next:** a LeRobot-format recorder that replays bit for bit, a safety-filtered takeover switch and a small expert dataset (Stage 2, 300/300 gates).

**[Try the live demo](https://abcd.yellowsea-1b2af215.centralindia.azurecontainerapps.io/)** · [Write-up](projects/pickplace-abcd/README.md) · [Results](projects/pickplace-abcd/docs/results.md) · [Web demo](projects/pickplace-abcd/docs/web_demo.md) · [Code](projects/pickplace-abcd)

PyBullet · NumPy · OpenCV · FastAPI · WebSockets · three.js · JSON Schema · LeRobot format · Docker · Azure Container Apps

*Research prototype: simulation only, not yet run on a physical robot.*

### Yodha: Telugu Voice AI Assistant

[![Status: in production on Azure](https://img.shields.io/badge/status-in%20production%20on%20Azure-16a34a)](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/assistant)

**Ask a vehicle question out loud in Telugu and hear the answer in Telugu, drawn from the vehicle manuals.**

```mermaid
flowchart LR
    A["Question spoken<br/>in Telugu"] --> B["Speech<br/>to text"] --> C["Search the manuals<br/>ChromaDB + e5"] --> D["Gemini answers<br/>from the manual"] --> E["Spoken answer<br/>in Telugu"]
```

| Live | 3 models | 25M |
|:---:|:---:|:---:|
| in production on Azure; tests gate every deploy | LLM fallback chain, answers streamed and spoken sentence by sentence | parameter Telugu language model, trained from scratch |

**[Open the assistant](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/assistant)** (sign-in required) · [Write-up](projects/telugu-voice-assistant/README.md) · [Code](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson)

Python · FastAPI · Gemini API · ChromaDB · multilingual-e5 · RAG · Server-Sent Events · Docker · GitHub Actions · Azure Container Apps

*Status: the live deployment currently runs with manual retrieval switched off; answers come from the model alone until it is turned back on.*

## Architecture

### How the repository fits together

```mermaid
flowchart LR
    subgraph NOTES["docs/: 34 engineering notes"]
        direction TB
        N1["Concept and diagram"] --> N2["Runnable example"] --> N3["In our project"]
    end
    subgraph PROJECTS["projects/"]
        direction TB
        V["Vision-RL Pick-and-Place<br/>live on Azure"]
        A["Pick & Place ABCD<br/>live on Azure"]
        Y["Yodha voice assistant<br/>write-up; code in its own repository"]
    end
    subgraph CHECKS[".github/: checks on every change"]
        direction TB
        C1["Notes: sections and examples"]
        C2["Links, images, Mermaid diagrams"]
        C3["Robot test suites and gates"]
        C4["CodeQL, pip-audit, Dependabot"]
    end
    N3 -->|"links to the code"| PROJECTS
    A -->|"imports, never copies"| V
    CHECKS -.-> NOTES
    CHECKS -.-> PROJECTS
```

The notes explain each idea and link to where it runs. ABCD builds on Vision-RL by importing its package, so the trained skills run unchanged, and ABCD's CI checks that its changes never touch a Vision-RL file.

### Deployed systems

```mermaid
flowchart LR
    U["Browser<br/>laptop or phone"]
    subgraph AZ1["Azure Container Apps, Central India: scale to zero"]
        T["teleop<br/>Vision-RL simulation"] -->|"PLANNER_URL,<br/>internal only"| P["planner<br/>551M Transformer"]
        AB["abcd<br/>ABCD simulation, planner<br/>service inside the container"]
    end
    subgraph AZ2["Azure Container Apps, South India"]
        Y["Yodha<br/>FastAPI"] --> G["Gemini<br/>LLM fallback chain"]
        Y --> M[("Vehicle manuals<br/>ChromaDB + e5")]
    end
    U -->|"WebSockets"| T
    U -->|"WebSockets"| AB
    U -->|"sign-in"| Y
```

The two robot demos cost nothing while idle: the first visit after a quiet spell waits for a container to start. Each robot keeps a rule-based planner as a fallback, so the arm never waits on a slow planner. Yodha's manual search is switched off in the live deployment for now (see its status note above).

## Quality checks

| Check | What it verifies | Where |
|---|---|---|
| **Notes** | Every note has the eight sections in order; all 34 examples run without warnings and print exactly the output their note shows, with the same result on any processor | [`check_notes.py`](.github/scripts/check_notes.py) in the [docs workflow](.github/workflows/docs.yml) |
| **Links and images** | Every internal link and anchor resolves, every image has alt text, no image is left unused; external links weekly | [`check_links.py`](.github/scripts/check_links.py) |
| **Diagrams** | Every Mermaid diagram renders in a headless browser | [`check_mermaid.js`](.github/scripts/check_mermaid.js) |
| **Vision-RL** | 770 tests, regression gates for every controller, the server image built, scanned and driven over WebSocket | [Vision-RL workflow](.github/workflows/vision-rl-pickplace.yml) |
| **ABCD** | 610 tests, and a guard that no Vision-RL file changed | [ABCD workflow](.github/workflows/pickplace-abcd.yml) |
| **Security** | CodeQL code scanning; pip-audit on both robot servers' locked dependencies; weekly Dependabot updates | [Security workflow](.github/workflows/security.yml) · [SECURITY.md](SECURITY.md) |

The robots' release gates (300 runs or more in a row per condition, 0 failures allowed) are run before each release and recorded in each project's results page. The rules behind them are the [zero-failure quality bar](ROADMAP.md#quality-bar-zero-failures).

## How to navigate

### Start here

| If you are… | Read this first | Then |
|---|---|---|
| **Learning AI from the basics** | [Engineering notes](docs/README.md), in order from [CPU](docs/01-cpu.md) | Run each note's example, then read its *In our project* section to see the idea in real code |
| **An engineer looking at the robot** | [Vision-RL write-up](projects/vision-rl-pickplace/README.md) → [How it works](projects/vision-rl-pickplace/docs/how-it-works.md) | [Engineering challenges](projects/vision-rl-pickplace/docs/engineering-challenges.md): fourteen problems, their root causes and measured fixes |
| **Interested in reliability** | [Pick & Place ABCD write-up](projects/pickplace-abcd/README.md) → [Results](projects/pickplace-abcd/docs/results.md) | [Failures](projects/pickplace-abcd/docs/failures.md): fourteen failures found during development, all fixed, each with its root cause, fix and regression test |
| **Interested in the language-to-robot link** | [Instructions and the planner link](projects/vision-rl-pickplace/docs/instructions.md) | The [plan spec](projects/vision-rl-pickplace/tests/fixtures/plan_spec_v1/PLAN_SPEC.md) shared by both repositories |
| **An engineer looking at LLM apps** | [Yodha write-up](projects/telugu-voice-assistant/README.md) → [How it works](projects/telugu-voice-assistant/docs/how-it-works.md) | [Security](projects/telugu-voice-assistant/docs/security.md) and the [Telugu language model](projects/telugu-voice-assistant/docs/telugu-model.md) |
| **Short on time** | The demos above, then the [robot results](projects/vision-rl-pickplace/docs/results.md) | The [roadmap](ROADMAP.md) |

### Repository map

```text
My-AI-Engineering-Journey/
├── README.md                      you are here
├── ROADMAP.md                     the quality bar; done, in progress, planned
├── SECURITY.md                    how to report a vulnerability, what CI checks
├── docs/                          34 engineering notes, one concept per page
│   ├── README.md                  index, learning path, how to run the examples
│   ├── 01-cpu.md … 34-tokenization.md
│   ├── images/                    figures used by the notes
│   └── requirements.txt           hash-locked packages for the examples (from requirements.in, via lock.sh)
├── projects/
│   ├── vision-rl-pickplace/       the robot: full code, tests, trained models, deployment
│   │   ├── src/pickplace/         environment, perception, policies, planning, remote control
│   │   ├── scripts/               train, evaluate, serve the live demo, render the demo video
│   │   ├── models/                the trained pick and place policies
│   │   ├── web/                   the live page (three.js)
│   │   ├── tests/                 the test suite, run in CI
│   │   ├── deploy/                Docker and Azure Container Apps, with a runbook
│   │   └── docs/                  results, how it works, challenges, instructions, remote control
│   ├── pickplace-abcd/            the robot at four stations: code, gates, web demo, deployment
│   │   ├── src/pickplace_abcd/    station frames, cameras, pick/swing/place checks, executor, planner client, web demo
│   │   ├── scripts/               every gate, the demo recorder and renderer, the live-project guard
│   │   ├── web/                   the demo page (uses the live project's 3D viewer)
│   │   ├── deploy/                Docker and the Azure Container App
│   │   └── docs/                  results, design, failures, planner contract, web demo, data, Physical AI direction
│   └── telugu-voice-assistant/    Yodha: write-up, docs and screenshots (code in its own repository)
└── .github/
    ├── workflows/                 CI: notes, links and diagrams; security; one workflow per robot project
    ├── scripts/                   the notes, link and diagram checks
    └── dependabot.yml             weekly grouped dependency updates
```

### Run the checks locally

From the repository root, with Python 3.13 for the notes:

```bash
pip install --require-hashes -r docs/requirements.txt
python .github/scripts/check_notes.py
python .github/scripts/check_links.py
```

The diagram check needs Node.js 22:

```bash
(cd .github/scripts && npm ci --no-audit --no-fund && npx playwright install chromium-headless-shell)
node .github/scripts/check_mermaid.js
```

Each robot project's README explains how to install it and run its tests.

## Contact

**Rishi Sasanala** · [rishisasanala@gmail.com](mailto:rishisasanala@gmail.com) · Yodha AI, SEVT Logistics Private Limited
