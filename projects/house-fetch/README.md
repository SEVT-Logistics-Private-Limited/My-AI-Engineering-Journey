<div align="center">

# House Fetch

**A wheeled robot in a two-bedroom house. Type "bring the red block from the kitchen": a model we trained ourselves reads the sentence, the robot drives there, picks the block up and puts it on the table in the hall. Or take the controls and drive it yourself. Robot: Stanford TidyBot, a wheeled base with a Kinova Gen3 arm. Simulation: MuJoCo.**

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/house-fetch.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/house-fetch.yml)
![Python](https://img.shields.io/badge/python-3.12-2563eb)
![Robot](https://img.shields.io/badge/robot-Stanford%20TidyBot-d97706)
![Sim](https://img.shields.io/badge/sim-MuJoCo-16a34a)
![Planner](https://img.shields.io/badge/planner-our%20own%20551M%20model-7c3aed)

<img src="assets/house-fetch-demo.gif" width="800" alt="The House Fetch page, playing in a loop: a white robot with one arm stands in the hall of a house, beside it the text field and the plan. Bring the blue block from the kitchen is typed; the robot drives through the door, takes the blue block from the counter, drives back and puts it on the table in the hall while six steps are ticked off. Make me a cup of tea is refused and nothing moves. Then it fetches the green block from the bed in bedroom 1. Asked for the red block from the kitchen, the page answers that the block from the kitchen was fetched already and that the red one is in bedroom 2">

*The page as a visitor sees it, the trips ten times faster: a typed sentence becomes six steps, and each is ticked off when the robot has checked it. An impossible request is refused, and asked for a room that is empty already, the page says so and where the block is.*

> **Status (31 Dec 2026):** the newest version has passed every release test, and no known problem is open. It goes online next; until then the live demo runs the version before it, which drives a little slower. Every test is under [Results](#results).

| 0 failures | 24,523 / 24,523 | 6,000 / 6,000 |
|:---:|:---:|:---:|
| in every release test of the newest version (65 problems found during development, all fixed, none open) | runs passed, 100%: typed commands, driving by hand, takeovers, a difficult visitor, ten visitors at once | new sentences read right by our own model, after five training rounds on Google Colab |

**[Try the live demo](https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/)**: no sign-in, a robot of your own. After a quiet spell the first visitor waits while the server starts.

</div>

> [!NOTE]
> **Research prototype.** Built and tested in a physics simulator (MuJoCo) on a normal computer, without a graphics card; not yet run on a physical robot.

**Live now (December 2026):** type a sentence such as *"bring the blue block from the kitchen"*. The trained planner turns it into six steps, a camera on the ceiling shows where the block is, and the robot drives straight there while each step ticks off. If it can't be done, the page says why and nothing moves. Or press **Take the controls** and drive the robot with a keyboard, a phone or a gamepad. Everyone who opens the link gets their own robot (up to 10 at once; an 11th waits in line).

**On this page:** [Problem](#problem) · [What I built](#what-i-built) · [The planner, trained on Colab](#the-planner-trained-on-colab) · [Results](#results) · [Give it a command](#give-it-a-command) · [How it works](#how-it-works) · [System architecture](#system-architecture) · [Run it](#run-it) · [Limits](#limits-and-next-steps) · [Learn more](#learn-more)

## Problem

The arms of [Vision-RL](../vision-rl-pickplace) and [ABCD](../pickplace-abcd) are fixed in one place, and what they pick is within reach. In a home, the thing is in another room. A robot has to understand how people ask for it, find its way through the doors, stop right in front of a table, a bed or a spot on the floor, and bring the block back. House Fetch does all of this in one simulated house, with **0 failures** under the repository's [quality bar](../../ROADMAP.md#quality-bar-zero-failures).

<p align="center"><img src="docs/2bhk_floor_plan_v1.png" width="460" alt="Plan of the house, 8.5 by 9.1 metres: a hall with the robot's home and the drop table, a kitchen with a low table and a counter, a passage, bedroom 1 with a bed and a bedside table, bedroom 2 with a study table and a spot on the floor. Lines show the robot's way from its home to each of the six places"></p>

The hard part was not one skill but the chain. The wheels slip, so the robot is never exactly where it thinks it is, and a few centimetres are enough to miss a block. That is why every step checks itself before the next one starts.

## What I built

- **Driving:** a planned route through the doors, the last centimetres straight and square to the furniture; up to 0.8 m/s, and 0.5 m/s with a block.
- **Knowing where it is:** the wheels are 2% off, so markers on the floor correct its position. When it is unsure it keeps more distance, and it stops before it touches anything.
- **Finding:** a camera on the ceiling of each room shows where the block is, so the robot drives straight to it. The camera on its wrist then measures the block for the grip.
- **Picking and placing** on tables, a kitchen counter, the edge of a bed and the floor. Every grip and every placed block is checked, with at most three tries.
- **Our own planner:** a model with 551 million parameters that reads the sentences, [trained in five rounds on Google Colab](#the-planner-trained-on-colab). The robot checks every plan before it moves.
- **Clear answers:** if the block is not there, the page says where it is instead. Asked again for what it has fetched already, it says so, and what is left.
- **Drive it by hand, too:** keyboard, phone or gamepad, on the same robot and within the same limits.
- **Web demo on Azure:** no sign-in, a robot for each visitor, and it costs nothing while nobody is there.
- **Data for what comes next:** recordings in the LeRobot layout that replay exactly, and a takeover, where a person finishes the job after a safe stop.

Problems found and fixed along the way:

| Problem | Fix | Effect |
|---|---|---|
| It looked at one place of a room after the other, and once came home with nothing (H57) | A camera on the ceiling of each room | It drives straight to the block: 68 s instead of 83 s per fetch |
| Driving faster, it passed a floor marker without seeing it, or gave up although it had just read one (H58, H59) | Full speed only while it faces its way; a marker read while it brakes lets it go on | 60 s instead of 68 s per fetch, with 0 failures |
| The trained model read two good sentences right, but was not sure enough to act on them (H56) | What it is less than 90% sure of, the rules read | Joint test: from 1,442 to 1,444 of 1,444 |

All 65, with root causes, fixes and tests: [Failures](docs/failures.md).

## The planner, trained on Colab

A Transformer with 551 million parameters, trained from zero for this robot on Google Colab. The bar was 100% on 6,000 new sentences that it had never seen in training. That took five rounds, and none was just a repeat: each one began with the causes of the mistakes before it.

| Round | What was new | Learned from | Read right, of 6,000 new sentences |
|---|---|---|---|
| 1, 27 Dec | The first training | 180,000 sentences | 5,680 |
| 2, 28 Dec | 332 more wordings, of the kinds it had misread | – | no result: Colab took the graphics card back |
| 3, 29 Dec | From zero again: it notices the order of the words from the start, and learns the reason for every answer | 2.8 million | 5,988 |
| 4, 29 Dec | Keeps the average of its last weights, so it swings less; more rare wordings | 0.9 million more | 5,998, but 25 of them not surely enough |
| **5, 30 Dec** | Learns more gently, for three hours instead of one, and mostly ordinary requests at the end | 3.9 million more | **6,000, all of them surely enough** |

- **Released only when every check passed:** all eight, among them the same answer 20 times in a row, and typically in under a second.
- **Then tested together with the robot:** the model reads new sentences and the robot carries them out, **1,444 of 1,444**. The first try had 2 failures ([H56](docs/failures.md#h56-read-right-but-not-sure-enough)); since their fix the test has passed three times in a row, each time with new sentences.

## Results

Every test as measured, all on one version of the robot (commit `51cbdcb`), each from 0 on new seeds. One failure stops a test until it has a root cause, a fix and a regression test; then it starts again from 0 on new seeds.

| Test | What it proves | Result |
|---|---|---|
| Stage 1 | One table in each room: every step on its own, and full commands | **PASS** 9,444/9,444 |
| Stage 2 | Also the counter, the bed and the floor | **PASS** 4,800/4,800 |
| Stage 3 | A block anywhere in the room, with wheels that slip | **PASS** 6,735/6,735 |
| By hand | Careful, wandering and abusive people at the controls, then a typed command | **PASS** 900/900 |
| Recording and takeover | Recordings replay exactly; a person finishes the job after a safe stop | **PASS** 600/600 |
| A difficult visitor | Asks again for what was fetched, clicks twice, does not wait, presses Reset on the way | **PASS** 300/300 |
| Joint test | The trained planner reads new sentences, the robot carries them out | **PASS** 1,444/1,444 |
| Many visitors | 10 at once, a robot each, in the container built for Azure | **PASS** 300/300 |
| **Together** | | **24,523/24,523 (100%), 0 failures** |
| Real browser | Driving and answers on a laptop, a phone and with a gamepad | **PASS** 270/270 and 96/96 checks |

- **What "0 in 3,000" means:** each stage ends with 3,000 mixed commands in a row. With 0 failures the failure rate is below 0.1% (95% confidence), with 0 in 300 below 1%.
- **How well:** a fetch takes about a minute, 73 s at most, and the block ends about 5 mm from the middle of its place, 18 mm at most.
- **Earlier passes:** the three stages had passed on seven versions before this one, and the joint test also with a planner that reads with rules, 2,888/2,888.
- **Tests:** 415 unit, regression and integration tests in CI, and a small run of every release test on each change. The other two robots stay untouched ([`check_live_untouched.sh`](scripts/check_live_untouched.sh)).
- **Online** since 29 Dec 2026, with the trained planner since 30 Dec ([checked there](docs/results.md#the-live-demo)).

Every number, with its command, seeds and data: [Results](docs/results.md).

## Give it a command

Type *"bring the red block from the kitchen"* (or *"get the green block in the second bedroom"*, *"fetch the blue cube from the master bedroom"*). The planner turns the sentence into six checked steps (`GO_TO → FIND → PICK → GO_TO → PLACE → END`), and the robot carries them out while each one ticks off. *"Make me a cup of tea"* is refused, and nothing moves.

| 1,200 / 1,200 | 144 / 144 | 60 s |
|:---:|:---:|:---:|
| new sentences: the right block ended on the table in the hall | requests it can't do: refused for the right reason, nothing moved | per fetch on average in the joint test |

How the planner (the "brain") and the robot (the "body") are connected:

- **One contract, no shared code.** The robot sends the sentence and the scene; the planner answers with a plan or an error code, both defined by Plan Spec v3 and 100 shared test cases that both sides run.
- **Never trusted blindly.** The robot checks every plan, and looks from above whether the block is there, before anything moves.
- **Never stuck.** If no answer comes within 5 seconds, the robot reads the sentence with its own copy of the rules, and the page says so.

```mermaid
sequenceDiagram
    participant B as Browser
    participant S as Server (FastAPI)
    participant R as Robot process<br/>MuJoCo
    participant P as Planner service<br/>our 551M model
    B->>S: "bring the red block from the kitchen"
    S->>R: command
    R->>P: POST /plan (sentence + scene)
    P-->>R: six steps (or an error code)
    Note over R: check the plan,<br/>look at the room from above
    alt refused, or the block is not there
        R-->>B: why not, and where it is instead (nothing moved)
    else the block is there
        loop GO_TO, FIND, PICK, GO_TO, PLACE
            R-->>B: step running, then done (checked)
        end
        R-->>B: done, the block is on the table in the hall
    end
```

Try it in the [live demo](https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/). The contract and how to test a planner against it: [Joining the planner](docs/joint_test.md).

**Or drive it by hand.** Press *Take the controls*: W A S D drives and J L turns. Tab unfolds the arm; then W A S D moves the hand, E Q lifts and lowers it, Z X twists it and Space grips or lets go. 1 to 3 set the speed, Esc hands back. A phone gets a touch stick and buttons, a gamepad the standard layout. The robot brakes before walls whatever you press, and when the page loses contact. Keys, settings and checks: [The page](docs/web.md).

## How it works

```mermaid
flowchart LR
    A["Typed sentence"] --> B["Planner service<br/>our 551M model"]
    B --> C["Check the plan<br/>or refuse"]
    C --> D["Look from above<br/>where is the block?"]
    D --> E["GO_TO<br/>straight there, position<br/>from floor markers"]
    E --> F["FIND<br/>wrist camera, three<br/>looks must agree"]
    F --> G["PICK<br/>grip checked by gap,<br/>touch and camera"]
    G --> H["GO_TO hall, PLACE<br/>looked at, put right<br/>if needed"]
```

- **Every step checks itself:** then tries again a limited number of times, then stops safely and says why in one word: `plan` · `navigation` · `alignment` · `perception` · `grasp` · `carry` · `place` · `limit`. A safe stop counts as a failure in every test.
- **One robot body for everything:** typed commands and people at the controls use the same skills. Speed, distance, touch and workspace limits are checked in code 50 times a second.
- **It works from what it sees and feels:** cameras, wheels and joints. Only the tests that judge it know the simulator's truth, and by hand the guards that protect the blocks.
- **The world is kept:** a fetched block stays on the table until Reset, so commands follow one another.

Which file does what, every value and every decision: [Design](docs/design.md).

## System architecture

```mermaid
flowchart LR
    subgraph USER["Your browser: laptop or phone"]
        UI["3D view of the house (three.js),<br/>text field, six steps,<br/>controls: keys, touch, gamepad"]
    end
    subgraph AZ["Azure Container Apps, both apps scale to zero"]
        subgraph APP["app house-fetch"]
            SRV["FastAPI server<br/>one WebSocket per page,<br/>limits, waiting line"]
            SIM["One robot process per page<br/>(up to 10), MuJoCo,<br/>exactly as the tests run it"]
        end
        PLN["app planner-house, internal only<br/>our trained 551M model,<br/>rules when it is not sure"]
    end
    UI <-- "WebSocket: commands and controls up,<br/>positions, steps and answers down" --> SRV
    SRV <-- "queues" --> SIM
    SIM -- "POST /plan, 5 s,<br/>then the robot's own rules" --> PLN
```

- **A robot each:** every page gets its own simulation, so 10 people on the same link each have their own robot and their own house. An 11th page waits in line and sees its place.
- **Sends positions, not pictures:** the browser draws the house, the robot and the views of its cameras.
- **Costs nothing when idle:** both apps stop when nobody is there. A page without a command for 10 minutes is closed and offers Resume, so a forgotten tab can't keep them running.
- **Safe by default:** the planner can be reached only from our own apps, the packages are pinned and hash-checked, and the deploy script refuses any other app's name.

Settings, checks and the Azure commands: [The page](docs/web.md).

## Run it

Python 3.12, no GPU.

```bash
git clone https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey.git
cd My-AI-Engineering-Journey/projects/house-fetch
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

```bash
uvicorn --factory house_fetch.web.server:serve --port 8000                   # the page: http://localhost:8000
python scripts/run_task.py --say "bring the blue block from the kitchen"     # one command, without a browser
pytest -q -n auto --dist loadfile                                            # the tests, in parallel, as CI runs them
```

In `run_task.py` the kitchen always holds the blue block; ask for the red one to see what the robot does when it is not there. On a Linux server without a screen, set `MUJOCO_GL=egl` first.

<details>
<summary>Every release test, as a small run</summary>

```bash
python scripts/verify_house.py --stage 1 --runs 2 --long 6 --first 30000 --first-mixed 31000   # Stage 1; also --stage 2 and --stage 3
python scripts/manual_gate.py --stage 3 --runs 8 --first 36000                                 # driving by hand, then a typed command
python scripts/record_gate.py --runs 5 --first 37000                                           # recordings and takeovers
python scripts/tester_gate.py --runs 4 --first 38000                                           # a difficult visitor
python scripts/planner_gate.py --rehearse --per-pair 1 --per-kind 1                            # the joint test, with the planner that reads with rules
python scripts/demo_gate.py --commands 4 --pages 2 --first 37500                               # the web demo, in real time
```

These use practice seeds. The release tests use seeds from 100000, and never the same ones twice.

</details>

## Limits and next steps

- **Simulation only:** one house, three blocks, all doors open and nobody walking around.
- **A camera on the ceiling of each room:** a real house would need them too.
- **Three colours of blocks:** other objects need a new finder and a better grip ([study](docs/results.md#other-objects-r34)).
- **Unusual sentences:** of 717 that people had typed or said to home robots, the planner handles 697 as intended. Nearly all the others it refuses, so one has to say it again.

Next ([roadmap](ROADMAP.md)): the newest version goes online. Moving obstacles, other objects, learned skills and a real robot each need their own decision.

## Learn more

| Page | What's inside |
|---|---|
| [Results](docs/results.md) | Every test as measured: numbers, commands, seeds, data, and the checks of the live demo |
| [Failures](docs/failures.md) | All 65 problems found during development: root cause, fix and regression test |
| [Design](docs/design.md) | How it works, which file does what, every value the plan left open |
| [The page](docs/web.md) | Settings, keys, checks in a real browser, the live demo on Azure |
| [Joining the planner](docs/joint_test.md) | Plan Spec v3, what a planner must offer, and the joint test |
| [Recording and takeover](docs/data.md) | Datasets in the LeRobot layout, exact replay, a person finishing the job |
| [Plan](docs/PLAN.md) and [roadmap](ROADMAP.md) | What was built in which order, and what each step had to pass |

The robot model is Stanford's TidyBot from [MuJoCo Menagerie](https://github.com/google-deepmind/mujoco_menagerie); its licences are in [`assets/stanford_tidybot`](assets/stanford_tidybot).

**Rishi Sasanala** · [Portfolio home](../../README.md)
