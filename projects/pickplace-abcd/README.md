<div align="center">

# Pick & Place ABCD

**Tell a robot arm, in plain words, which of four stations to move a block to. It finds the block with its cameras, picks it up, swings it round and sets it down in the right zone, and refuses anything it can't do.**

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/pickplace-abcd.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/pickplace-abcd.yml)
![Python](https://img.shields.io/badge/python-3.10%20%7C%203.12-2563eb)
![Sim](https://img.shields.io/badge/sim-PyBullet-16a34a)
![Planner](https://img.shields.io/badge/planner-Plan%20Spec%20v2.1-7c3aed)

<img src="assets/abcd-demo.gif" width="800" alt="The ABCD web page on a laptop, playing in a loop: a white Panda arm stands between four stations, A (green) front right, B (blue) back right, C (purple) back left and D (yellow) front left, with the red block at A. The instruction move the block to station C is typed and sent; the plan panel shows Find, Pick, Place at C and End, labelled planner, 7 ms, and each step is ticked off as the arm picks the block at A, swings round and sets it down in C's zone. Then make me a cup of tea is refused: nothing moves and the panel reads UNSUPPORTED_OBJECT, only the red block can be moved. Then put it in the yellow zone moves the block from C to D, and please take the red block to the back-left corner moves it from D to B. The session list ends with 3 done and 1 refused">

*The deployed web demo, re-rendered frame by frame from a logged session at 2× speed: the planner service reads each typed sentence, the arm carries out the plan, and an impossible request is refused without moving anything. [Full-resolution video](assets/abcd-demo.mp4).*

| 0 failures | 1,200 / 1,200 | 3,000 / 3,000 |
|:---:|:---:|:---:|
| in every gate, Phases 2–10 and Stage 2 (14 failures found during development, all fixed, none open) | held-out typed sentences read by the planner service and carried out, all 12 station pairs | mixed commands in a row through the whole robot side, refusals included |

**[Try the demo](https://abcd.yellowsea-1b2af215.centralindia.azurecontainerapps.io/)**: no sign-in. It runs only while someone has it open: the first visit after a quiet spell takes about 25 seconds (24.3 s measured) while the app starts.

</div>

> [!NOTE]
> **Research prototype.** Built and evaluated in a physics simulator (PyBullet); not yet run on a physical robot. It extends the live [Vision-RL Pick-and-Place](../vision-rl-pickplace) project, which it imports and never changes.

**On this page:** [Problem](#problem) · [What I built](#what-i-built) · [Results](#results) · [Failures found and fixed](#failures-found-and-fixed) · [How it works](#how-it-works) · [Web demo](#web-demo) · [Run it](#run-it) · [Project map](#project-map) · [Limits and next steps](#limits-and-next-steps)

## Problem

The live project picks a cube from one box in front of the arm. Real cells have several work areas: parts arrive at one station and must go to another, and the operator should be able to say so in plain words. ABCD puts four stations around one Panda arm and asks it to move the block between any two of them, all 12 pairs, with **0 failures** under the repository's [quality bar](../../ROADMAP.md#quality-bar-zero-failures).

```
          A (+45°)        D (−45°)
              \              /
                 [ PANDA ]
              /              \
          B (+130°)       C (−130°)
```

The hard part was not adding learning but **reusing it safely**: the trained pick and place skills (3,600/3,600 in the live project) run unchanged at every station, and everything new is maths and checks that can be tested exactly.

## What I built

- **Station frames, not retraining:** each station is the live project's front box turned about the base joint. Thin adapters show the simulator to the skills in the station's own frame, so the learned pick and place work at all four stations without a single retrained weight. Equivalence tests prove the skills see exactly the front box, bit for bit at 0°.
- **Four cameras and a search:** one masked camera per station finds the block wherever it is, and confirms a station is empty.
- **Turn and swing:** scripted joint-1 moves (minimum jerk) with their limits checked every tick, and a transport re-grasp that centres the block in the hand before every swing.
- **Checks after every step:** pick (narrow and diagonal holds, a block left on its edge), carry (slip, contacts), place (off the zone, tipped, lost) and let-go, each with a bounded, logged recovery. A step that cannot recover stops safely with a stage label (`plan` · `perception` · `turn` · `grasp` · `transit` · `limit` · `place`).
- **An executor that keeps the world:** sessions keep the block where the last command left it. Each command is read, looked at, planned, then FIND → PICK → PLACE → END.
- **Plain-language commands, read by a separate service:** the planner side's release `planner-v2.1.0` (a rule grammar, not a trained model) reads the sentence and answers with a plan in the shared Plan Spec v2.1; the robot checks every plan before it moves and refuses what it should not do. A built-in rule planner is the labelled fallback.
- **Web demo on Azure:** type a sentence in a browser and watch it run in 3D. Its own Container App next to the live one: no sign-in, scales to zero, and pauses a forgotten tab so it can.
- **Data for what comes next (Stage 2):** a LeRobot-format recorder that changes nothing and replays bit for bit, a safety-filtered takeover switch, and a small expert dataset, the foundation for a learned policy later.

## Results

Every gate as measured, each on fresh seeds and at a fixed commit, 0 failures required. A single failure stopped the gate until it had a root cause, a fix and a regression test; then the gate was rerun from 0 on new seeds. Full write-ups: [results](docs/results.md), [design](docs/design.md), [failures](docs/failures.md); data in [docs/data](docs/data).

| Phase | What it proves | Gate | Result |
|---|---|---|---|
| 0 | Set-up and guardrails | Package imports the live project; guard passes; live suite passes | **Done** |
| 1 | Stations, frame maths, joint-limit audit | Frame tests; audit; `validate()` accepts the layout and rejects bad ones | **Done** ([design](docs/design.md)) |
| 2 | The skills see exactly the front box at every station | E0 no bypass; E-IK 4 × 1,000; E2-free; E1 300 bit-identical at 0°; E2 3,000 same outcomes | **PASS** all five ([results](docs/design.md#phase-2-gate-results)) |
| 3 | Four cameras find the block, or an empty station | Detection 4 × 300; search 1,200; empty 300 | **PASS** 1,200 · 1,200 · 300 ([results](docs/design.md#phase-3-gate-results)) |
| 4 | Turn to each station and pick | 4 stations × 300, flat and rotated | **PASS** 2,400/2,400 ([results](docs/design.md#phase-4-gate-results)) |
| 5 | Swing between stations without a drop | 12 pairs × 300; margin, rebase, hand-over | **PASS** 3,600/3,600 · 600/600 · 4,200 · 4,200 ([results](docs/design.md#phase-5-gate-results)) |
| 6 | The full chain, find to place | 12 × 300 flat; 12 × 300 rotated; learned place 1,800 | **PASS** 3,600/3,600 · 3,600/3,600 · 1,800/1,800 ([results](docs/design.md#phase-6-gate-results)) |
| 7 | Executor, Plan Spec v2, rule planner | 60 shared cases; 34 stops; 12 × 300 commands | **PASS** 60/60 · 34/34 · 3,600/3,600 ([results](docs/design.md#phase-7-gate-results)) |
| 8 | Release verification, the whole robot side at one commit | Contract, stops, rotated and flat matrices, 3,000 mixed in a row | **PASS** 60/60 · 34/34 · 3,600/3,600 · 3,600/3,600 · 3,000/3,000 ([results](docs/results.md#phase-8-release-verification)) |
| 9 | The planner side's service reads held-out sentences, end to end | Health; 60 shared cases; 12 × 100 moves; 6 × 24 refusals | **PASS** 60/60 · 1,200/1,200 · 144/144 ([results](docs/results.md#phase-9-the-planner-sides-release)) |
| 10 | The web demo's own code path, with the planner service | 4 chains × 75 commands in a row | **PASS** 300/300: 252/252 moves, 48/48 refusals, 0 fallbacks ([web demo](docs/web_demo.md#phase-10-gate-18-dec-2026-pass)) |

**Phase 8 in numbers** (commit `611d0d9`, 10,200 commands): every pair 300/300 in both matrices; 3,000 mixed commands in a row (2,435 moves, 565 refusals of five kinds); every plan from the planner, 0 fallbacks; place error 3.91 mm mean, 23.82 mm max (zone half-width 50 mm); slip in the hand at most 3.03 mm (limit 10 mm); the most any refusal moved the arm or block was 7.88e-06 (rule < 1e-4). 0 in 3,000 bounds the failure rate below 0.1% (95% confidence).

**Phase 9 in numbers** (release `planner-v2.1.0`, commit `2d93d7d`): sentences drawn from the release commit so neither side could tune on them; 1,200/1,200 moves (every pair 100/100, every plan from the planner), 144/144 refusals (every category 24/24, nothing moved); place error 4.00 mm mean; 2.79 s per move. Move failure rate below 0.25%, refusal failure rate below 2.1% (95% confidence).

**Stage 2: data foundations** ([details](docs/stage2_data.md#gate-results)):

| Gate | Result |
|---|---|
| Record: recording changes nothing (bit-identical on vs off) and every episode replays exactly | **PASS** 300/300 on every check (143,432 frames) |
| Takeover: fault → labelled safe stop → safety-filtered operator → hand back → autonomous success | **PASS** 300/300 on every check (step ≤ 1 cm, 0 outside the box, 0 limit stops) |
| Expert dataset (LeRobot v2.1), validated and replayed | **PASS** 144/144 (74,815 frames); converts to LeRobot v3.0, 4/4 shards, numeric columns identical |

**Deployed** (18 Dec 2026, [record](docs/web_demo.md#deployed-18-dec-2026)): health ok with planner v2.1.0; browser smoke test 3/3 moves and 2/2 refusals, all read by the planner service; first visit after idle 24.3 s, then about 0.9 s per request.

**Tests:** 610 unit, regression and integration tests run in CI on Python 3.10 and 3.12, plus CodeQL, dependency audit and link checks; every PR also runs the live project's 770 tests and proves no live file changed ([`check_live_untouched.sh`](scripts/check_live_untouched.sh)).

## Failures found and fixed

14 failures were found during development, and **all 14 are fixed; none are open.** Each stopped its gate or check until it had a root cause, a fix and a regression test (all in [docs/failures.md](docs/failures.md)); every gate now passes with 0 failures.

| # | Where | Root cause, in short | Fix |
|---|---|---|---|
| F1 | Phase 2 test | The test drew unreachable targets and never went home | Reachable targets only, home before each |
| F2 | Phase 2, place | The live pick sometimes grips a tipped cube by its edges; set down, it balances on a corner | Narrow-hold check: set down, re-pick (≤ 3, logged) |
| F3 | Phase 2 test | A fingertip struck the floor for one tick, front run too | The contact-free test switches floor contact off and fails on any contact |
| F4 | Phase 2, place | A wide, tilted hold slips out as the cube meets the table | Place check from robot-side signals; re-pick and place again |
| F5 | Phase 2, place | The live place carries the hand, not the off-centre cube | Caught by the F4 place check |
| F6 | CI | Tests pinned one seed's chaotic trajectory; other builds round differently | Regression tests inject each failure instead |
| F7 | Phase 5 tuning | The carry check counted the palm touching the block as a collision | Palm + fingers count as the grasp |
| F8 | Phase 5 tuning | A cube set down from a diagonal hold stayed balanced on an edge | Seen standing → pushed over before the next pick |
| F9 | Phase 5 tuning | Off-centre holds turn or slide during the swing, invisible to the robot | Transport re-grasp: set down, look, centred pick before every swing |
| F10 | Phase 6 tuning | A finger kept pinching the cube after opening, carrying it away | Let-go check: still touching → close, lower, open again |
| F11 | Phase 6 tuning | Re-grasping a turned block at a back box's edge put joint 1 past its margin | Re-grasp on the station's centre line |
| F12 | Phase 7 gate | HTTP keep-alive race made 1 plan in 3,600 fall back | One safe retry on a new connection; shorter idle pool |
| F13 | Stage 2 record | Replay missed a world edit (the goal marker swap), 1 in 300 diverged | Log and replay every call that changes the simulation; refuse any other |
| F14 | Stage 2 v3 conversion | Dataset rows had different fields | One flat set of fields for every row; `validate` refuses a mismatch |

## How it works

```mermaid
flowchart LR
    A["Typed sentence"] --> B["Planner service<br/>planner-v2.1.0<br/>Plan Spec v2.1"]
    B --> C["Checks the plan<br/>schema, names, order;<br/>refuses what it can't do"]
    C --> D["FIND<br/>four masked cameras"]
    D --> E["PICK at a<br/>turn, live learned pick,<br/>hold checks"]
    E --> F["Re-grasp + SWING<br/>centred hold,<br/>scripted joint-1 move"]
    F --> G["PLACE in b's zone<br/>live place, place and<br/>let-go checks"]
    G --> H["END<br/>seen at b only"]
```

- **One contract, no shared code:** the robot sends the sentence and the scene; the planner answers with a plan or an error code, both defined by Plan Spec v2.1 and a shared set of 60 test cases that both sides run. If the service is slow or down, the built-in rule planner answers and the result says "fallback".
- **The plan is never trusted blindly:** names, order and destination are checked before anything moves; a request for another object, a station that doesn't exist, the block already there or a wrong "from" is refused with nothing moved.
- **Reuse, then prove it:** the live skills run unchanged inside station frames, and the equivalence gate proves they see exactly the front box. New motion (turn, swing) is scripted maths with limits checked every tick.
- **Every step checks itself:** then recovers a bounded number of times, then stops safely with its stage label. A safe stop counts as a failure in every gate.

More: [design](docs/design.md) (layout, joint-limit audit, adapters, every decision), [planner integration](docs/planner_integration.md) (the contract and how to test a planner against it).

## Web demo

**[Open the demo](https://abcd.yellowsea-1b2af215.centralindia.azurecontainerapps.io/)**, type *"move the block to station C"* and watch the plan run. Write-up: [docs/web_demo.md](docs/web_demo.md).

- **What runs:** a FastAPI server, the simulation in its own process, the planner service inside the same container, and a page that draws the live project's 3D viewer. One shared robot: everyone watching sees the same arm; one command at a time.
- **Gated like the robot:** 300/300 commands in a row through the demo's own code path, with the planner service reading every sentence.
- **Costs nothing when idle:** 0–1 replicas on Azure Container Apps; it scales to zero a few minutes after the last tab closes. A page with no command for 10 minutes pauses (press Resume), so a forgotten tab can't keep it running. Limits: 20 pages, 4 per address, one command every 3 s per page, 200 characters.
- **Secure by default:** strict content-security policy, files served only from fixed tables, non-root container, pinned and hash-checked dependencies; token mode is one command away (`deploy_abcd.sh rotate-token`).
- **The GIF above** is a real session ([`record_demo.py`](scripts/record_demo.py)), re-rendered frame by frame through the real page on a virtual clock ([`render_demo.js`](scripts/render_demo.js)), the same method as the live project's demo.

## Run it

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt     # the live project (editable), then this package
pytest -q
python scripts/run_task.py --from A --to C                     # one command; --instruct "..." (repeatable), --planner-url URL
ABCD_PUBLIC=1 uvicorn --factory pickplace_abcd.web.server:serve --port 8000   # the web demo at http://127.0.0.1:8000/
scripts/check_live_untouched.sh     # guard: no live file changed, live tests pass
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
python scripts/record_gate.py --seeds 34200-34499 --scale 0.1 --out /tmp/rec   # Stage 2.2: recording changes nothing, replays exactly
python scripts/takeover_gate.py --seeds 34500-34799 --scale 0.1 --out /tmp/to  # Stage 2.3: fault -> safe stop -> filtered takeover -> success
python scripts/make_dataset.py --seeds 28000-28143 --out /tmp/abcd_expert_v1  # Stage 2.4: small LeRobot v2.1 dataset (tuning seeds)
```

The examples use tuning seeds (10000–49999); gates use 50000–89999 and the final mixed run 90000+, and a gate seed is never reused after a failure.

</details>

## Project map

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
| [src/pickplace_abcd/web/](src/pickplace_abcd/web/), [web/](web/) | The web demo: server, simulation worker, the page |
| [src/pickplace_abcd/data/](src/pickplace_abcd/data/) | Stage 2: LeRobot v2.1 schema, recorder, writer and validator, takeover switch with its safety filter |
| [deploy/](deploy/) | Dockerfile, locked requirements and `deploy_abcd.sh` for the Azure Container App |
| [docs/results.md](docs/results.md), [design.md](docs/design.md), [failures.md](docs/failures.md) | Every gate's result; every decision; every failure with its root cause |
| [docs/planner_integration.md](docs/planner_integration.md), [web_demo.md](docs/web_demo.md), [stage2_data.md](docs/stage2_data.md) | The planner contract, the web demo and its deploy, the data foundations |
| [docs/physical_ai_direction.md](docs/physical_ai_direction.md), [stage1_decision_record.md](docs/stage1_decision_record.md) | The next direction (learned Physical AI stack) and the Stage 1 decisions |

## Limits and next steps

- **Simulation only:** PyBullet, one red block, four fixed stations; not yet run on a physical robot.
- **The planner reads with a rule grammar,** agreed in Plan Spec v2.1, not a trained language model; sentences outside it are refused rather than guessed.
- **Next ([roadmap](ROADMAP.md)):** a staged move to a learned (VLA) Physical AI stack and a mobile-manipulation use case in Isaac Lab. Stage 1 (decision record) is waiting for the lead's sign-off; Stage 2 (data foundations) is done; nothing paid starts before the sign-off.
