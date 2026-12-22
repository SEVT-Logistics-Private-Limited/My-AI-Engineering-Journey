# Design

How the robot side works and why. The task list is in [PLAN.md](PLAN.md), measured results in [results.md](results.md), and every problem found on the way in [failures.md](failures.md).

## In one picture

```mermaid
flowchart LR
  T["typed sentence"] --> C["planner client<br/>5 s, then own rules"]
  C <-->|"POST /plan"| P["planner service<br/>(Rekha)"]
  C -->|"checked Plan Spec v3"| E["executor<br/>six steps"]
  H["keys, touch, gamepad"] --> M["manual control"]
  E --> S["skills: drive, find, pick, place"]
  M --> S
  S --> R["robot.tick<br/>limits on every 20 ms step"]
  M --> R
  R --> W["MuJoCo world"]
  W -->|"wrist and floor camera,<br/>wheels, joints"| S
```

- **One place moves the robot.** Skills and people only say what they want. `Robot.tick` clips every wish to the limits, steps the physics, and stops safely on a forbidden touch, a lost block, or an arm that is not where it should be.
- **Skills are generators.** Each yields once per 20 ms step. The same code runs in tests at full speed, on the page in real time, and inside a recording.
- **One word for every stop:** `plan · navigation · alignment · perception · grasp · carry · place · limit`.
- **The robot never reads the simulator's truth.** Tests do, to judge it. The one exception is manual mode: its guards against rolling over, pushing or squeezing a block use where the blocks really are.

## Where things are

| Part | File | What it does |
|---|---|---|
| House | `config/house_2bhk.yaml`, `house.py` | all house, surface and grasp numbers; checks the layout before anything starts |
| World | `world.py` | builds the simulation from the house; one block per room, from a seed |
| Limits | `limits.py`, `robot.py` | speeds, times, sizes; applied on every step |
| Driving | `nav.py`, `base.py` | 1 cm map, A* route, smooth path; the last centimetres straight and square to the surface |
| Position | `where.py` | Stage 3: wheels that are 2% off, corrected by floor markers (extended Kalman filter) |
| Finding | `perception.py`, `find.py` | colour, position from depth, rotation from the top face; three looks that must agree |
| Arm | `arm.py`, `motion.py`, `kit.py` | joints for a hand pose (mink); every movement is checked against the house before it starts |
| Pick, place | `pick.py`, `place.py` | at most three tries, each with a new look; the result is looked at |
| Commands | `planning/`, `executor.py`, `command.py` | ask the planner, check the plan, run the six steps |
| By hand | `manual.py` | Drive mode and Arm mode with every safety rule |
| Page | `web/`, `src/house_fetch/web/` | one robot process per page; the browser draws the house ([web.md](web.md)) |
| Data | `data/` | recorder, exact replay, LeRobot datasets ([data.md](data.md)) |
| Tests | `gates.py`, `operators.py`, `joint.py` | the release tests; a referee checks limits and touches on every step |

## A command, step by step

1. **Plan.** The sentence goes to the planner (`PLANNER_URL`). No answer in 5 s, or an answer outside the contract: the robot's own rule planner reads it, and the page says so. A refusal moves nothing.
2. **GO_TO room.** Drive to the first surface to look at. In Stage 3 the order of surfaces is the shortest way round.
3. **FIND.** Look along the surface: 1 to 4 looks, depending on its width. Then line up with the block and look three times. The looks must agree within a few millimetres.
4. **PICK.** Fingers 12 cm back, in, close, lift. The grip is checked by finger gap, touch and camera.
5. **GO_TO hall, PLACE.** Fold the arm, drive at 0.3 m/s, line up with the next free slot, lower to 2 cm, open, look at the result. At most two repairs.
6. **END.** Drive home. Empty room or another colour: say so, pick nothing, drive home.

## Things worth knowing

- **The arm sags and lags in the vendored model.** Gravity is compensated, the known delay of the motors is fed forward, and the motors have the inertia of their gears (H4, H6, H15 in [failures.md](failures.md)).
- **Spare motion.** Seven joints for six directions leave one motion free. By hand it is limited to 10°/s, and the elbow always stays bent 8° (H15, H19).
- **Unsure of its place.** In Stage 3 the robot carries a number for how far off it may be, at three standard deviations. It keeps that much more distance, slows after 3 m without a marker, and stops after 6 m or as soon as something is nearer than that number (H14).
- **Where a marker is.** One 45 cm before every surface and on both sides of every robot door. The camera sees the floor from 0.37 to 1.2 m ahead, so each is read on the way in.
- **Speed.** One fetch is 45 to 110 s of robot time and takes 5 to 20 s to simulate on one core. Most of that is drawing camera pictures.

## Values the plan leaves open

These are ours, marked `ours` in the code. Changing one means running the gates again.

| Value | Where | Why |
|---|---|---|
| turning 120°/s², joints 200°/s² | `limits.py` | faster and the real joints leave the planned path (H6) |
| hand 1.2 m/s² by hand | `limits.py` | full speed after 0.2 s |
| arm more than 3° off: safe stop | `limits.py` | never happens in normal use (at most 0.5°) |
| motor inertia 0.1 kg m² | `world.py` | the vendored model has none (H15) |
| wrist turning 15, 30, 45°/s | `manual.py` | follows the chosen speed (H18) |
| 0.2 m/s after 3 m without a marker | `limits.py` | the plan says "slow down" |
| wheel jitter 2 mm and 0.2° per metre | `where.py` | the plan says "plus random jitter" |
