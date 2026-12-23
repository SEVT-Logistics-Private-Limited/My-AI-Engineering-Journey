<div align="center">

# Pick & Place ABCD

**Tell a robot arm, in plain words, which of four stations to move a block to. It finds the block with its cameras, picks it up, swings it round and sets it down in the right zone, and refuses anything it can't do.**

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/pickplace-abcd.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/pickplace-abcd.yml)
![Python](https://img.shields.io/badge/python-3.10%20%7C%203.12-2563eb)
![Robot](https://img.shields.io/badge/robot-Franka%20Panda-d97706)
![Sim](https://img.shields.io/badge/sim-PyBullet-16a34a)
![Planner](https://img.shields.io/badge/planner-Plan%20Spec%20v2.1-7c3aed)

<img src="assets/abcd-demo.gif" width="800" alt="The ABCD web page on a laptop, playing in a loop: a white Panda arm stands between four stations, A (green) front right, B (blue) back right, C (purple) back left and D (yellow) front left, with the red block at A. The instruction move the block to station C is typed and sent; the plan panel shows Find, Pick, Place at C and End, labelled planner, 7 ms, and each step is ticked off as the arm picks the block at A, swings round and sets it down in C's zone. Then make me a cup of tea is refused: nothing moves and the panel reads UNSUPPORTED_OBJECT, only the red block can be moved. Then put it in the yellow zone moves the block from C to D, and please take the red block to the back-left corner moves it from D to B. The session list ends with 3 done and 1 refused">

*The deployed web demo, re-rendered frame by frame from a logged session at 2× speed: the planner service reads each typed sentence, the arm carries out the plan, and an impossible request is refused without moving anything. [Full-resolution video](assets/abcd-demo.mp4).*

> **Status (23 Dec 2026):** v10 is live, every gate passed and no known problem is open. Every test is under [Results](#results).

| 0 failures | 1,200 / 1,200 | 3,000 / 3,000 |
|:---:|:---:|:---:|
| in every gate, Phases 2–10, manual control and Stage 2 (26 failures found during development, all fixed, none open) | held-out typed sentences read by the planner service and carried out, all 12 station pairs | mixed commands in a row through the whole robot side, refusals included |

**[Try the live demo](https://abcd.yellowsea-1b2af215.centralindia.azurecontainerapps.io/)**: no sign-in. After a quiet spell the first visit takes about 25 seconds (24.3 s measured) while the app starts.

</div>

> [!NOTE]
> **Research prototype.** Built and evaluated in a physics simulator (PyBullet); not yet run on a physical robot. It extends the live [Vision-RL Pick-and-Place](../vision-rl-pickplace) project, which it imports and never changes.

**Live now (December 2026):** type a sentence such as *"move the block to station C"*; the planner service (`planner-v2.1.0`) turns it into a plan, the arm carries it out in 3D while each step ticks off, and a request it can't do is refused with nothing moved. Or press **Take the controls** and drive the arm yourself from a laptop keyboard, a phone's touch stick or a gamepad, then hand back to typed commands. Everyone who opens the link gets their own robot (up to 10 at once; an 11th waits in line).

**On this page:** [Robot and simulation](#robot-and-simulation) · [Problem](#problem) · [What I built](#what-i-built) · [Results](#results) · [Give it a command](#give-it-a-command) · [How it works](#how-it-works) · [System architecture](#system-architecture) · [Run it](#run-it) · [Limits](#limits-and-next-steps) · [Learn more](#learn-more)

## Robot and simulation

| | |
|---|---|
| **Robot** | Franka Emika Panda, the same arm as in Vision-RL: 7 joints, a two-finger gripper that opens 8 cm, a fixed base. It turns about its first joint to reach the four stations, within the real arm's ±166° |
| **Simulator** | [PyBullet](https://pybullet.org), a 3D physics simulator (gravity, contact, friction): 240 physics steps and 24 control steps a second |
| **Cameras** | Four colour-and-depth (RGB-D) cameras, one above each station, 320 × 240, simulated in PyBullet |
| **Object** | One red cube, 4 cm, 100 g |
| **How it moves** | The pick is Vision-RL's, learned by reinforcement learning and not retrained; place, turns and swings are programmed |
| **Computer** | An ordinary CPU, no graphics card; the browser draws the arm in 3D (three.js) |

## Problem

The live project picks a cube from one box in front of the arm. Real cells have several work areas: parts arrive at one station and must go to another, and the operator should be able to say so in plain words. ABCD puts four stations around one Panda arm and asks it to move the block between any two of them, all 12 pairs, with **0 failures** under the repository's [quality bar](../../ROADMAP.md#quality-bar-zero-failures).

```text
          A (+45°)        D (−45°)
              \              /
                 [ PANDA ]
              /              \
          B (+130°)       C (−130°)
```

The hard part was not adding learning but **reusing it safely**: the live project's learned pick and planned place run unchanged at every station, and everything new is maths and checks that can be tested exactly.

## What I built

- **Station frames, not retraining:** each station is the live project's front box turned about the base joint. Thin adapters show the simulator to the skills in the station's own frame, so the learned pick and the planned place work at all four stations without a single retrained weight. Equivalence tests prove the skills see exactly the front box, bit for bit at 0°.
- **Four cameras and a search:** one masked camera per station finds the block wherever it is, and confirms a station is empty.
- **Turn and swing:** scripted joint-1 moves (minimum jerk) with their limits checked every tick, and a transport re-grasp that centres the block in the hand before every swing.
- **Checks after every step:** pick, carry, place and let-go each have a bounded, logged recovery. A step that cannot recover stops safely with a stage label (`plan` · `perception` · `turn` · `grasp` · `transit` · `limit` · `place`).
- **Plain-language commands, read by a separate service:** the planner side's release `planner-v2.1.0` (a rule grammar, not a trained model) answers with a plan in the shared Plan Spec v2.1; the robot checks every plan before it moves. A built-in rule planner is the labelled fallback.
- **Drive it by hand, too:** keyboard, touch stick or gamepad, on your own robot, between typed commands. Every tick goes through code-enforced limits (workspace box, 1 cm and 5° per tick, joint-1 guard, dead-man); changing station reuses the gated swing and turn, or turn the arm yourself about its base (speed, acceleration, grip and contacts checked every tick); a 360° orbit camera, and "forward" follows it; the hand-back checks the block is where a command can start from.
- **Web demo on Azure:** its own Container App next to the live one; no sign-in, scales to zero.
- **Data for what comes next (Stage 2):** a LeRobot-format recorder that changes nothing and replays bit for bit, a safety-filtered takeover switch, and a small expert dataset.

Problems found and fixed along the way:

| Problem | Fix | Effect |
|---|---|---|
| The live pick sometimes grips a tipped cube by its edges; set down, it balances on a corner (F2) | Narrow-hold check: set down and re-pick, at most 3 times, logged | Phase 2 equivalence gate passes |
| Off-centre holds turn or slide during the swing, invisible to the robot (F9) | Transport re-grasp: set down, look, centred pick before every swing | Every swing 300/300 |
| An HTTP keep-alive race made 1 plan in 3,600 fall back (F12) | One safe retry on a new connection; shorter idle pool | Every plan from the planner, 0 fallbacks |

All of them, with root causes, fixes and regression tests: [Failures](docs/failures.md).

## Results

Every gate as measured, each on fresh seeds and at a fixed commit, 0 failures required. A single failure stopped the gate until it had a root cause, a fix and a regression test; then the gate was rerun from 0 on new seeds.

| Phase | What it proves | Result |
|---|---|---|
| 0–1 | Set-up, guardrails, stations, frame maths, joint-limit audit | **Done** ([design](docs/design.md)) |
| 2 | The skills see exactly the front box at every station | **PASS** all five equivalence tests ([results](docs/design.md#phase-2-gate-results)) |
| 3 | Four cameras find the block, or an empty station | **PASS** 1,200 · 1,200 · 300 ([results](docs/design.md#phase-3-gate-results)) |
| 4 | Turn to each station and pick, flat and rotated | **PASS** 2,400/2,400 ([results](docs/design.md#phase-4-gate-results)) |
| 5 | Swing between stations without a drop, 12 pairs | **PASS** 3,600/3,600 ([results](docs/design.md#phase-5-gate-results)) |
| 6 | The full chain, find to place, flat and rotated | **PASS** 7,200/7,200 · learned place 1,800/1,800 ([results](docs/design.md#phase-6-gate-results)) |
| 7 | Executor, Plan Spec v2, rule planner | **PASS** 60/60 · 34/34 · 3,600/3,600 ([results](docs/design.md#phase-7-gate-results)) |
| 8 | Release verification: the whole robot side at one commit | **PASS** matrices 3,600/3,600 × 2 · **3,000/3,000** mixed in a row ([results](docs/results.md#phase-8-release-verification)) |
| 9 | The planner service reads held-out sentences, end to end | **PASS** 60/60 · **1,200/1,200** moves · **144/144** refusals ([results](docs/results.md#phase-9-the-planner-sides-release)) |
| 10 | The web demo's own code path, with the planner service | **PASS** 300/300: 252/252 moves, 48/48 refusals, 0 fallbacks ([web demo](docs/web_demo.md#phase-10-gate-18-dec-2026-pass)) |
| Manual | Drive by hand (careful, wandering and abusive operators), with the crane turn and any camera angle, then a typed command | **PASS** 300/300 safety, controls (never left between stations with the hand keys dead, F24), hand-back and next command · 100/100 refusals ([manual control](docs/web_demo.md#manual-control-gate-v3-no-dead-controls-21-dec-2026-pass)) |
| Many visitors | 10 at once, a robot each, and an 11th waiting in line | **PASS** 330/330 commands · 330/330 hand drives; on the live link (v6) 33/33 · 33/33 ([web demo](docs/web_demo.md#multi-user-check-21-dec-2026-pass)) |
| Real browser | The page itself, laptop and phone layouts, on the live link | **PASS** 54/54 on v10 (3 of 3 runs), v9 (3 of 3), v8 (1 run) and v7 (2 of 2) ([web demo](docs/web_demo.md#live-versions)) |
| Stage 2 | Recording, takeover and an expert dataset | **PASS** 300/300 · 300/300 · 144/144 ([data](docs/stage2_data.md#gate-results)) |

- **Phase 8** (commit `611d0d9`, 10,200 commands): 3,000 mixed commands in a row (2,435 moves, 565 refusals of five kinds), 0 fallbacks; place error 3.91 mm mean, 23.82 mm max (zone half-width 50 mm); the most any refusal moved the arm or block was 7.88e-06 (rule < 1e-4).
- **Phase 9** (`planner-v2.1.0`, commit `2d93d7d`): sentences drawn from the release commit, so neither side could tune on them; every pair 100/100, every refusal category 24/24; place error 4.00 mm mean; 2.79 s per move.
- **What "0 in 3,000" means:** the failure rate is below 0.1% (95% confidence). For Phase 9, moves below 0.25% and refusals below 2.1%.
- **Deployed:** v10, live since 23 Dec 2026 ([every version and its live checks](docs/web_demo.md#live-versions)). First deploy 18 Dec 2026 ([record](docs/web_demo.md#deployed-18-dec-2026)).
- **Tests:** 701 unit, regression and integration tests in CI on Python 3.10 and 3.12, run in parallel (`pytest -n auto`); every PR also runs the live project's 775 tests and proves no live file changed ([`check_live_untouched.sh`](scripts/check_live_untouched.sh)).

Every number, every decision and the data: [Results](docs/results.md), [Design](docs/design.md), [docs/data](docs/data).

## Give it a command

Type *"move the block to station C"* (or *"put it in the yellow zone"*, *"take the red block to the back-left corner"*). The planner service turns the sentence into a checked plan (`FIND → PICK → PLACE → END`), and the arm carries it out while each step ticks off. *"Make me a cup of tea"* is refused, and nothing moves.

| 1,200 / 1,200 | 144 / 144 | 2.79 s |
|:---:|:---:|:---:|
| held-out sentences ending with the block in the right zone | requests refused correctly, nothing moved | per move in the Phase 9 gate |

How the planner (the "brain") and the robot (the "body") are connected:

- **One contract, no shared code.** The robot sends the sentence and the scene; the planner answers with a plan or an error code, both defined by Plan Spec v2.1 and 60 shared test cases that both sides run.
- **Never trusted blindly.** Names, order and destination are checked before anything moves; another object, a station that doesn't exist, the block already there or a wrong "from" is refused with nothing moved.
- **Never stuck.** If the service is slow or down (5 s), the built-in rule planner answers and the result says "fallback".

```mermaid
sequenceDiagram
    participant B as Browser
    participant S as Server (FastAPI)
    participant W as Simulation process
    participant P as Planner service<br/>planner-v2.1.0
    B->>S: "move the block to station C"
    S->>W: command
    W->>P: POST /plan (sentence + scene)
    P-->>W: FIND, PICK, PLACE C, END (or an error code)
    Note over W: check schema, names, order
    alt refused
        W-->>B: refused, nothing moved
    else plan accepted
        loop FIND, PICK, PLACE
            W-->>B: step running, then done (checked)
        end
        W-->>B: done, block seen at C only
    end
```

Try it in the [live demo](https://abcd.yellowsea-1b2af215.centralindia.azurecontainerapps.io/). The contract and how to test a planner against it: [Planner integration](docs/planner_integration.md).

**Or drive it by hand.** Press *Take the controls*: WASD or arrows move the hand ("forward" is always into the screen, from any camera angle), E/Q up and down, Z/X twist the wrist, J/L turn the whole arm about its base (empty or carrying the block; let go anywhere and it glides onto the nearest station, where every control works), Space opens or closes the gripper, 1–3 set the speed, A–D carry the block (or turn) to another station, Esc hands back. Drag to orbit the camera, wheel or pinch to zoom; presets Front, A–D and Top. On a phone: the touch stick and hold buttons (↶ ↷ turn); a gamepad works too (LB/RB turn). Typed commands wait while you drive and then start from the world you left. Controls, limits and the gate: [Manual control](docs/web_demo.md#manual-control-drive-it-by-hand).

## How it works

```mermaid
flowchart LR
    A["Typed sentence"] --> B["Planner service<br/>Plan Spec v2.1"]
    B --> C["Check the plan<br/>or refuse"]
    C --> D["FIND<br/>four masked cameras"]
    D --> E["PICK at a<br/>turn, live learned pick,<br/>hold checks"]
    E --> F["Re-grasp + SWING<br/>centred hold,<br/>scripted joint-1 move"]
    F --> G["PLACE in b's zone<br/>live place, place and<br/>let-go checks"]
    G --> H["END<br/>seen at b only"]
```

- **Reuse, then prove it:** the live skills run unchanged inside station frames, and the equivalence gate proves they see exactly the front box. New motion (turn, swing) is scripted maths with limits checked every tick.
- **Every step checks itself:** then recovers a bounded number of times, then stops safely with its stage label. A safe stop counts as a failure in every gate.
- **The world is kept:** sessions keep the block where the last command left it, so commands chain.

Layout, joint-limit audit, adapters and every decision: [Design](docs/design.md).

## System architecture

```mermaid
flowchart LR
    subgraph USER["Your browser: laptop or phone"]
        UI["3D view (the live project's viewer)<br/>instruction box, plan panel,<br/>drive panel: keys, touch, gamepad"]
    end
    subgraph APP["Azure Container App abcd: 0–1 replicas, scale to zero"]
        SRV["FastAPI server<br/>page, /healthz, one WebSocket per page,<br/>rate limits, waiting line"]
        SIM["One simulation process per page<br/>(up to 10), 24 Hz, PyBullet + ABCD executor<br/>exactly as the gates run it"]
        PLN["Planner service<br/>planner-v2.1.0<br/>127.0.0.1:8100, inside the container"]
    end
    UI <-- "WebSocket: commands and controls up,<br/>poses and plan steps down" --> SRV
    SRV <-- "queues" --> SIM
    SIM -- "POST /plan, 5 s,<br/>then the rule fallback" --> PLN
```

- **A robot each:** every page gets its own simulation process, so 10 people on the same link each drive their own arm; nobody's commands reach anyone else's robot. An 11th page waits in line and gets the next free robot; while someone waits, a robot unused for 2 minutes is handed on. A crash restarts only that page's simulation. Measured with 10 pages at once on the app's 2 vCPU: [Many visitors at once](docs/web_demo.md#many-visitors-at-once-one-robot-each).
- **Costs nothing when idle:** it scales to zero a few minutes after the last tab closes. A page with no command for 10 minutes pauses (press Resume), so a forgotten tab can't keep it running.
- **Limits:** 10 robots and 20 pages at once (12 per address), one command every 3 s per page, 200 characters per instruction.
- **Secure by default:** strict content-security policy, files served only from fixed tables, non-root container, pinned and hash-checked dependencies; token mode is one command away (`deploy_abcd.sh rotate-token`).
- **The GIF above** is a real session ([`record_demo.py`](scripts/record_demo.py)), re-rendered frame by frame through the real page ([`render_demo.js`](scripts/render_demo.js)).

Deploy, cost and the deployed record: [Web demo](docs/web_demo.md).

## Run it

Python 3.10+, no GPU.

```bash
git clone https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey.git
cd My-AI-Engineering-Journey/projects/pickplace-abcd
python -m venv .venv && source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt     # the live project (editable), then this package
```

```bash
python scripts/run_task.py --from A --to C                                     # one command; --instruct "..." (repeatable), --planner-url URL
ABCD_PUBLIC=1 uvicorn --factory pickplace_abcd.web.server:serve --port 8000   # the web demo at http://127.0.0.1:8000/
pytest -q -n auto                                                              # the test suite, in parallel (as CI runs it); plain pytest -q runs it serially
scripts/check_live_untouched.sh                                                # guard: no live file changed, live tests pass
```

<details>
<summary>Every gate's command</summary>

```bash
python scripts/limit_audit.py       # joint-limit audit: sets the back stations' angle
python scripts/equivalence.py       # Phase 2 gate: E0, E-IK, E2-free, E1, E2 (about 15 min on 4 cores)
python scripts/perception_gate.py   # Phase 3 gate: detection, four-camera search, empty stations (about 2 min)
python scripts/pick_gate.py         # Phase 4 gate: turn to each station, then pick, 2,400 episodes (about 11 min on 4 cores)
python scripts/swing_gate.py        # Phase 5 gate: 12 swings x 300, margin, rebase, hand-over, 4,200 episodes (about 32 min on 4 cores)
python scripts/chain_gate.py --learned  # Phase 6 gate: full chain a->b, 12 x 300 flat + 12 x 300 rotated, plus the learned place (about 75 min on 4 cores)
python scripts/executor_gate.py --seeds 35000-38599 --scale 0.1  # Phase 7 gate: shared cases, stops before motion, 12 x 300 commands
python scripts/verify_abcd.py --tests mixed --mixed-seeds 17200-20199 --scale 0.1  # Phase 8: release run (see docs/results.md)
python scripts/phase9_gate.py --key prep-smoke --seeds 43000-44343 --scale 0.05  # Phase 9: the planner reads typed sentences (see docs/planner_integration.md)
python scripts/demo_gate.py --planner-url http://127.0.0.1:8100 --seeds 46000-46299 --trial 6  # Phase 10: the web demo's code path, planner service running (see docs/web_demo.md)
python scripts/manual_gate.py --seeds 20000-20029 --out /tmp/mg   # manual control: three operator styles, then a typed command (see docs/web_demo.md)
python scripts/record_gate.py --seeds 34200-34499 --scale 0.1 --out /tmp/rec   # Stage 2.2: recording changes nothing, replays exactly
python scripts/takeover_gate.py --seeds 34500-34799 --scale 0.1 --out /tmp/to  # Stage 2.3: fault -> safe stop -> filtered takeover -> success
python scripts/make_dataset.py --seeds 28000-28143 --out /tmp/abcd_expert_v1  # Stage 2.4: small LeRobot v2.1 dataset (tuning seeds)
```

The examples use tuning seeds (10000–49999); gates use 50000–89999 and the final mixed run 90000+, and a gate seed is never reused after a failure.

</details>

## Limits and next steps

- **Simulation only:** PyBullet, one red block, four fixed stations; not yet run on a physical robot.
- **The planner reads with a rule grammar,** agreed in Plan Spec v2.1, not a trained language model; sentences outside it are refused rather than guessed.
- **Guards around learned skills:** the 0-failure results rely on scripted checks and recoveries around the live project's learned pick and planned place.

Next ([roadmap](ROADMAP.md)): a staged move to a learned (VLA) Physical AI stack and a mobile-manipulation use case in Isaac Lab. Stage 1 (decision record) is waiting for the lead's sign-off; Stage 2 (data foundations) is done; nothing paid starts before the sign-off. Details: [Physical AI direction](docs/physical_ai_direction.md).

## Learn more

| Page | What's inside |
|---|---|
| [Results](docs/results.md) | Phase 8 and 9 in full: every number, the release run, the planner side's release |
| [Design](docs/design.md) | Layout, joint-limit audit, adapters, every decision, Phases 1–7 gate results |
| [Failures](docs/failures.md) | All 26 failures found during development: root cause, fix and regression test |
| [Planner integration](docs/planner_integration.md) | The Plan Spec v2.1 contract and how to test a planner against it |
| [Web demo](docs/web_demo.md) | What runs, the Phase 10 gate, manual control and its gate, deploy to Azure, cost, the deployed record |
| [Stage 2 data](docs/stage2_data.md) | The LeRobot-format recorder, the takeover switch, the expert dataset |
| [Physical AI direction](docs/physical_ai_direction.md) · [Stage 1 decisions](docs/stage1_decision_record.md) | The staged plan toward a learned stack, and the decisions awaiting sign-off |

<details>
<summary>Code map</summary>

| File | What it holds |
|---|---|
| [config/abcd.yaml](config/abcd.yaml) | Stations, station frame, joint limits, camera masks, turn and swing limits |
| [src/pickplace_abcd/frames.py](src/pickplace_abcd/frames.py) | World ↔ station rotation for points, yaws and actions |
| [src/pickplace_abcd/stations.py](src/pickplace_abcd/stations.py) | Layout loading and `validate()` |
| [src/pickplace_abcd/adapters.py](src/pickplace_abcd/adapters.py) | `FramedScene`, `FramedCamera`: the simulator seen from a station |
| [src/pickplace_abcd/controller.py](src/pickplace_abcd/controller.py) | `StationController`: the live arm controller in a station's frame |
| [src/pickplace_abcd/env.py](src/pickplace_abcd/env.py) | `StationPickPlaceEnv`: the live env at any station (`set_station`) |
| [src/pickplace_abcd/world.py](src/pickplace_abcd/world.py), [cameras.py](src/pickplace_abcd/cameras.py) | The station world (drop zones) and the four masked station cameras with the search FIND |
| [src/pickplace_abcd/pick.py](src/pickplace_abcd/pick.py), [release.py](src/pickplace_abcd/release.py) | `ABCDRelease`: the live hybrid controller plus the pick, place and let-go checks (F2, F4, F5, F8, F10) |
| [src/pickplace_abcd/reseat.py](src/pickplace_abcd/reseat.py) | `reseat`: the transport grasp before a swing (F9, F11) |
| [src/pickplace_abcd/chain.py](src/pickplace_abcd/chain.py) | `ABCDChain`: pick at a, re-seat, swing, place in b's zone, and the final check |
| [src/pickplace_abcd/motion.py](src/pickplace_abcd/motion.py) | `turn_to` and `swing`: the scripted joint-1 moves (minimum jerk), limits checked every tick |
| [src/pickplace_abcd/boundary.py](src/pickplace_abcd/boundary.py), [equivalence.py](src/pickplace_abcd/equivalence.py) | Equivalence tests E0, E-IK, E2-free, E1, E2 |
| [src/pickplace_abcd/executor.py](src/pickplace_abcd/executor.py) | `ABCDExecutor`: sessions (the block kept between commands) and commands: read, look, plan, then FIND, PICK, PLACE, END |
| [src/pickplace_abcd/planning/](src/pickplace_abcd/planning/) | Plan Spec v2.1 (vendored from the planner side), the rule planner, the planner client (5 s, checked, fallback) |
| [src/pickplace_abcd/manual.py](src/pickplace_abcd/manual.py), [controls.py](src/pickplace_abcd/controls.py) | `ManualControl`: drive by hand, every tick through the safety limits, station changes through the gated motions, the crane turn (F19–F21, F24), the checked hand-back (F15–F18) |
| [src/pickplace_abcd/web/](src/pickplace_abcd/web/), [web/](web/) | The web demo: server (one robot per page, a waiting line), simulation worker, the page; [web/drive.js](web/drive.js) reads the keyboard, touch stick and gamepad; [web/camera.js](web/camera.js) is the orbit camera |
| [src/pickplace_abcd/data/](src/pickplace_abcd/data/) | Stage 2: LeRobot v2.1 schema, recorder, writer and validator, takeover switch with its safety filter |
| [deploy/](deploy/) | Dockerfile, locked requirements and `deploy_abcd.sh` for the Azure Container App |

</details>

**Rishi Sasanala** · [Portfolio home](../../README.md)
