<div align="center">

# Rishi Sasanala

**I build AI systems end to end: LLM applications in production and robot learning in simulation, from training and evaluation to secure, tested deployment.**

[Projects](#projects) · [Skills](#skills) · [Concept notes](docs/README.md) · [Contact](#contact)

</div>

---

## Projects

### Vision-RL Pick-and-Place

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/vision-rl-pickplace.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/vision-rl-pickplace.yml)

**A robot arm that finds a cube with its camera, picks it up with a policy it learned by reinforcement learning, and sets it down on a goal. Watch it live in your browser, then take over from a laptop or phone.**

<img src="projects/vision-rl-pickplace/assets/pick-and-place-demo.gif" width="800" alt="The live page on a laptop, playing in a loop: the 3D view spans the full width above the instruction box. The trained AI picks up the red cube and sets it on the green goal twice, with an inset of what its camera sees and a banner reading AI placed on the goal; then the instruction put the red block in the blue zone is typed, a plan appears (Find the red block, Pick up the red block, Place it in the blue zone, Done) and each step is ticked off as the arm carries it out; then the arm is driven from the keyboard and sets the cube down on the goal">

| 98% | 100% | 18 min |
|:---:|:---:|:---:|
| fully learned pick-and-place, from the camera | with a learned pick and a planned place | to train the pick policy, on a 4-core CPU |

**Give it an instruction.** Type *"put the red block in the blue zone"* and a separate planner service, a [551M-parameter Transformer](https://github.com/SEVT-Logistics-Private-Limited/Robot_Planner_v2-500M-Parameter-Version), turns the words into a plan. This project checks the plan, ties it to the scene and carries it out in the simulation, ticking off each step on the page.

```mermaid
flowchart LR
    A["Typed<br/>instruction"] --> B["Planner service<br/>551M Transformer"] --> C["Plan<br/>FIND → PICK → PLACE → END"] --> D["Validate + ground<br/>camera finds the block,<br/>zone gives the goal"] --> E["Execute in the sim<br/>learned pick and place,<br/>each step checked"]
```

How the two are connected:

- **One contract, no shared code:** the planner (the "brain") never moves the arm, and the simulation (the "body") never reads English. They exchange only the plan, defined by a versioned JSON schema and a shared set of test cases that both repositories' test suites run. The only link is one setting, `PLANNER_URL`.
- **The model's output is never trusted blindly:** every plan is validated (real names, a sensible order) and grounded: the camera locates the block, and the named zone's centre becomes the place skill's goal. The steps then run on the same learned policies as the autonomous AI, each with a success check, a time limit and one retry.
- **Deployed side by side on Azure:** the planner runs as an internal-only service next to the simulation; both scale to zero, and the planner is woken as soon as someone opens the page. If it is slow or down, a rule-based stand-in with the same API answers, so the arm never waits.
- **Measured:** 199 of 200 instructions end with the block in the right zone; median 2.3 s from instruction to done.

**[Try the live demo](https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/)** · [Write-up](projects/vision-rl-pickplace/README.md) · [Results](projects/vision-rl-pickplace/docs/results.md) · [Instructions and the planner link](projects/vision-rl-pickplace/docs/instructions.md) · [Code](projects/vision-rl-pickplace)

PyTorch · Stable-Baselines3 (SAC) · Gymnasium · PyBullet · OpenCV · FastAPI · WebSockets · three.js · Docker · Azure Container Apps

*Research prototype: simulation only, not yet run on a physical robot.*

### Yodha: Telugu Voice AI Assistant

[![Service status](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Ftelugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io%2F&query=%24.status&label=service&color=16a34a)](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/assistant)
[![API version](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Ftelugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io%2F&query=%24.version&label=API%20version&color=0078d4)](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/openapi.json)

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

## Skills

| Area | Skills |
|---|---|
| **LLM applications** | RAG, embeddings and vector search, prompt design, model fallback, streaming responses |
| **Model training** | Transformers from scratch in PyTorch, mixed precision, GPU memory planning (Jetson Orin Nano, A100) |
| **Robot learning and vision** | Reinforcement learning (SAC), environment and reward design, RGB-D perception, state estimation, inverse kinematics |
| **Production engineering** | FastAPI services, Docker, CI/CD with GitHub Actions, Azure, authentication and security headers, regression gates on trained models |

## Also in this repository

- **[34 concept notes](docs/README.md)**, from GPUs to RAG, each ending with where the concept appears in these projects.
- **[Roadmap](ROADMAP.md)**: what is done, in progress and next.

## Contact

**Rishi Sasanala** · [rishisasanala@gmail.com](mailto:rishisasanala@gmail.com) · Yodha AI, SEVT Logistics Private Limited
