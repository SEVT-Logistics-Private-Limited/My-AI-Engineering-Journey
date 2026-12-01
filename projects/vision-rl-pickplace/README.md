<div align="center">

# Vision-RL Pick-and-Place

**Computer vision and robot learning for robotic pick-and-place.** A simulated Franka Panda robot arm finds a cube with a depth camera, picks it up with a policy learned by reinforcement learning on a standard CPU, and sets it down on a goal spot elsewhere on the floor. Watch the trained AI do it live in your browser, then take over and drive it yourself, from a laptop or a phone.

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/vision-rl-pickplace.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/vision-rl-pickplace.yml)
![Python](https://img.shields.io/badge/python-3.10%20%7C%203.12-2563eb)
![OpenCV](https://img.shields.io/badge/vision-OpenCV-5c3ee8)
![PyBullet](https://img.shields.io/badge/sim-PyBullet-16a34a)
![SAC](https://img.shields.io/badge/RL-SAC%20%C2%B7%20Stable--Baselines3-7c3aed)
![Gymnasium](https://img.shields.io/badge/env-Gymnasium-0f766e)

<img src="assets/learned_place.gif" width="280" alt="Fully learned: a SAC pick policy and a SAC place policy, acting on camera estimates, move the cube onto the green goal disc"> <img src="assets/hybrid_place.gif" width="280" alt="Learned SAC pick, acting on camera estimates, followed by a scripted carry and place onto the green goal disc"> <img src="assets/baseline_place.gif" width="280" alt="Classical Vision + IK baseline picking up the cube, carrying it to the green goal disc and setting it down">

*All acting on the camera. Left: fully learned (learned pick + learned place). Middle: learned pick + scripted place. Right: classical Vision + IK baseline. Real time, 24 fps.*

**100%** pick-and-place success from the camera · **98%** fully learned · **4.4 mm** mean placement error · **99%** learned-pick success · **1.8 mm** 3D localisation error · **596** tests in CI

**Try it now:** [open the live demo](https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/): watch the trained AI pick and place, then take over with keyboard, touch or gamepad.

</div>

---

> [!NOTE]
> **Status: research prototype.** Built and evaluated in a physics simulator (PyBullet); not yet tested on a physical robot. The path to hardware is in the [roadmap](#limitations-and-roadmap).

**Contents:** [Overview](#overview) · [Results](#results) · [Play it in your browser](#play-it-in-your-browser) · [Give it an instruction](#give-it-an-instruction) · [How it works](#how-it-works) · [Engineering challenges](#engineering-challenges) · [Quickstart](#quickstart) · [Project structure](#project-structure) · [Testing and CI](#testing-and-ci) · [Limitations and roadmap](#limitations-and-roadmap) · [Documentation](#documentation)

## Overview

| | |
|---|---|
| **The task** | Move a cube from a random spot on the floor to a random goal at least 13 cm away. The robot has to see the cube, keep track of it when its own arm hides it, grasp it, carry it without dropping it and set it down upright on the goal. |
| **The approach** | Computer vision locates the cube from a depth camera, a state estimator keeps tracking it through occlusion, a reinforcement-learning policy picks it up, a slip-free motion (or a second learned policy) carries it and sets it down, and the camera confirms where it landed. |
| **Why it matters** | Pick-and-place is a core step in warehouse and logistics automation. This prototype builds the software such systems need (perception, tracking, learned control, motion and testing) without any robot hardware. |
| **Training cost** | The pick policy trains in 18 minutes and the place policy in 95 minutes on a standard 4-core CPU. No GPU. |
| **Quality** | Every result is reproducible from its seed. 596 tests and CI gates on the trained policies, the full pipeline and the server image guard against regressions. |

## Results

From **100 held-out test episodes**, evaluated once after development was frozen. Success means the cube was picked up, carried and set down upright within 3 cm of the goal.

| Controller, acting on the camera | Success | Placement error, mean |
|---|---|---|
| Learned pick + scripted place | **100%** | 4.4 mm |
| Learned pick + learned place (fully learned) | **98%** | 12.8 mm |
| Classical Vision + IK baseline (no learning) | **100%** | 3.2 mm |

- **The learned pick on its own:** 99% from the camera, and 100% with cube rotations never seen in training (cube position from the simulator).
- **Perception:** 1.8 mm mean 3D localisation error over 100 placements.
- **Why a baseline:** a hand-written controller that solves every test case shows the task is solvable. The learned pick matches it within one episode while learning the behaviour from rewards alone.

Ground truth vs camera, out-of-distribution tests, failure analysis, training curves and the evaluation protocol: **[Results](docs/results.md)**.

## Play it in your browser

<img src="assets/remote_laptop.gif" width="560" alt="Animation of the remote-control page on a laptop, driven with the keyboard: the arm reaches the red cube, grips and lifts it, carries it over the green goal, lowers it until the height chip turns green with let go, releases it, and a banner reads Placed on the goal"> <img src="assets/remote_phone.gif" width="206" alt="Animation of the same page on a phone held upright, driven by touch: the live view on top, and the stick, Up, Down and Grip buttons lighting up as the arm picks up the cube, carries it to the green goal and sets it down">

*A full pick-and-place in the live page's 3D view, on a laptop (keyboard) and on a phone (touch), in real time: real episodes, re-rendered frame by frame at full quality ([how](docs/remote-control.md)).*

**[Open the live demo](https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/)**: no sign-in. If nobody has used it for a while, the first visit takes about 20–25 seconds while the server wakes up.

- **Watch the AI:** the page opens with the trained policies driving: the learned pick, then the learned place, finding the cube with the camera, in 0.5× slow motion (a whole pick-and-place takes them about a second), with a running tally. An inset shows what the AI's camera sees, and an outline in the 3D view shows where it believes the cube is. Checked live on a laptop and on a phone over mobile data.
- **Drive** with the keyboard (<kbd>W</kbd> <kbd>A</kbd> <kbd>S</kbd> <kbd>D</kbd> to move, <kbd>E</kbd> / <kbd>Q</kbd> up and down, <kbd>Space</kbd> to grip), the on-screen touch pad or a gamepad. Moving or gripping takes over from the AI at once; <kbd>I</kbd> (or **Watch AI**) hands it back.
- **Take turns:** one person drives; anyone else watches the same live view and waits in line. While someone waits, a turn lasts 3 minutes.
- **How it works:** the simulation runs on a server (Azure Container Apps); your browser draws the robot itself in 3D, at your screen's full resolution (4K on a 4K screen), from the robot's poses streamed 24 times a second over a WebSocket (about 21 KB/s). About 0.1 s from key press to picture, even live from Azure (102 ms measured from a laptop, drawn at 143 fps), and on a slow link the update rate drops instead of the delay growing. Browsers without WebGL 2 get a video stream instead.

On your own computer: `python scripts/serve_remote.py --task place`, then open http://127.0.0.1:8000. Controls, architecture and measurements: **[Remote control](docs/remote-control.md)**. Phones, tunnels, Docker and Azure: **[Runbook](deploy/RUNBOOK.md)**.

## Give it an instruction

<img src="assets/instruction_demo.gif" width="560" alt="Animation of the page: the instruction put the red block in the blue zone is sent; a plan appears (Find the red block, Pick up the red block, Place it in the blue zone, Done) and each step shows a spinner while the arm works and a tick when it is done; the red block ends inside the blue square on the floor">

Type *"place the block in the green zone"* and the arm does it: a planner turns the words into a plan (`FIND RED_BLOCK → PICK RED_BLOCK → PLACE GREEN_ZONE → END`), the page shows it, and the arm carries it out step by step with the two learned skills while each step ticks off. Three coloured zones lie on the floor. The plan is checked before anything moves (real names, sensible order), a failed step is retried once and then reported in words, any key press takes over, and if the planner is slow or down, built-in rules answer instead (the page says so).

The planner is a separate service: **the only link is the plan format** ([spec v1](tests/fixtures/plan_spec_v1/PLAN_SPEC.md), with 30 shared test cases) and one setting, `PLANNER_URL`. Here the rules stand in for it. On 100 instructions with random cube positions, the block ended in the correct zone **99% and 100%** of the time on two independent sets (199/200; median 2.3 s from instruction to finished at the page's half speed). The one failure was a missed grasp. Details, the plan's flow, failure handling and limits: **[Instructions](docs/instructions.md)**.

## How it works

```mermaid
flowchart LR
    A["Find<br/>camera locates the cube"] --> B["Pick<br/>learned SAC policy:<br/>reach, grasp, lift"] --> C["Carry<br/>≤ 1 cm per step,<br/>grasp checked"] --> D["Place<br/>lower; release with the<br/>cube 5 mm above the floor"] --> E["Retreat<br/>straight up,<br/>then home"] --> F["Check<br/>camera confirms<br/>where it landed"]
```

| Stage | What it does |
|---|---|
| **Perception** | OpenCV segments the cube in the RGB-D image; its 3D position and yaw come from depth and the pinhole camera model (1.8 mm error). It uses only `(rgb, depth, K, T_world_cam)`, the interface of a real camera driver. |
| **State estimation** | When the arm hides the cube, tracking continues from the joint encoders and the gripper width (forward kinematics), so the policy still knows where the cube is while it holds it. |
| **Pick (learned)** | A Soft Actor-Critic policy (Stable-Baselines3) moves the hand in small Cartesian steps at 24 Hz and closes the gripper. It trains on simulator state and is evaluated on camera estimates. |
| **Carry and place** | The hand moves at most 1 cm per step with the grasp checked every step, lowers the cube to 5 mm above the floor and lets go. Or a second learned policy does the place. |
| **Check** | With the arm back home, one photo confirms where the cube landed. |

One success rule ([`task.py`](src/pickplace/task.py)) scores every controller, with a test for each shortcut it rules out (pushing, throwing, hovering at the goal). Every stage in depth, the success rule and the design decisions: **[How it works](docs/how-it-works.md)**.

## Engineering challenges

What broke during development, and the measured effect of each fix:

- **Reward hacking:** the policy farmed shaping rewards instead of finishing the task. A step penalty larger than any per-step bonus took validation success from 0% to 100%.
- **The perception gap:** 100% success with simulator state but 21% with the camera. A camera + joint-sensor state estimator raised it to 98% on development seeds.
- **A hidden placement bias:** every cube landed about 18 mm off target. Coupling the gripper fingers, as on the real Franka Hand, cut it to 3 mm.
- **Non-determinism:** the same seed gave different outcomes. Rebuilding the physics world each episode made every run bit-identical.
- **Learned-place precision:** a precision bonus cut goal misses from 42 to 4 in 400 test episodes (fully learned success 90% → 98%).

All nine with their root causes, and why a single end-to-end policy has not learned the whole task yet: **[Engineering challenges](docs/engineering-challenges.md)**.

## Quickstart

Requires Python 3.10+; no GPU needed. On Windows, use [WSL2](deploy/RUNBOOK.md#1-on-your-computer-plan-2a).

```bash
git clone https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey.git
cd My-AI-Engineering-Journey/projects/vision-rl-pickplace
python -m venv .venv && source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu   # CPU build
pip install -r requirements.txt
```

```bash
python scripts/run_baseline.py --task place --episodes 20                             # classical Vision + IK pick-and-place
python scripts/evaluate.py --task place --controller hybrid --obs-source perception   # learned pick + scripted place, from the camera
python scripts/evaluate.py --task place --controller learned --obs-source perception  # learned pick + learned place, from the camera
python scripts/serve_remote.py --task place                                           # drive it yourself: http://127.0.0.1:8000
pytest -q                                                                             # 596 tests, ~2.5 min
```

Every command, including retraining both policies: [Reproduce](docs/results.md#reproduce).

## Project structure

```text
vision-rl-pickplace/
├── src/pickplace/   perception, state estimation, kinematics, environments, success rule
│   └── remote/      browser remote control: protocol, simulation process, server
├── scripts/         evaluate, train, baseline, figures, the remote-control server and its checks
├── models/          the trained pick and place policies, and their numpy copies for the live demo
├── config/          default.yaml: every setting, validated at load time
├── web/             the browser page (no build step)
├── deploy/          Dockerfile, Azure Container Apps deploy script and Bicep, runbook
├── docs/            the in-depth documentation
├── tests/           596 tests
└── assets/          GIFs, figures, training-curve data
```

File by file: [code map](docs/how-it-works.md#code-map).

## Testing and CI

- **596 tests:** perception accuracy, the state estimator, inverse kinematics, both Gymnasium environments, determinism, the success rule (one test per outcome and per reward hack), the live demo's AI (its numpy policies against the trained ones, slow motion, taking over), the remote-control server (security, turn-taking, flow control, crash recovery), and instructions (the plan contract against the shared fixtures, the validator's rejections, grounding, the executor's step logic, every zone across 20 random cube positions with the learned skills, taking over mid-plan, and the page in a real browser).
- **GitHub Actions on every change:** the full suite on Python 3.10 and 3.12; success-rate gates on the trained policies and the full pick-and-place pipeline, so a change that breaks a trained model fails CI; and a job that builds the server's Docker image, checks that the AI drives it (camera included), then drives the arm through it.

Details: [Testing and CI](docs/how-it-works.md#testing-and-ci).

## Limitations and roadmap

**Limitations:** simulation only, with no domain randomisation yet, so sim-to-real transfer is untested · a single, uniquely coloured object under fixed lighting · the learned place is less precise than the scripted one (12.8 mm against 4.4 mm) · a single end-to-end policy has not learned the whole task yet. The full list, with the test failures behind it: [Known limitations](docs/results.md#known-limitations).

**Roadmap**

1. Domain randomisation (friction, mass, lighting, camera pose) as the first step toward hardware.
2. Learned detection or instance segmentation, then point-cloud grasp poses for cluttered scenes.
3. A wrist camera or second viewpoint, to recover from hidden displacement.
4. Visual RL from pixels (an image encoder with augmentation, e.g. DrQ) to learn perception end to end.
5. Close the learned place's remaining precision gap to the scripted place (finer moves near the goal), then one end-to-end policy for the whole task, for example with Hindsight Experience Replay, which needs a dictionary observation and a reward that can be recomputed for any goal; the "was lifted" condition does not fit that format cleanly.

## Documentation

| Page | What's inside |
|---|---|
| [Results](docs/results.md) | Every number, failure analysis, training curves, the evaluation protocol, how to reproduce, known limitations |
| [How it works](docs/how-it-works.md) | Each stage in depth, the success rule, design decisions, a code map, tests and CI |
| [Engineering challenges](docs/engineering-challenges.md) | Nine problems found during development, their root causes and measured fixes; the end-to-end RL experiment |
| [Instructions](docs/instructions.md) | Words to arm: the plan format, the planner link, validation and grounding, the executor, what the page shows, the 100-instruction evaluation, limits |
| [Remote control](docs/remote-control.md) | The browser demo: watching the AI, taking turns, controls, architecture, measurements, how it stays responsive and safe |
| [Runbook](deploy/RUNBOOK.md) | Run it, share it from your computer, Docker, deploy to Azure Container Apps, operations |
| [Pick policy](models/sac_picklift.zip) · [Place policy](models/sac_place_skill.zip) · [Configuration](config/default.yaml) · [CI workflow](../../.github/workflows/vision-rl-pickplace.yml) | The deployed SAC checkpoints, every setting, and the checks run on every change |

## Topics covered in this project

This project applies topics explained in [My AI Engineering Journey](../../README.md). Each topic page has an **"In our project"** section with the details.

| # | Topic | Used | How it is used here |
|---|---|---|---|
| 11 | [VLA](../../docs/11-vla.md#vision-rl-pick-and-place) | Partly | Vision and action are built: camera → learned policy → arm. The language part is a planner behind a fixed [plan format](docs/instructions.md): instructions become `FIND`/`PICK`/`PLACE` plans that the learned skills carry out. Here the planner is a rule-based stand-in; a trained language model attaches through the same API |
| 13 | [ROS](../../docs/13-ros.md#vision-rl-pick-and-place) | Not yet | Runs as one Python program in simulation; each part maps to a ROS 2 node, the planned step toward a real robot |
| 21 | [Reinforcement Learning](../../docs/21-reinforcement-learning.md#vision-rl-pick-and-place) | Yes | The core of the pick: a SAC policy learns to reach, grasp and lift the cube by trial and error, guided by rewards and penalties |

Related notes: [Image](../../docs/04-image.md) · [Image Resolution](../../docs/05-image-resolution.md).

## Built with

[PyBullet](https://pybullet.org) physics and its Franka Panda model · [OpenCV](https://opencv.org) · [Gymnasium](https://gymnasium.farama.org) · [Stable-Baselines3](https://stable-baselines3.readthedocs.io) with [PyTorch](https://pytorch.org) · [matplotlib](https://matplotlib.org) · [FastAPI](https://fastapi.tiangolo.com) and [uvicorn](https://www.uvicorn.org) · [Docker](https://www.docker.com) · [Azure Container Apps](https://learn.microsoft.com/azure/container-apps/)

## Author and contact

**Rishi Sasanala**, sole author · [rishisasanala@gmail.com](mailto:rishisasanala@gmail.com) · part of [My AI Engineering Journey](../../README.md)
