# Design

How the robot side works and why. The task list is in [PLAN.md](PLAN.md), measured results in [results.md](results.md), and every problem found on the way in [failures.md](failures.md).

## In one picture

```mermaid
flowchart LR
  T["typed sentence"] --> C["planner client<br/>5 s, then own rules"]
  C <-->|"POST /plan"| P["planner service"]
  C -->|"checked Plan Spec v3"| E["executor<br/>six steps"]
  H["keys, touch, gamepad"] --> M["manual control"]
  E --> S["skills: drive, find, pick, place"]
  M --> S
  S --> R["robot.tick<br/>limits on every 20 ms step"]
  M --> R
  R --> W["MuJoCo world"]
  W -->|"ceiling, wrist and floor camera,<br/>wheels, joints"| S
```

- **One place moves the robot.** Skills and people only say what they want. `Robot.tick` clips every wish to the limits, steps the physics, and stops safely on a forbidden touch, a lost block, or an arm that is not where it should be.
- **Skills are generators.** Each yields once per 20 ms step. The same code runs in tests at full speed, on the page in real time, and inside a recording.
- **One word for every stop:** `plan · navigation · alignment · perception · grasp · carry · place · limit`.
- **The robot never reads the simulator's truth.** Tests do, to judge it. The one exception is manual mode: its guards against rolling over, pushing, squeezing, leaning on or badly gripping a block use where the blocks really are.

## Where things are

| Part | File | What it does |
|---|---|---|
| House | `config/house_2bhk.yaml`, `house.py` | all house, surface and grasp numbers; checks the layout before anything starts |
| World | `world.py` | builds the simulation from the house; one block per room, from a seed |
| Limits | `limits.py`, `robot.py` | speeds, times, sizes; applied on every step |
| Driving | `nav.py`, `base.py` | 1 cm map, A* route, smooth path, in Stage 3 in the middle of passages; the last centimetres straight and square to the surface |
| Position | `where.py` | Stage 3: wheels that are 2% off, corrected by floor markers (extended Kalman filter) |
| Finding | `perception.py`, `find.py` | the camera on the ceiling says on which surface the block lies; there, three looks with the wrist camera must agree |
| Arm | `arm.py`, `motion.py`, `kit.py` | joints for a hand pose (mink); every movement is checked against the house before it starts |
| Pick, place | `pick.py`, `place.py` | at most three tries, each with a new look; the result is looked at |
| Commands | `planning/`, `executor.py`, `command.py` | ask the planner, check the plan, run the six steps |
| By hand | `manual.py` | Drive mode and Arm mode with every safety rule |
| Page | `web/`, `src/house_fetch/web/` | one robot process per page; the browser draws the house ([web.md](web.md)) |
| Data | `data/` | recorder, exact replay, LeRobot datasets ([data.md](data.md)) |
| Tests | `gates.py`, `operators.py`, `tester.py`, `joint.py` | the release tests; a referee checks limits and touches on every step |

## A command, step by step

1. **Plan.** The sentence goes to the planner (`PLANNER_URL`). No answer in 5 s, or an answer outside the contract: the robot's own rule planner reads it, and the page says so. A refusal moves nothing.
2. **GO_TO room.** Look at the picture of the camera on that room's ceiling. It shows on which surface the block lies, and where: drive there, the shortest way, and stop right in front of it.
3. **FIND.** Look with the wrist camera, first where the camera above saw the block. Then line up with it and look three times. The looks must agree within a few millimetres. If someone took it away meanwhile, look from above again, at most three times. The robot stands where the whole pick works with 1 cm more room than needed (H27).
4. **PICK.** Fingers 12 cm back, in, close, lift. A cube can be held four ways; the least turned one that has room is used. The grip is checked by finger gap, touch and camera.
5. **GO_TO hall, PLACE.** Fold the arm, drive at up to 0.5 m/s, line up with the next free slot, lower to 2 cm, open, look at the result. At most two repairs.
6. **END.** Drive home.

Nothing to fetch: say so at once, without moving. In another room: where the block is. A room that was emptied, or a colour that is on the drop table: what was fetched, and what is left. The robot remembers from which room each block on the table came; after a turn by hand it looks where they are.

## Things worth knowing

