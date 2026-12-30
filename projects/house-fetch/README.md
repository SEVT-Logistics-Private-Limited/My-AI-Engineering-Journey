# House Fetch

**A wheeled robot in a two-bedroom house. Type "bring the red block from the kitchen" and it drives there, picks the block up and puts it on the table in the hall. Or take the controls and drive it yourself. Robot: Stanford TidyBot, a wheeled base with a Kinova Gen3 arm. Simulation: MuJoCo.**

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/house-fetch.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/house-fetch.yml)

<img src="assets/house-fetch-demo.gif" width="800" alt="The House Fetch page, playing in a loop: a white robot with one arm stands in the hall of a house. Bring the blue block from the kitchen is typed; the robot drives through the door, picks the blue block up from a table, drives back and puts it on the table in the hall while six steps are ticked off. Make me a cup of tea is refused and nothing moves. Then it fetches the green block from the bed in bedroom 1">

**[Try the live demo](https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/)**: no sign-in, a robot of your own. After a quiet spell the first visitor waits while the server starts.

It runs in a physics simulator (MuJoCo) on a normal computer, without a graphics card. It has not run on a real robot.

## What it does

- **Fetches by sentence.** Three rooms, six surfaces: tables, a kitchen counter, the edge of a bed, the floor. If the block is not there, it says so at once, and where it is instead.
- **Goes straight to the block.** A camera on the ceiling of each room shows where it lies. The camera on the wrist then measures it for the grip.
- **Finds its way.** Its wheels slip, so it corrects its position with markers on the floor.
- **Can be driven by hand** with a keyboard, a phone or a gamepad. The robot brakes before walls whatever you press.
- **Stops safely and says why.** Speed, touch and workspace limits are checked in code on every 20 ms step.
- **Works with the planner service.** The service turns sentences into plans; the robot checks every plan before it moves. If no answer comes within 5 seconds, the robot reads the sentence with its own copy of the rules.

## Results

| Test, in simulation | Result |
|---|---|
| Stage 1: one table in each room, every step on its own and full commands | **9,444/9,444** |
| Stage 2: also the counter, the bed and the floor | **4,800/4,800** |
| Stage 3: a block anywhere in the room, with wheels that slip | **6,735/6,735** |
| Driving by hand, then a typed command | **900/900** |
| Web demo, 10 visitors at once, a robot each | **300/300** |
| Joint test with the planner that reads with rules, in Stage 1 and in Stage 3 | **2,888/2,888** |
| Joint test with the trained planner, our own model with 551 million parameters, in Stage 1 and in Stage 3 | **2,888/2,888** |

Each stage ends with 3,000 mixed commands in a row. [All results](docs/results.md).

## Try it

Python 3.12, in this folder:

```bash
pip install -r requirements.txt
```

```bash
uvicorn --factory house_fetch.web.server:serve --port 8000
```

Open `http://localhost:8000` and type a command, or press **Take the controls**. Without a browser:

```bash
python scripts/run_task.py --say "bring the blue block from the kitchen"
```

There the kitchen always holds the blue block. Ask for the red one to see what the robot does when it is not there.

On a Linux server without a screen, set `MUJOCO_GL=egl` first.

## Learn more

| | |
|---|---|
| [Plan](docs/PLAN.md) and [roadmap](ROADMAP.md) | what is built, in which order, and what each step must pass |
| [Design](docs/design.md) | how it works |
| [Results](docs/results.md) and [failures](docs/failures.md) | every test as measured; every problem, its cause and its fix |
| [The page](docs/web.md) | settings, keys, the live demo on Azure |
| [Joining the planner](docs/joint_test.md) | what the planner must offer, and the joint test |
| [Recording and takeover](docs/data.md) | datasets in the LeRobot layout, exact replay |

The robot model is Stanford's TidyBot from [MuJoCo Menagerie](https://github.com/google-deepmind/mujoco_menagerie); its licences are in [`assets/stanford_tidybot`](assets/stanford_tidybot).
