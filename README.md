<div align="center">

# Rishi Sasanala

**I build AI systems end to end: LLM applications in production and robot learning in simulation, from training and evaluation to secure, tested deployment.**

[Projects](#projects) · [Start here](#start-here) · [Repository map](#repository-map) · [Concept notes](docs/README.md) · [Skills](#skills) · [Contact](#contact)

</div>

---

| Project | What it does | Status | Try it |
|---|---|---|---|
| **[Vision-RL Pick-and-Place](#vision-rl-pick-and-place)** | A robot arm that sees a cube, picks it up with a policy learned by reinforcement learning, and follows typed instructions planned by a 551M-parameter Transformer | Live simulation on Azure | [Live demo](https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/), no sign-in |
| **[Pick & Place ABCD](#pick--place-abcd)** | Tell a robot arm in plain words which of four stations to move a block to: it finds, picks, swings and places it, all 12 station pairs, 0 failures in every gate | Live simulation on Azure | [Live demo](https://abcd.yellowsea-1b2af215.centralindia.azurecontainerapps.io/), no sign-in |
| **[Yodha](#yodha-telugu-voice-ai-assistant)** | A Telugu voice assistant that answers vehicle questions out loud | In production on Azure | [Open](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/assistant), sign-in required |
| **[Engineering notes](docs/README.md)** | 34 short pages from CPUs to Transformers, each with a diagram and a link to where the idea runs in these projects | 34 of 34 written | [Start reading](docs/01-cpu.md) |

## Projects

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

## Start here

| If you are… | Read this first | Then |
|---|---|---|
| **Learning AI from the basics** | [Engineering notes](docs/README.md), in order from [CPU](docs/01-cpu.md) | Each note's *In our project* section shows the idea in real code |
| **An engineer looking at the robot** | [Vision-RL write-up](projects/vision-rl-pickplace/README.md) → [How it works](projects/vision-rl-pickplace/docs/how-it-works.md) | [Engineering challenges](projects/vision-rl-pickplace/docs/engineering-challenges.md): fourteen problems, their root causes and measured fixes |
| **Interested in reliability** | [Pick & Place ABCD write-up](projects/pickplace-abcd/README.md) → [Results](projects/pickplace-abcd/docs/results.md) | [Failures](projects/pickplace-abcd/docs/failures.md): fourteen failures found during development, all fixed, each with its root cause, fix and regression test |
| **Interested in the language-to-robot link** | [Instructions and the planner link](projects/vision-rl-pickplace/docs/instructions.md) | The [plan spec](projects/vision-rl-pickplace/tests/fixtures/plan_spec_v1/PLAN_SPEC.md) shared by both repositories |
| **An engineer looking at LLM apps** | [Yodha write-up](projects/telugu-voice-assistant/README.md) → [How it works](projects/telugu-voice-assistant/docs/how-it-works.md) | [Security](projects/telugu-voice-assistant/docs/security.md) and the [Telugu language model](projects/telugu-voice-assistant/docs/telugu-model.md) |
| **Short on time** | The demo above, then the [robot results](projects/vision-rl-pickplace/docs/results.md) | The [roadmap](ROADMAP.md) |

## Repository map

```text
My-AI-Engineering-Journey/
├── README.md                      you are here
├── ROADMAP.md                     done, in progress, planned
├── SECURITY.md                    how to report a vulnerability, what CI checks
├── docs/                          34 engineering notes, one concept per page
│   ├── README.md                  index, learning path, where each note is applied
│   └── images/                    figures used by the notes
├── projects/
│   ├── pickplace-abcd/            the robot at four stations: code, gates, web demo, deployment
│   │   ├── src/pickplace_abcd/    station frames, cameras, pick/swing/place checks, executor, planner client, web demo
│   │   ├── scripts/               every gate, the demo recorder and renderer, the live-project guard
│   │   ├── web/                   the demo page (uses the live project's 3D viewer)
│   │   ├── deploy/                Docker and the Azure Container App
│   │   └── docs/                  results, design, failures, planner contract, web demo, data
│   ├── vision-rl-pickplace/       the robot: full code, tests, trained models, deployment
│   │   ├── src/pickplace/         environment, perception, policies, planning, remote control
│   │   ├── scripts/               train, evaluate, serve the live demo, render the demo video
│   │   ├── models/                the trained pick and place policies
│   │   ├── web/                   the live page (three.js)
│   │   ├── tests/                 the test suite, run in CI
│   │   ├── deploy/                Docker and Azure Container Apps, with a runbook
│   │   └── docs/                  results, how it works, challenges, instructions, remote control
│   └── telugu-voice-assistant/    Yodha: write-up and docs (code in its own repository)
└── .github/                       CI: robot tests, link checks, Mermaid diagram rendering
```

## Skills

| Area | Skills |
|---|---|
| **LLM applications** | RAG, embeddings and vector search, prompt design, model fallback, streaming responses |
| **Model training** | Transformers from scratch in PyTorch, mixed precision, GPU memory planning (Jetson Orin Nano, A100) |
| **Robot learning and vision** | Reinforcement learning (SAC), environment and reward design, RGB-D perception, state estimation, inverse kinematics |
| **Production engineering** | FastAPI services, Docker, CI/CD with GitHub Actions, Azure, authentication and security headers, regression gates on trained models |

## Also in this repository

- **[34 engineering notes](docs/README.md)**, from CPUs to Transformers. Each one explains a concept in plain words, draws it as a diagram, and ends with where it runs in these projects: 21 of the 34 are applied, 16 in the robot and 14 in Yodha.
- **[Roadmap](ROADMAP.md)**: what is done, in progress and next.
- **Checked on every change:** the robot's tests, every internal link and image, and every Mermaid diagram (rendered in a headless browser).

## Contact

**Rishi Sasanala** · [rishisasanala@gmail.com](mailto:rishisasanala@gmail.com) · Yodha AI, SEVT Logistics Private Limited