- **The arm sags and lags in the vendored model.** Gravity is compensated, the known delay of the motors is fed forward, and the motors have the inertia of their gears (H4, H6, H15 in [failures.md](failures.md)).
- **Two cameras for one block.** From the ceiling a block on the floor is about 50 pixels large. That gives its colour and its place to 3 mm, but its rotation only to 10°. The wrist camera measures it for the grip. The three pictures together take about 0.1 s, once per command.
- **The price of the cameras above.** A real house would need one in each room, and what they do not see does not exist for the robot. In the simulation nothing can cover them. A real robot must first check that the picture shows the room.
- **Spare motion.** Seven joints for six directions leave one motion free. By hand it is limited to 10°/s, and the elbow always stays bent 8° (H15, H19).
- **Unsure of its place.** In Stage 3 the robot carries a number for how far off it may be, at three standard deviations. It keeps that much more distance, slows after 3 m without a marker, and stops after 6 m or before something comes nearer than two thirds of that number and 1 cm (H14). Looking ahead, it also works out what the number will be there: a heading it hardly knows costs centimetres within a second (H41). More than 15 cm unsure, it goes only where there is room to turn round (H44). After a person has driven, it first goes and reads a marker if it is more than 6 cm unsure, or would be more than 10 cm one metre further on (H24, H41).
- **Where a marker is.** One 45 cm before every surface and on both sides of every robot door. The camera sees the floor from 0.37 to 1.2 m ahead, so each is read on the way in. The whole pattern is laid over the picture, not just its corners: a corner is easily a pixel off, and far away that turns the marker by degrees (H40).
- **Speed.** One fetch is 45 to 75 s of robot time and takes 5 to 15 s to simulate on one core. Most of that is drawing camera pictures.

## Values the plan leaves open

These are ours, marked `ours` in the code. Changing one means running the gates again.

| Value | Where | Why |
|---|---|---|
| turning 120°/s², joints 200°/s² | `limits.py` | faster and the real joints leave the planned path (H6) |
| hand 1.2 m/s² by hand | `limits.py` | full speed after 0.2 s |
| arm more than 3° off: safe stop | `limits.py` | never happens in normal use (at most 0.5°) |
| motor inertia 0.1 kg m² | `world.py` | the vendored model has none (H15) |
| wrist turning 15, 30, 45°/s | `manual.py` | follows the chosen speed (H18) |
| wrist at most 140° each way by hand | `manual.py` | a cube can be held all four ways, so also right beside a bed (H35) |
| arm, hand and held block: 6 mm from everything; in Stage 3, on the robot's own moves, 15 mm sideways | `kit.py` | twice the worst tracking error (H39); in Stage 3 its own position is a little off |
| by hand: along something that near, at most 2% nearer | `manual.py` | never stuck there (H36) |
| by hand: a block less than 5 cm from the near edge can be gripped but not pushed | `manual.py` | tipped over, it lies 4 cm further on (H47) |
| by hand: from 2.5 cm unsure, "Wall near" says where a floor marker is | `manual.py` | from there on doubt costs more room than the usual distance (H48) |
| fingers at rest: less than 0.2 mm in 0.2 s, within 5 s | `motion.py` | on a block they tremble by 0.1 mm (H22); they turn one that stands askew into line in up to 4 s (H49) |
| by hand: 15% of the finger pads must lie on the block | `manual.py` | with less it creeps out of the hand (H50) |
| 0.2 m/s after 3 m without a marker | `limits.py` | the plan says "slow down" |
| faster than 0.5 m/s (0.3 with a block) only while it faces its way to within 30° | `base.py` | half turned, its camera passes the floor markers without seeing them (H59) |
| ceiling cameras: 2.4 m high, 100°, 1280 × 960 | `house_2bhk.yaml` | every place of a room in one picture; with a quarter of the pixels a block on the floor is only 8 to 12 pixels large (H57) |
| in Stage 3, drive at most 25 cm beside the middle of a surface, the rest on the last straight move | `base.py` | further aside, the floor marker before it is read too early (H57) |
| 1 cm extra room when choosing where to stand, start 8 cm above the block where 12 is out of reach | `find.py` | the robot stands a few millimetres off (H27) |
| the arm may go 3 cm further to the side than the plan's 12 cm | `find.py` | the robot is a little wrong about its own place, so a block can seem to lie outside its area (H60) |
| at most 6 cm unsure before driving off alone, 10 cm after one more metre | `base.py` | further off it can't pass a door (H24, H41) |
| near something, along it only while three quarters of its claim and 2 cm still fit | `where.py` | wheels that are 2% off in both ways are hardly ever further off than that (H41) |
| Stage 3 routes: 48 cm from things where there is room | `nav.py` | the shortest way runs along the edge of the furniture (H43) |
| Stage 3: 2 cm and its whole claim left when it turns beside something, otherwise it turns before | `base.py` | across its corners the robot is 20 cm wider (H43) |
| wheel jitter 2 mm and 0.2° per metre | `where.py` | the plan says "plus random jitter" |
