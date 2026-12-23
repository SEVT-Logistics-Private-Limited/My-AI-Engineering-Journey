# House Fetch

**A wheeled robot in a two-bedroom house. Type "bring the red block from the kitchen" and it drives there, finds the block with its camera, picks it up and puts it on the table in the hall. Or take the controls and drive it yourself.**

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/house-fetch.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/house-fetch.yml)

<img src="assets/house-fetch-demo.gif" width="800" alt="The House Fetch page, playing in a loop: a white robot with one arm stands in the hall of a house. Bring the blue block from the kitchen is typed; the robot drives through the door, picks the blue block up from a table, drives back and puts it on the table in the hall while six steps are ticked off. Make me a cup of tea is refused and nothing moves. Then it fetches the green block from the bed in bedroom 1">

## Robot and simulation

| | |
|---|---|
| **Robot** | Stanford TidyBot: a 48 × 48 cm base on wheels that moves in any direction, a 7-joint Kinova Gen3 arm and a Robotiq 2F-85 two-finger gripper |
| **Simulator** | [MuJoCo](https://mujoco.org) 4.2, a 3D physics simulator (gravity, contact, friction): 500 physics steps and 50 control steps a second. The base slides as one piece; single wheels are not simulated, but Stage 3 adds their slip |
| **Cameras** | A colour-and-depth camera on the wrist finds the blocks; one on the base reads the floor markers. Both 320 × 240 |
| **World** | A two-bedroom house, 8.5 × 9.1 m, with red, blue and green blocks (4 cm, 50 g) |
| **How it moves** | Programmed skills, no training: a planned route (A*) for the base, inverse kinematics (mink) for the arm |
| **Computer** | An ordinary CPU, no graphics card. Not yet run on a real robot |

## What it does

- **Fetches by sentence.** Three rooms, six surfaces: tables, a kitchen counter, the edge of a bed, the floor. If the block is not there, or another colour is, it says so and comes home.
- **Searches.** In Stage 3 it looks at every surface of the room, and it no longer knows exactly where it is: its wheels slip, and it corrects itself with markers on the floor.
- **Can be driven by hand** with a keyboard, a phone or a gamepad. The robot brakes before walls whatever you press.
- **Stops safely and says why.** Speed, touch and workspace limits are checked in code on every 20 ms step.
- **Is ready for the planner.** Rekha's planner turns sentences into plans; the robot checks every plan before it moves. Until her release arrives, the reference planner of the shared spec stands in.

## Results

| Test, in simulation | Result |
|---|---|
| Stage 1: one table in each room, every step on its own and full commands | **9,444/9,444** |
| Stage 2: also the counter, the bed and the floor | **4,800/4,800** |
| Stage 3: search the room, with wheels that slip | **5,700/5,700** |
| Driving by hand, then a typed command | **900/900** |
| Web demo, 10 visitors at once, a robot each | **300/300** |

Each stage ends with 3,000 mixed commands in a row. The sentences were read by the reference planner; the joint test with Rekha's planner comes next. [All results](docs/results.md).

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
| [The page](docs/web.md) | settings, keys, Azure (prepared, not deployed) |
| [Joining the planner](docs/joint_test.md) | what Rekha's planner must offer, and the joint test |
| [Recording and takeover](docs/data.md) | datasets in the LeRobot layout, exact replay |

The robot model is Stanford's TidyBot from [MuJoCo Menagerie](https://github.com/google-deepmind/mujoco_menagerie); its licences are in [`assets/stanford_tidybot`](assets/stanford_tidybot).
