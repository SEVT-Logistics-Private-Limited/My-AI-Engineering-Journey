<div align="center">

# Vision-RL Pick-and-Place

**A simulated robot arm finds a cube with its camera, picks it up with a policy it learned by reinforcement learning, and sets it down on a goal. Watch it live in your browser, then take over from a laptop or phone.**

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/vision-rl-pickplace.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/vision-rl-pickplace.yml)
![Python](https://img.shields.io/badge/python-3.10%20%7C%203.12-2563eb)
![RL](https://img.shields.io/badge/RL-SAC%20%C2%B7%20Stable--Baselines3-7c3aed)
![Sim](https://img.shields.io/badge/sim-PyBullet-16a34a)

<img src="assets/pick-and-place-demo.gif" width="800" alt="The live page on a laptop, playing in a loop: the 3D view spans the full width above the instruction box. The trained AI picks up the red cube and sets it on the green goal twice, with an inset of what its camera sees and a banner reading AI placed on the goal; then the instruction put the red block in the blue zone is typed, a plan appears (Find the red block, Pick up the red block, Place it in the blue zone, Done) and each step is ticked off as the arm carries it out; then the arm is driven from the keyboard and sets the cube down on the goal">

*The live page, re-rendered frame by frame from logged sessions: the trained AI picks and places at half speed, with an inset of what its camera sees; a typed instruction becomes a plan the arm carries out step by step; then the arm is driven from the keyboard. [Full-resolution video](assets/pick-and-place-demo.mp4).*

| 98% | 100% | 1.8 mm |
|:---:|:---:|:---:|
| fully learned pick-and-place, from the camera | learned pick + planned place, from the camera | mean error locating the cube in 3D |

**[Try the live demo](https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/)**: no sign-in. After a quiet spell the first visit takes about 20 seconds while the server wakes up.

</div>

> [!NOTE]
> **Research prototype.** Built and evaluated in a physics simulator (PyBullet); not yet run on a physical robot.

**Live now (December 2026):** the page opens with the trained AI picking and placing on its own; type an instruction for the trained 551M-parameter planner, or take the controls from a laptop, phone or gamepad. The 3D view fills the page's width, with the instruction box below it.

**On this page:** [Problem](#problem) · [What I built](#what-i-built) · [Results](#results) · [Give it an instruction](#give-it-an-instruction) · [How it works](#how-it-works) · [System architecture](#system-architecture) · [Run it](#run-it) · [Limits](#limits-and-next-steps) · [Learn more](#learn-more)

## Problem

Pick-and-place is a core step in warehouse and logistics automation. A robot has to see an object, keep track of it while its own arm hides it, grasp it, carry it without dropping it and set it down upright in the right spot. This project builds and tests that whole software stack in simulation, with no robot hardware and no GPU.

## What I built

- **Perception:** OpenCV finds the cube in the depth camera's image and locates it in 3D to within 1.8 mm.
- **State estimation:** when the arm hides the cube, tracking continues from the joint sensors and the gripper width.
- **Learned pick:** a Soft Actor-Critic policy learns to reach, grasp and lift. It trains in 18 minutes on a 4-core CPU.
- **Learned place:** a second policy, trained in 95 minutes, carries the cube and sets it on the goal.
- **Language instructions:** a typed sentence goes to a separate, trained 551M-parameter Transformer planner; its plan is validated, grounded in the scene and carried out by the learned skills, step by step. 199 of 200 instructions end in the right zone.
- **Live browser demo:** the simulation runs on Azure; the browser draws the robot in 3D across the full width of the page and streams your keyboard, touch or gamepad input back over a WebSocket. **Watch the AI** shows the trained policies working from the camera, with an inset of what the camera sees. It scales to zero when idle.
- **Quality:** every episode is reproducible from its seed, and CI gates block any change that lowers the trained policies' success rate.

Problems found and fixed along the way:

| Problem | Fix | Effect |
|---|---|---|
| The policy farmed shaping rewards instead of finishing the task (reward hacking) | A step penalty larger than any per-step bonus | 0% → 100% validation success |
| 100% success with simulator state, 21% with the camera | A camera + joint-sensor state estimator | 21% → 98% |
| Every cube landed about 18 mm off target | Coupled gripper fingers, as on the real Franka Hand | 18 mm → 3 mm |

All nine, with root causes: [Engineering challenges](docs/engineering-challenges.md).

## Results

100 held-out test episodes, evaluated once after development was frozen. Success means the cube was picked up, carried and set down upright within 3 cm of a goal at least 13 cm away.

| Controller, acting on the camera | Success | Placement error |
|---|---|---|
| Learned pick + learned place (fully learned) | **98%** | 12.8 mm |
| Learned pick + planned place | **100%** | 4.4 mm |
| Hand-written baseline, no learning | **100%** | 3.2 mm |

The baseline shows the task is solvable; the learned controllers reach the same level while learning from rewards alone. Out-of-distribution tests, failure analysis and training curves: [Results](docs/results.md).

## Give it an instruction

<img src="assets/instruction_demo.gif" width="560" alt="Animation of the page: the instruction put the red block in the blue zone is sent; a plan appears (Find the red block, Pick up the red block, Place it in the blue zone, Done) and each step shows a spinner while the arm works and a tick when it is done; the red block ends inside the blue square on the floor">

Type *"put the red block in the blue zone"* and a planner turns the words into a checked plan (`FIND → PICK → PLACE → END`); the arm carries it out with the same learned skills while each step ticks off. The planner is a separate service behind a fixed, tested format: live, it is a trained [551M-parameter Transformer](https://github.com/SEVT-Logistics-Private-Limited/Robot_Planner_v2-500M-Parameter-Version) running next to the simulation on Azure; a rule-based stand-in answers if it is down.

| 199 / 200 | 2.3 s |
|:---:|:---:|
| instructions ending with the block in the right zone | median from instruction to done |

How the planner (the "brain") and this simulation (the "body") are connected:

- **One contract, no shared code.** The planner never moves the arm and the simulation never reads English. They exchange only the plan, defined by a versioned JSON schema and 35 shared test cases that both repositories run. The only link is one setting, `PLANNER_URL`.
- **Never trusted blindly.** Every plan is validated (only names that exist in this scene, in a sensible order) and grounded: the camera finds the block, and the named zone's centre becomes the place skill's goal.
- **Never stuck.** If the planner is down or takes longer than 5 s, a built-in rule planner with the same API answers, and the page says so.

```mermaid
sequenceDiagram
    participant B as Browser
    participant S as Server (FastAPI)
    participant P as Planner service<br/>551M Transformer
    participant W as Simulation worker
    B->>S: instruct "put the red block in the blue zone"
    S->>P: POST /plan (instruction + names in this scene)
    P-->>S: FIND RED_BLOCK, PICK RED_BLOCK, PLACE BLUE_ZONE, END
    Note over S: validate names and order,<br/>ground the zone to a goal position
    S-->>B: plan
    S->>W: run the plan
    loop FIND, PICK, PLACE
        W-->>S: step running, then done (checked)
        S-->>B: step
    end
    S-->>B: plan_done
```

Try it in the [live demo](https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/): type below the 3D view. Details: [Instructions](docs/instructions.md).

## How it works

```mermaid
flowchart LR
    A["Find<br/>camera locates the cube"] --> B["Pick<br/>learned policy:<br/>reach, grasp, lift"] --> C["Carry<br/>grasp checked<br/>every step"] --> D["Place<br/>set down<br/>on the goal"] --> E["Check<br/>camera confirms<br/>where it landed"]
```

The pick runs as a closed loop at 24 Hz, with the camera and the arm's own sensors feeding the policy:

```mermaid
flowchart LR
    PER["Perception<br/>RGB-D camera, OpenCV<br/>3D localisation"] --> EST["State estimation<br/>vision + proprioception"]
    EST --> DEC["Robot learning<br/>SAC policy"]
    DEC --> CTRL["Control<br/>inverse kinematics"]
    CTRL --> ROB["Franka Panda<br/>PyBullet, 240 Hz"]
    ROB -. "camera images" .-> PER
    ROB -. "joint encoders,<br/>gripper width" .-> EST
```

One success rule scores every controller, with a test for each shortcut it rules out (pushing, throwing, hovering at the goal). Each stage in depth: [How it works](docs/how-it-works.md).

## System architecture

```mermaid
flowchart LR
    subgraph USER["Your browser: laptop or phone"]
        UI["3D view (three.js)<br/>controls, instruction box,<br/>plan panel, camera inset"]
    end
    subgraph AZ["Azure Container Apps, scale to zero"]
        subgraph APP["teleop app"]
            SRV["FastAPI + uvicorn<br/>/ws, /healthz, static page<br/>rooms, turns, rate limits"]
            SIM["Simulation process, 24 Hz<br/>PyBullet + numpy SAC actors<br/>driver: a person or the AI"]
        end
        PLN["planner app, internal only<br/>trained 551M Transformer"]
    end
    UI <-- "WebSocket: controls up,<br/>link poses and plan steps down" --> SRV
    SRV <-- "queues" --> SIM
    SRV -- "POST /plan, 5 s,<br/>then the rule fallback" --> PLN
```

- **Sends what moved, not pictures:** the server streams the pose of every link 24 times a second (about 21 KB/s) and the browser draws the scene at the screen's own resolution; a 480×360 JPEG video stream remains as the fallback for browsers without WebGL.
- **No PyTorch on the server:** the live demo runs numpy copies of the two SAC actors (about 0.5 MB, actions within 0.00001 of Stable-Baselines3).
- **One driver at a time:** others watch the same live view and queue for a turn.

Controls, latency, safety and measurements: [Remote control](docs/remote-control.md). Deployment: [Runbook](deploy/RUNBOOK.md).

## Run it

Python 3.10+, no GPU. On Windows, use [WSL2](deploy/RUNBOOK.md#1-on-your-computer-plan-2a).

```bash
git clone https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey.git
cd My-AI-Engineering-Journey/projects/vision-rl-pickplace
python -m venv .venv && source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
```

```bash
python scripts/serve_remote.py --task place                                           # the live demo locally: http://127.0.0.1:8000
python scripts/evaluate.py --task place --controller learned --obs-source perception  # fully learned, from the camera
pytest -q                                                                             # the test suite, about 2.5 min
```

Every command, including retraining both policies: [Reproduce](docs/results.md#reproduce). Docker and Azure: [Runbook](deploy/RUNBOOK.md).

## Limits and next steps

- **Simulation only:** no domain randomisation yet, so transfer to a real robot is untested.
- **One object:** a single, uniquely coloured cube under fixed lighting.
- **Precision:** the learned place (12.8 mm) is less precise than the planned one (4.4 mm).

Next: domain randomisation, learned detection for cluttered scenes, and a ROS 2 version for a real arm ([roadmap](../../ROADMAP.md)). The full list of limitations: [Known limitations](docs/results.md#known-limitations).

## Learn more

| Page | What's inside |
|---|---|
| [Results](docs/results.md) | Every number, failure analysis, training curves, the evaluation protocol, how to reproduce |
| [How it works](docs/how-it-works.md) | Each stage in depth, design decisions, code map, tests and CI |
| [Engineering challenges](docs/engineering-challenges.md) | Nine problems found during development, their root causes and measured fixes |
| [Instructions](docs/instructions.md) | Words to arm: the plan format, the planner link, validation, the executor, the evaluation |
| [Remote control](docs/remote-control.md) | The browser demo: controls, architecture, latency, safety |
| [Runbook](deploy/RUNBOOK.md) | Run locally, Docker, deploy to Azure Container Apps |
| [Concepts](docs/concepts.md) | The 16 concept notes this project applies, from camera images to Transformers, and the libraries it uses |

**Rishi Sasanala**, sole author · [rishisasanala@gmail.com](mailto:rishisasanala@gmail.com) · [Portfolio home](../../README.md)
