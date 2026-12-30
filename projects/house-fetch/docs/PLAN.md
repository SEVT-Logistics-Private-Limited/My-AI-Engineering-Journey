# House Fetch: robot plan for Rishi

A wheeled robot that fetches blocks from the rooms of a 2BHK house · v1.2 · 22 December 2026

> **Since 26 December 2026** one team does both sides: where this plan says Rekha, that is us now, and Rishi alone approves. Plan Spec v3 is approved, with 100 shared cases instead of 63. The rest of the plan is as delivered.
>
> **Since 30 December 2026**, decided by Rishi: a camera on the ceiling of the kitchen and of each bedroom. The robot sees where the block is before it sets off,
> and drives straight there. This replaces the search from surface to surface (section 2, R30, gate S3): when the block is not in the room, the robot says so without
> driving there. Why: [H57](failures.md#h57-a-trip-for-nothing).
>
> **The same day**, decided by Rishi: the robot drives at up to 0.8 m/s, and 0.5 m/s with a block, instead of 0.5 and 0.3 (R2). Everything else stays: acceleration,
> turning, the last straight move at 0.1 m/s, and by hand at most 0.5 m/s, now with a block too. When the robot chooses where to stand, the arm may go up to 15 cm to
> the side instead of 12, for a block that seems to lie just outside its area ([H60](failures.md#h60-no-place-to-stand-at-the-corner-of-the-bedside-table)).
>
> **The same day**, decided by Rishi: clear answers when there is nothing to fetch. A room that was emptied: "You already fetched the green block from the kitchen.
> Choose bedroom 1 or bedroom 2, or press Reset for new blocks". A full table: "All 3 blocks are fetched. Press Reset for new blocks". They replace two answers in
> section 2. Why: [H62](failures.md#h62-right-but-no-help).

| Item | Summary |
|---|---|
| Goal | Type “bring the red block from the kitchen” and the robot fetches it and places it on the drop table in the hall. Or take the controls and drive the robot yourself from a laptop. |
| Your part | **The robot.** The house, driving, finding, picking, placing, manual control, the web page and the releases. |
| The other part | Rekha builds the planner service and trains the 551M model (her own plan). |
| Your tasks | R0 to R35, M1 to M6, and the joint tasks J1, J2, J3 |
| Your time | about 13 weeks (estimate) |
| Quality bar | 0 failures in every gate. A gate is a test that must pass before dependent work starts. |
| Files with this plan | `house_2bhk.yaml`, `2bhk_floor_plan_v1.png`, the `spec_v3/` folder and `for-claude/` |

> **There are two plans: one for Rekha and one for Rishi.** Together they are the single source of truth and replace plans v1.0 and v1.1. Sections 2, 3.1, 3.2, 6 and 7 say the same in both. If an older PDF, message or chat disagrees, these plans win until both people agree a new version.

## 1. How to use this plan

- Read sections 2 to 8 once.
- Do sections 7, 9 and 10 in order. Section 8 says what you exchange with Rekha.
- Every task says what to do and when it is done. Move on only when “Done when” is true.
- Values under **Proposed** are not agreed yet. They are settled in J1 and nowhere else.
- The pack has the same plan as `for-claude/PLAN.md`, with rules and prompts for Claude Code. It is made from the same source as this PDF.

### Words used in this plan

| Word | Meaning |
|---|---|
| Gate | a test that must pass with 0 failures before the next work starts |
| Condition | one kind of test case, for example “pick at the study table” |
| Run | one complete try in the simulator |
| Seed | a number that fixes all random choices, so a run can be repeated exactly |
| Label | one word that says at which step a run stopped, for example `grasp` |
| Safe stop | the robot stops, holds still and says why |
| Tag | a name fixed to one commit, so nobody uses a different version by accident |
| Spec | the written agreement between planner and robot: the `spec_v3/` folder |
| Reader | the part of the planner that understands the sentence: rules first, the 551M model later |
| Fallback | the robot uses its own copy of the rule planner because the service did not answer |
| Held-out | sentences never seen during building or training |
| Drop slot | one of three places on the drop table in the hall |

### What changed

| Version | Change |
|---|---|
| v1.1 | two separate plans; manual control from the laptop added |
| v1.2 | the robot numbers were tested again on the robot model. Fixed: Python version, tilt at the study table and the counter, grip height, marker position. Added: expected results, word list, what to do when the block is missing or has another colour, seed ranges, time limits, unclear test cases, and files for Claude Code |

## 2. Goal and expected outcome

When all three stages are finished:

- **By command:** a typed sentence naming a block and a room makes the robot fetch that block and return home.
- **By hand:** anyone can press *Take the controls* and drive the robot, move the arm and pick or place blocks from a laptop keyboard. A phone or gamepad works too.
- The two mix: drive by hand, hand back, then type the next command.
- It works from six kinds of place: low table, bedside table, study table, kitchen counter, bed edge and floor.
- The robot searches the room when it doesn't know which surface the block is on.
- Anything it can't do is refused with a clear reason, and nothing unsafe moves.
- Every run ends as success, recovered, or a safe stop with a label. Nothing fails silently.
- The live pick-and-place and ABCD apps are never changed or redeployed.

### Exactly what you should see

| You do | The robot does | The page says |
|---|---|---|
| type “bring the red block from the kitchen” | drives to the kitchen, picks the red block, drives home, places it on the next free slot | Done: red block from the kitchen, slot 1 |
| type “go to bedroom 2 and pick the block” | fetches whichever block is in bedroom 2 | Done: green block from bedroom 2, slot 2 |
| type “bring the blue block from the kitchen”, but the red one is there | drives there, looks, picks nothing, drives home | The kitchen has the red block, not the blue one |
| type “bring the block from the kitchen” when it is empty | drives there, looks, drives home | No block found in the kitchen |
| type “bring the block from the bedroom” | nothing moves | Which bedroom: 1 or 2? |
| type “make me tea” | nothing moves | Only the red, blue and green blocks can be fetched |
| type a command after all three blocks are delivered | nothing moves | The drop table is full. Press Reset |
| press Take the controls and hold W | drives forward until you let go | You are driving |
| drive by hand towards a wall | slows down and stops before it | Wall ahead |
| press Done | tucks the arm, drives home | Ready for a command |
| press Reset | new blocks in new places, robot at home | Ready for a command |

### A fetch is a success only if all of this is true

- the right block is on its drop slot: upright, at rest, within 5 cm of the slot centre
- the gripper is empty and the arm is tucked
- the robot is home, within 5 cm and 5°
- the robot touched nothing except the block and the drop surface
- it took at most 180 seconds of robot time

### What “0% failure” means

No test can prove a system never fails. These are the claims the gates support, at 95% confidence:

| Runs in a row with 0 failures | What it shows |
|---|---|
| 300 | failure rate below 1% |
| 3,000 | failure rate below 0.1% |

### Out of scope for this plan

Opening doors, drawers or cupboards; looking under the bed; several blocks in one command; a real robot; mapping an unknown house (SLAM); moving obstacles; learned (VLA) skills. Section 11 lists what comes after.

## 3. Decisions

### 3.1 Confirmed

| # | Decision | Value |
|---|---|---|
| C1 | Robot | Stanford TidyBot from MuJoCo Menagerie, with its own Kinova arm |
| C2 | Simulator and compute | MuJoCo, CPU only, no paid GPU for the robot side. **Python 3.12** |
| C3 | House | layout v1 (section 5), all robot doors open |
| C4 | Stages | three stages: easy surfaces, harder surfaces, search |
| C5 | Quality bar | zero failures, 300 in a row per condition |
| C6 | Live projects | imported or copied from, never edited or redeployed |
| C7 | Navigation | map from the config, A* route, simple follower. No Nav2, no SLAM |
| C8 | Skills | scripted first. Learned skills come later, measured against the scripted ones |
| C9 | Two ways to operate | typed commands **and** manual control from a laptop, as in pick-and-place and ABCD. Phone and gamepad too |
| C10 | Two plans | one for Rekha, one for Rishi |

### 3.2 Proposed: settle in task J1

| # | Proposal | Reason |
|---|---|---|
| D1 | Three blocks: red, blue and green, 4 cm cubes, one per room, assigned at random | a wrong pick can be detected, and three rooms can hold blocks at once |
| D2 | Plan Spec **v3** as drafted in `spec_v3/` | v2.1 has no rooms and no GO_TO step |
| D3 | The **rule reader** is the first release; the **551M model reader** follows and replaces it only after all its gates pass | see 3.3, first row |
| D4 | The base slides exactly where told in Stages 1 and 2. Position noise and floor markers are added in Stage 3 | one new source of failure at a time |
| D5 | Test seeds: tuning 10000–49999, gates 100000–189999, final mixed runs 190000 and up | gate seeds are never tuned on or reused |
| D6 | Labels: `plan · navigation · alignment · perception · grasp · carry · place · limit` | one label per stage of the task |
| D7 | Manual control needs **no change to Plan Spec v3**: driving never calls the planner, and handing back brings the robot home before the next command | the two sides stay independent |

### 3.3 Corrections to what was said earlier

Checking the repositories and the robot model changed these points. Use the right-hand column.

| Earlier | Correct |
|---|---|
| The live ABCD planner is the 551M model | It is a **rule reader** (`planner-v2.1.0`, Plan Spec v2.1). No trained model is live for ABCD. v3 therefore starts from the rule reader, and the 551M model is a second release. |
| A depth camera on the robot's head | TidyBot has **no head**. The model has a base camera and a wrist camera. Blocks are found with the **wrist** camera. |
| Plans v1.0 and v1.1: straight-down pick at the study table, 30° at the counter | Wrong. The arm can reach but not lift there. Use **30° at the study table** and **45° at the counter**. |
| Grip point 3.5 cm above the surface | The fingertips touch the table. Use **5 cm**, or 5.5 cm when tilted. |
| Floor markers right in front of each surface | The base camera cannot see the floor closer than 37 cm. See R32. |
| The existing learned pick can be reused | No. The arm, gripper and simulator are all different. The **checks and methods** are reused, not the trained weights. |
| “100 wordings × 12 pairs” meant station pairs | Here the 12 pairs are 4 object names × 3 rooms. The total is still 1,200. |

## 4. How the system works

```text
 TYPED:  "bring the red block from the kitchen"
        |   POST /plan  (Plan Spec v3)
        v
 PLANNER (Rekha)   reads the sentence, answers with 6 steps or an error code
        |   GO_TO KITCHEN > FIND RED > PICK RED > GO_TO HALL > PLACE DROP_TABLE > END
        v
 ROBOT (Rishi)     checks the plan, then runs it and checks every step
        |
        +-- GO_TO  route on the map, drive with the arm tucked, line up at the surface
        +-- FIND   look with the wrist camera, confirm colour, position and rotation
        +-- PICK   reach from above (tilted at the counter), grip, lift, confirm
        +-- GO_TO  tuck, drive back slowly, check the grip all the way
        +-- PLACE  next free slot on the drop table, release, confirm
        +-- END    arm tucked, robot at home

 BY HAND:  keys, touch or gamepad --> the same robot, the same safety limits (no planner involved)
```

- **The planner** never sees maps, surfaces, routes, cameras or grasps.
- **The robot** never trusts a plan blindly. It checks names, order and scene before moving.
- **They share only the `spec_v3/` files** and one HTTP call.

| Part | Gets | Gives |
|---|---|---|
| Planner | the sentence; whether the robot is home and empty; free slots; delivered blocks; reachable rooms | 6 steps with a confidence, or one of 4 error codes with a message |
| Robot | a checked plan, or keys from a person | the block on the drop table, or a clear message; a log of every step |

### What is reused

| From | What | How |
|---|---|---|
| ABCD | planner client, contract checks, held-out sentence generator, gate runner, failure log, PR checklist, CI pattern | copy into the new project, note the source commit `a2a03a3`, adapt to v3. Importing it would pull in PyBullet |
| ABCD Stage 2 | LeRobot recorder format, takeover rules | same format, new schema version (task R9) |
| ABCD | manual control: held keys, dead-man, limits every tick, hand-back, scripted test operators, browser check | same design, new controls for a base plus an arm (tasks M1–M4) |
| Live apps | 3D web viewer pattern, Azure deploy script pattern | new page (M2) and new app (R10) |
| Menagerie | TidyBot model, commit `c78175e` | vendored folder with its licence files |

## 5. The house and the robot

![Floor plan](2bhk_floor_plan_v1.png)

### 5.1 Surfaces

All numbers are in `house_2bhk.yaml`. The code reads that file; no number is typed twice. Reach was checked with the furniture in place.

| Stage | Surface | Room | Height | Grasp | One-way route |
|---|---|---|---|---|---|
| 1 | low table | KITCHEN | 50 cm | straight down | 4.3 m |
| 1 | bedside table | BEDROOM_1 | 50 cm | straight down | 8.1 m |
| 1 | study table | BEDROOM_2 | 75 cm | 30° tilt | 9.2 m |
| 2 | counter | KITCHEN | 85 cm | 45° tilt | 4.5 m |
| 2 | bed edge | BEDROOM_1 | 45 cm | straight down | 7.0 m |
| 2 | floor | BEDROOM_2 | 0 cm | straight down | 7.8 m |
| all | drop table, 3 slots | HALL | 60 cm | straight down | next to home |

### 5.2 Facts measured on the TidyBot model

| Fact | Value | What it means for the build |
|---|---|---|
| Base size | 48 × 48 cm | planned as a circle of radius 34 cm, plus 4 cm margin |
| Doors | 90 cm clear | 11 cm to spare each side; an 80 cm door leaves 6 cm and is tested too |
| Arm in its default pose | sticks out to 61 cm | never drive with it. A tucked pose holding a block fits in 28 cm, 1.57 m high |
| Grip point | 5 cm above the surface, 5.5 cm when tilted | lower than this and the fingertips touch the furniture |
| Stand-off | 10 cm from base to furniture | with the tilts of 5.1 the arm can lift a block at least 10 cm from every allowed spot |
| Gripping trial | 360 of 360 blocks held | 4 cm, 50 g, any rotation, four surfaces. No touching at the final heights (100 of 100) |
| Cameras | base and wrist only | FIND uses the wrist camera. Starting look poses are in the YAML; the counter and drop table need two looks |
| Live driving | 2 cm behind the command at 0.5 m/s; arm sways 0.2° | the base can be driven by streamed commands, by the route follower or by a person |
| Physics speed | about 196 × real time, no control code or cameras | enough for CPU gates |
| Camera speed | about 155 ms per 320 × 240 picture | render only when looking, never on every step |

> These were quick trials with the arm alone and known block positions. **Finding blocks by camera, carrying while driving, real routes and the full sequence have not been tested yet.** Tasks R2 to R7 do that.

## 6. Rules for both people

### 6.1 Zero-failure rules

1. Every step checks its own result before the next one starts.
2. A recovery may run a fixed number of times, is logged, and then stops safely with a label.
3. A safe stop counts as a failure in a gate, unless stopping was the right answer (an empty room, for example).
4. 300 runs in a row with 0 failures per condition, on gate seeds.
5. One failure stops the gate. Follow 6.2, then restart it from 0 on new seeds.
6. Report results as measured: command, commit, seeds, counts.

### 6.2 When something fails

1. Stop the gate. Write down the label, condition and seed.
2. Reproduce it from the seed.
3. Find the root cause and write it in `docs/failures.md`: what, why, fix.
4. Fix the cause. Do not add retries to hide it.
5. Add a regression test that fails without the fix.
6. Rerun the whole gate from 0 on fresh seeds.

### 6.3 Working rules

- One branch and one pull request per task. The description shows the test or gate results.
- The live folders `projects/vision-rl-pickplace/` and `projects/pickplace-abcd/` are never edited. A guard script checks every pull request.
- The v1 and v2.1 planners keep answering exactly as today; their tests run on every planner pull request.
- Tokens live only in Colab secrets or Azure secrets. Never in code, chat or a pull request. Nobody shares a personal token.
- Nothing that costs money starts without Rishi's explicit OK and a budget alert.
- A 10-minute check-in each working day. Contract questions become a pull request on `spec_v3/`.

### 6.4 Who does what

| Area | Rishi | Rekha |
|---|---|---|
| Spec v3 | approves; copies it unchanged into the robot project | approves; **owns the files** |
| House, robot, driving, picking, placing | **does** | — |
| Sentence reading, planner service, 551M training | — | **does** |
| Manual control and the web page | **does** | tries it once and reports anything confusing |
| Held-out sentences for the joint gate | **generates** them after the planner is frozen | never sees them before the gate |
| Joint gates | **runs** | on call; fixes planner failures |
| Azure deployment | **runs** with his own login | provides image, settings and test commands |
| Hugging Face | gives Rekha write access to the model repository | uploads with her own token |
| Lead's signature and budget | **does** | — |

## 7. Order of work

```text
 Day 1   J1 agree spec v3 and the proposed decisions (both)
           |
 Rishi     R0 > R1 > R2 drive > R3 find > R4 pick > R5 carry > R6 place > R7 executor > R8 GATE S1
                      |                                             |                     |
                      +-> M2 page: drive the base from the laptop --+> M1, M3 arm, touch --> M4 GATE M
           |
 Rekha     K0 > K2 > K3 > K4 rule release planner-v3.0.0 -------------> J2 joint gate (needs S1)
                             +> K5 > K6 > K7 train > K8 gates > K9 ---> J3 joint gate, model reader
           |
 Rishi     Stage 2 (R20-R24, M5) > GATE S2 > Stage 3 (R30-R35, M6) > GATE S3
           R9 recorder and R10 Azure demo: after GATE M
```

| Block | Needs first | Working days (estimate) |
|---|---|---|
| J1 | these plans | 1, both |
| Stage 1 robot, R0–R8 | J1 for the names; R0–R6 can start before it | 23, Rishi |
| Manual control, M1–M4 | M2 can start after R2; the arm part needs R6 | 12, Rishi |
| Rule release, K0–K4 | J1 | 4, Rekha |
| J2 | K4 and gate S1 | 1, both |
| 551M model, K5–K9 | K4 | 7, Rekha |
| J3 | K8, K9 and J2 | 1, both |
| Stage 2, with M5 | gates S1 and M | 9, Rishi |
| Stage 3, with M6 | gate S2 | 12.5, Rishi |
| R9 recorder; R10 Azure demo | gate M | 3 and 2, Rishi |

Total: about 13 weeks for Rishi and 3 for Rekha, if gates pass without long repairs. Manual control adds about 2 weeks compared with plan v1.0. **Nobody waits:** the robot uses the reference planner until K4, and Rekha tests against shared cases, never the simulator.

### Task J1: agree the contract (day 1, both, half a day to one day)

1. Unzip the pack. In `spec_v3/` run `pip install jsonschema`, then `python check_spec_v3.py`. Expected: `63 shared cases, 14 answer cases, errors: 0`.
2. Read `PLAN_SPEC_V3.md` together, section by section. Decide D1 to D7 (section 3.2).
3. If something changes: edit the spec, the schemas, the cases and `reference_planner_v3.py` together, and rerun the check.
4. Set the status line to APPROVED with the date, fill section 12, and regenerate `SHA256SUMS`.
5. Rekha commits the folder to her planner repository and tags it `spec-v3.0`. Rishi copies it unchanged.

> **Done when:** both have signed section 12, and `sha256sum -c SHA256SUMS` passes in both repositories.

## 8. What you exchange with Rekha

| You give her | When |
|---|---|
| the `spec_v3/` draft, reviewed together | J1 |
| write access to the Hugging Face model repository (never your token) | before K9 |
| 1,200 + 144 held-out sentences, only after her release is frozen | J2, J3 |
| the Azure app `planner-house`, created with your login | K9 |

| She gives you | When |
|---|---|
| the approved spec, tag `spec-v3.0`. Copy it unchanged and run `sha256sum -c SHA256SUMS` | J1 |
| the rule release `planner-v3.0.0`: tag, commit, start command, dev sentences | K4 |
| `results_v3.txt` after every training run, pass or fail | K8 |
| the model image tag, settings and test commands | K9 |

Until K4 arrives, use `reference_planner_v3.py` from the spec folder. You are never blocked.

## 9. Stage 1

**Goal:** fetch any block from the kitchen low table, the bedside table or the study table, and place it on the drop table.

```text
projects/house-fetch/
  CLAUDE.md  ROADMAP.md  README.md  requirements.txt
  config/house_2bhk.yaml          the only place for house, surface and grasp numbers
  assets/stanford_tidybot/        robot model with its licences
  src/house_fetch/
    house.py  world.py            load and check the layout; build the simulation     R1
    nav.py  base.py               route; follow it                                    R2
    perception.py                 find a block with the wrist camera                  R3
    arm.py  pick.py               move the arm; pick                                  R4
    carry.py  place.py            tuck and watch the grip; place                      R5, R6
    executor.py  failures.py      run the six steps; labels                           R7
    planning/                     spec_v3 (copied), client.py, checks, sentences.py   R7
    manual.py                     driving by hand                                     M1
    web/                          server, page                                        M2, M3
    data/                         recorder                                            R9
  scripts/   run_task.py  verify_house.py  manual_gate.py  planner_gate.py
  tests/     docs/PLAN.md  docs/results.md  docs/failures.md
```

### Seed ranges

| Use | Seeds |
|---|---|
| building and tuning | 10000–49999 |
| gate S1 | 100000–109999 |
| gate M | 110000–110299 |
| J2, J3 | 111000–112343, 113000–114343 |
| gate S2 | 120000–129999 |
| gate S3 | 130000–139999 |
| R9, R10 | 140000–149999 |
| reruns after a failure | the next unused block from 150000 |
| 3,000 mixed: S1, S2, S3 | 190000, 193000 and 196000 onward; reruns from 200000 |

| ID | What to do and how | Done when |
|---|---|---|
| R0 | **Project set-up** (1 day). Create `projects/house-fetch/` with package `house_fetch`, `CLAUDE.md`, `ROADMAP.md`, `docs/failures.md`, PR checklist, guard script and CI for this folder only. Put the plan in `docs/PLAN.md`.<br/>**Python 3.12 is needed.** MuJoCo 4.2.0 does not install on the Python 3.10 of Ubuntu 22.04. In WSL: `curl -LsSf https://astral.sh/uv/install.sh \| sh`, then `uv venv --python 3.12`. CI uses 3.12 too. Set `MUJOCO_GL=egl` for camera pictures without a screen; if that fails use `osmesa`. Pin `mujoco==4.2.0`, `mink==1.5.0`. Vendor TidyBot with its licences. Copy `house_2bhk.yaml` to `config/`. Get the lead's signature on `stage1_decision_record.md` with the robot, compute and budget rows changed to TidyBot, MuJoCo and no cost. | TidyBot loads and one wrist picture renders on your laptop and in CI; guard fails on a test edit to a live folder; record says ACCEPTED |
| R1 | **House and robot world** (3 days). `house.py` loads and validates the YAML; `world.py` builds walls, doors, furniture, blocks and robot with `MjSpec`. Always rebuild the model after changing a size: editing a compiled model gives wrong collisions. `validate()` refuses: overlapping furniture, a door narrower than the robot needs, a spawn area outside reach, or furniture in a block colour. Reset puts one block in each room, colour, spot and rotation from the seed. Measure seconds per run and set the number of workers. | world matches the drawing; same seed gives the same state; 5 bad layouts are refused; 1,000 resets settle with every block upright in its area |
| R2 | **Driving** (4 days). `nav.py`: 1 cm grid from the YAML, obstacles grown by 38 cm, A*, path smoothing. `base.py`: follow the path with smooth speed. Limits: 0.5 m/s empty, 0.3 m/s carrying, 0.5 m/s² acceleration, 60°/s turning (30°/s carrying). The last few centimetres to a surface are a straight move at 0.1 m/s. The arm must be tucked, checked before every drive. A whole command may take at most 180 s of robot time. Any contact stops the robot at once. No progress for 3 s: plan again once, then stop. | gate S1-A |
| R3 | **Lining up and finding** (2.5 days). Stop at the surface's `approach` point, then move the arm to a look pose above it (starting values in the YAML). Take wrist colour and depth pictures (320 × 240). Detect red, blue and green by colour range, use depth for position and the outline for rotation. The block must agree in 3 looks. Slide the base sideways to line up, within the free space. Up to 12 cm of remaining offset is taken by the arm. Report one of: found, no block, or another colour. | gate S1-B |
| R4 | **Picking** (5 days). `arm.py` uses mink for inverse kinematics with joint limits; the base holds still. Sequence: open, stand 12 cm back from the grip point along the gripper direction, turn to the block's rotation (at most 45°), move in to the grip height, close, lift 10 cm straight up. Tilt and grip height per surface come from the YAML: straight down at the two low tables, **30° at the study table**. Checks: finger gap 35–45 mm, no contact with furniture, block seen lifted. At most 3 tries, each starting with a fresh look.<br/>**Start by repeating the gripping trial** with camera positions instead of known ones: 100 grips per surface. | gate S1-C |
| R5 | **Carrying** (2 days). A tucked pose holding a block inside the 34 cm circle exists; find a safe joint path to it from every pick. Check finger gap and grip every 20 ms while driving. A dropped block stops the robot with label `carry`. | gate S1-D |
| R6 | **Placing** (2 days). Pick the first free slot, line up at the drop table, lower until the block is 5 mm above it, open, rise straight up. Check: block at rest, upright, within 5 cm of the slot centre, not touched by the gripper. At most 2 repairs. Then tuck and go home. | gate S1-E |
| R7 | **Executor and planner link** (2 days). `executor.py` runs the six steps; each reports running, done, recovered or stopped with a label. Copy `spec_v3/` unchanged. Client: 5 s limit, one retry on a dropped connection, then the reference planner, recorded as `fallback`. Check every plan by schema, rule and scene. If the block is missing or has another colour, drive home and say what was seen; this is a correct result. Blocks stay where they are between commands. Also write `planning/sentences.py`, which builds the held-out sentences for J2 from a key. Command line: `run_task.py --say "..."` and `--object --room`. Typed commands wait while a person is driving. | 14/14 answer cases judged correctly; every error code stops with nothing moved |
| R8 | **Release** (1.5 days, mostly computing). `verify_house.py --stage 1` runs gate S1 in parallel and exits non-zero on any failure. Write `docs/results.md`. | gate S1 passes |

### Gate S1: Stage 1 release

| Test | Runs | Pass |
|---|---|---|
| **S1-A** drive hall → room → hall, start moved up to 5 cm and 10° | 3 rooms × 300 | 0 contacts; stop within 1 cm and 1° |
| S1-A with all robot doors at 80 cm | 300 | same |
| **S1-B** find | 3 surfaces × 300 | right colour; position error at most 5 mm mean, 10 mm max |
| S1-B empty surface | 300 | “no block”, never a false find |
| **S1-C** pick, random spot and rotation | 3 surfaces × 300 | lifted and held |
| **S1-D** carry from room to hall | 3 rooms × 300 | 0 drops; slip at most 1 cm |
| **S1-E** place | 3 slots × 300 | upright, within 5 cm of the slot |
| Full command, camera only, reference planner | 3 rooms × 300 | block on the drop table, robot home |
| Block missing, or another colour than asked | 300 | right message, nothing picked, robot home |
| Refusals, every kind in the spec, including full table and delivered block | 144 | right code, nothing moved |
| Mixed in a row: any block, room, slot; refusals included | 3,000 | 0 failures |

### Manual control: drive the robot from your laptop

Press **Take the controls** on the page and the robot is yours until you press **Done**. It works on your own laptop at `http://localhost:8000` with no Azure and no internet. A robot with wheels and an arm has too many movements for one set of keys, so there are two modes.

| Control | Drive mode | Arm mode | Phone | Gamepad |
|---|---|---|---|---|
| W A S D, arrows | base forward, left, back, right | hand forward, left, back, right | stick | left stick |
| J / L | turn the base | — | turn buttons | LB / RB |
| E / Q | — | hand up / down | up / down buttons | RT / LT |
| Z / X | — | twist the wrist | twist buttons | right stick |
| Space | — | close or open the gripper | Grip button | A |
| Tab | go to Arm mode | go to Drive mode | mode switch | Y |
| 1 2 3 | speed 0.15, 0.3, 0.5 m/s | speed 0.06, 0.12, 0.24 m/s | speed button | X |
| Go to buttons | Kitchen, Bedroom 1, Bedroom 2, Hall | Look, Tuck | same | D-pad |
| Esc | Done: hand back | Done: hand back | Done button | Start |

- **Forward always moves into the screen**, from any camera angle. The camera follows behind the robot; drag to look around, wheel to zoom. Views: Follow, Top (the house map), each room.
- **A small wrist-camera view** helps with gripping. The browser draws it, so the server does no extra work.
- **Go to** drives to a room by itself with the R2 route follower. Any movement key cancels it.
- **The page always says why** a control is not available, for example “Stop first” or “Tuck the arm to drive”.

### Safety rules, checked in code on every 20 ms step

| Rule | Value |
|---|---|
| Dead-man | the page sends held keys every 100 ms; the robot brakes if nothing arrives for 300 ms or the page loses focus |
| Driving | only with the arm tucked. Switching to Drive mode lifts and tucks the arm first. At most 0.5 m/s, 0.3 m/s with a block, 0.5 m/s², 60°/s turning, 30°/s with a block |
| Walls and furniture | the robot must always be able to stop at least 2 cm away. Near an obstacle it slows, slides along it or stops, using the same map as R2 |
| Arm | only with the base standing still. Hand at most 0.24 m/s, joints at most 60°/s, inside a box in front of the robot. The grip point never goes below 5 cm above a surface. The gripper tilt is set automatically from the surface in front (YAML) |
| Gripper | opens only when the block is within 2 cm of a surface. Otherwise it refuses and says so |
| Contact | any contact except gripper and block holds the robot and ends manual control with a label |
| Hand-back | refused while holding a block. The arm tucks, the robot drives home by itself, then typed commands work again |
| Blocks afterwards | each must be flat, inside an allowed area of its room or in a drop slot, one per room. Otherwise the world is reset and the page says why |
| Idle | after 60 s without input, or 10 minutes in total, control is handed back. A held block is first lowered to the nearest surface; if that is impossible the world is reset |

### Tasks

| ID | What to do and how | Done when |
|---|---|---|
| M1 | **Control core** (4 days). `manual.py`: both modes, every safety rule above, `Go to`, hand-back. It has no web code and takes held keys and events, so scripted operators can test it. Reuse R2 for driving and R4 to R6 for tuck and look poses. Move a held target, not the measured hand, so errors don't add up (ABCD failure F18). | unit test for every rule; a scripted operator fetches a block from each room by hand |
| M2 | **Laptop page** (5 days). FastAPI server, one simulation process per page, robot poses about 24 times a second, 3D house and robot in the browser. Drive panel with a key guide that lights up, instruction box, step list, map, Reset.<br/>**Start after R2** with base driving only: that is your first drive through the house. Add Arm mode after R6. Start command: `uvicorn --factory house_fetch.web.server:serve --port 8000`. Offer the controls only when the picture runs smoothly (ABCD failure F25). | on your laptop: drive to all rooms, pick a block and place it on the drop table; first key moves the robot within 0.3 s |
| M3 | **Phone and gamepad** (1.5 days). Touch stick and hold buttons on touch screens; standard gamepad layout. | the same trip works on a phone and with a gamepad |
| M4 | **Manual gate** (1.5 days). `manual_gate.py` with three scripted operators: careful, wandering and abusive. Then `browser_drive_check.cjs` presses real keys and touches in a real browser. | gate M passes; tag `house-stage1` |

### Gate M: manual control

| Test | Runs | Pass |
|---|---|---|
| Safety: limits, stopping distance, no contact | 300 sessions | 0 breaches |
| No unexpected stop, no dead controls | the same 300 | every key works or the page says why, within 5 s |
| Unsafe requests by the abusive operator | 100 of the 300 | all refused, nothing unsafe moved |
| Careful operator: fetch by hand | 100 of the 300 | block on the drop table |
| Typed command right after hand-back | the same 300 | succeeds |
| Real browser, laptop and phone layout | 3 full runs | every check passes |

## Joint tests with Rekha

### J2: with the rule reader (both, 1 day, after gate S1 and K4)

1. Rekha has frozen `planner-v3.0.0`. Rishi generates sentences with the release commit as the key, so nobody could have tuned on them. Shared and dev sentences are excluded. Expected answers come from how each sentence is built, not from running the planner.
2. Run the 63 shared cases over HTTP, then **1,200 fetches** (4 object names × 3 rooms × 100 sentences) and **144 refusals**: 24 each of no room, “bedroom” without a number, two rooms or blocks, other object or colour, unknown room, wrong destination.
3. Each fetch starts in a new world where the named block really is in the named room.
4. A fetch passes only if the plan came from the planner service (0 fallbacks) and the right block is on the drop table. A refusal passes only with the right code and no motion.
5. Each mismatch is logged with the sentence, answer and expected answer. The side that caused it fixes it; the gate restarts with a new release and new sentences.

### J3: with the 551M model reader (both, 1 day, after K8, K9 and J2)

The same test with new sentences, against `planner-551m@v3`. Only after J3 passes does the model reader replace the rule reader. Until then the rule reader stays in use. After J3 Rishi points the robot at `planner-house` by changing `PLANNER_URL`; changing it back returns to the rules.

Rishi repeats this test once more at the end of Stage 3, with the planner release in use at that time. The planner itself does not change in Stages 2 and 3.

> **Stage 1 is complete when:** gates S1 and M and joint test J2 pass, results are in `docs/results.md`, every failure is closed in `docs/failures.md`, and CI is green. Stage 2 does not wait for J3.

## 10. Stages 2 and 3

Rekha's planner does not change in Stages 2 and 3. The planner names rooms, never surfaces.

### Stage 2: harder surfaces

**Goal:** the same commands work with blocks on the kitchen counter, the bed edge and the floor. In this stage the test tells the robot which surface is in use.

| ID | What to do and how | Done when |
|---|---|---|
| R20 | **Counter** (3 days). 45° tilt from the YAML; the tilted approach already exists from the study table. Two looks are needed to see the whole counter area. Check that the wrist and forearm clear the counter edge. | 300/300 picks at the counter |
| R21 | **Bed edge** (1 day). Straight-down pick at 45 cm. Model the mattress as a firm surface first; add a soft one as an extra test, not a gate. | 300/300 picks at the bed |
| R22 | **Floor** (2 days). Look and pick at 0 cm. The path planner treats the block as an obstacle until it is picked, so the robot never drives over it. | 300/300 picks; 0 contacts between base and block |
| R23 | **Carry and place** (0.5 day). Tilted holds are straightened after lifting, before tucking. | 300/300 from each new surface |
| M5 | **Manual control for the new surfaces** (1 day). The automatic tilt now covers the counter (45°). Allowed areas now include counter, bed and floor. | 300 manual sessions over all six surfaces, 0 failures |
| R24 | **Release** (1.5 days). `verify_house.py --stage 2` | gate S2; tag `house-stage2` |

### Gate S2: Stage 2 release

| Test | Runs | Pass |
|---|---|---|
| Full command, camera only | 3 new surfaces × 300 | block on the drop table, robot home |
| Stage 1 surfaces again | 3 × 300 | still 0 failures |
| Mixed over all six surfaces | 3,000 in a row | 0 failures |
| Gate M again, all six surfaces | 300 sessions | 0 failures |

### Stage 3: search and realism

**Goal:** the block can be on any allowed surface of the room, and the robot no longer knows its own position perfectly.

| ID | What to do and how | Done when |
|---|---|---|
| R30 | **Room search** (3 days). Visit the room's surfaces in the order of the shortest route. Look, move on if empty. If the block has another colour than asked, keep looking, then stop and report what was seen. After the last surface: “no block in this room”, and drive home. | every surface found; empty and wrong-colour rooms reported correctly |
| R31 | **Position noise** (2 days). Add wheel slip and odometry error: 2% of distance, 2% of turning, plus random jitter. The robot plans only with its own estimate. | estimate and truth logged for every run |
| R32 | **Floor markers** (3 days). 15 cm ArUco markers on the floor, read by the base camera with OpenCV, correct the estimate. The camera sees the floor only from 37 cm to 1.2 m ahead of the robot's centre, and at the stop point that is under the furniture. So put each marker 45 cm before a surface or door, read it on the way in, and drive the last part from that reading. | position error at the surface at most 1 cm and 2° in 300/300 arrivals |
| R33 | **Everything together** (1.5 days). Search with noise and markers on. Slow down when no marker was seen for 3 m; stop if none for 6 m. | 300/300 on each surface |
| R34 | **Other objects** (1 day trial). Try three everyday objects from the YCB set. Report what works; this is a study, not a gate. Any release needs a new spec revision. | short report |
| M6 | **Manual control with position noise** (0.5 day). The wall guard uses the robot's own estimate plus its uncertainty, so it keeps more distance when unsure. | 300 manual sessions with noise on, 0 contacts |
| R35 | **Release** (1.5 days). `verify_house.py --stage 3` | gate S3; tag `house-stage3` |

### Gate S3: Stage 3 release

| Test | Runs | Pass |
|---|---|---|
| Search, block on any surface, noise on | 6 surfaces × 300 | block on the drop table, robot home |
| Room with no block | 300 | right message, robot home, nothing picked |
| Room with another colour than asked | 300 | right message, nothing picked |
| Mixed: everything, noise on | 3,000 in a row | 0 failures |
| Gate M again, noise on | 300 sessions | 0 failures |
| J2 repeated on the final robot | 1,200 + 144 | 0 failures |

> **Stage 2 or 3 is complete when** its gate passes, the previous stage's surfaces still pass, results and failures are written up, and the tag exists.

### Supporting work, after gate M

| ID | What to do and how | Done when |
|---|---|---|
| R9 | **Recorder and takeover** (3 days). Record in the LeRobot format used in ABCD Stage 2, at 24 frames per second. New schema version: 7 arm joints, gripper, base position; base speed in the action; the labels of D6. Save the start state and every command so a run replays exactly. Cameras are slow on CPU, so pictures are rendered afterwards from the replay. Takeover: after a safe stop a person drives with the manual controls (M1), then hands back. Mark these frames and the 2 seconds before them. | 300/300 recorded runs equal unrecorded ones and replay exactly; 300/300 takeovers stay within limits |
| R10 | **Azure demo** (2 days). Put the M2 page online as its own Azure app `house-fetch`, with the rule planner inside the same container. One robot per visitor, a waiting line when full, scale to zero, budget alert, no change to the live apps. Reset draws new blocks; between commands blocks stay. | 300/300 typed commands through the demo's own path; browser drive check passes on the live link; live apps answer as before |

## 11. After Stage 3

Not part of this plan. Each item needs its own decision, and anything paid needs the lead's OK first.

- “Bring the red block” with no room named: spec v3.1 with a SEARCH step across rooms.
- Random obstacles, then moving ones.
- Learned skills trained on recorded data, measured against the scripted robot.
- Isaac Lab with an RTX GPU; Nav2.
- A real TidyBot-type robot, and the vineyard and plant-inspection projects.

## 12. Risks

| Risk | How it is handled | Owner |
|---|---|---|
| Driving by hand hits a wall or furniture | stopping-distance guard on every step; abusive operator in gate M | Rishi |
| The controls feel dead or slow | page says why; keys answered within 5 s; browser check; smooth picture first | Rishi |
| Grips fail with camera positions (they held 360 of 360 with known ones) | trial at the start of R4, 100 per surface | Rishi |
| The arm hits furniture on its way to a pose | fixed look poses and joint paths, contact check on every step | Rishi |
| Python 3.10 on the laptop | R0 installs Python 3.12 with uv | Rishi |
| Real doors are narrower than 90 cm | 80 cm doors are part of gate S1-A | Rishi |
| Gates take too long | measured in R1; run overnight; a cloud machine only with approval | Rishi |
| Rules miss everyday wording | 63 shared cases, 60 or more dev sentences from other people, 1,200 held-out sentences | Rekha |
| The model memorises sentences | held-out templates and robustness set must be 100% | Rekha |
| The model's encoder collapses, as in v1 | check on every epoch | Rekha |
| No GPU, or Colab disconnects | epochs saved to Drive; Release 1 already works, so nothing is blocked | Rekha |
| The two sides drift apart | one owner, checksums, both approve | both |
| A live app breaks | guard script, separate apps, old tests in CI | both |

## 13. Final checklist

| Milestone | Deliverables | Owner |
|---|---|---|
| J1 | signed spec v3, tag `spec-v3.0`, same checksums in both repositories | both |
| K4 | tag `planner-v3.0.0` | Rekha |
| S1 | typed commands: gate S1, results, failure log | Rishi |
| M | manual control on laptop, phone and gamepad: gate M, tag `house-stage1` | Rishi |
| J2 | 1,200/1,200 and 144/144 with the rule reader | both |
| K8, K9 | G1–G8 all PASS, model tag `v3`, app `planner-house` | Rekha, Rishi deploys |
| J3 | 1,200/1,200 and 144/144 with the model reader | both |
| S2 | tag `house-stage2` | Rishi |
| S3 | tag `house-stage3`, J2 repeated | Rishi |
| R9, R10 | recorder gates; public demo link with typing and driving | Rishi |

## 14. Where the earlier requirements went

Every item from the two ABCD plans and the house discussion, and its place here.

| Earlier requirement | Now in |
|---|---|
| Drive the robot from the laptop, as in pick-and-place and ABCD | section 9: M1–M4, gate M; M5, M6 |
| Zero-failure rules, 300 in a row, failure procedure, fresh seeds | 6.1, 6.2, D5 |
| Live projects never touched; guard script; CI for one folder; PR checklist | 6.3, R0 |
| Tag, pin and import the live version | 4: copied with source commit, because importing brings PyBullet |
| Station frame, adapters, equivalence proof, joint-1 swing | not needed: a new robot that drives. The idea of fixed surfaces stays in 5.1 |
| Shared spec, both approve, checksums, one owner | J1, `spec_v3/` |
| Confidence 0.90; refuse, never guess | R7 checks, spec sections 4 and 8 |
| Runtime facts belong to the robot | spec section 9, R30 |
| Random start, block stays, Reset | R1, R7, R10 |
| Training data, notebook, model gates G1–G8 | Rekha's plan, K5–K9 |
| Own Azure app, budget alert, scale to zero, own tokens | 6.3, 6.4, K9, R10 |
| 1,200 end-to-end runs and refusals through the real planner | J2, J3 |
| Rule planner as fallback after 5 seconds | R7 |
| Recorder, takeover, intervention labels | R9 |
| A 2BHK with a hall and three rooms; return home and place | 5, Stage 1 |
| Different places in each room | Stages 1 to 3 |
| Markers, position noise, narrow doors | R31, R32, S1-A |
| Balls and everyday objects later | R34, section 11 |
| Lead's sign-off | R0 |

## 15. Messages for Claude Code

Copy `for-claude/CLAUDE.md` and `for-claude/PLAN.md` into the repository first. Then use one message per task:

```text
Read CLAUDE.md and PLAN.md. Do task <ID> only.
Before you write code, list the files you will add or change and anything in the plan that is unclear.
Do not start the next task. Finish with the "Done when" results: command, commit, seeds, counts.
If a number in the plan turns out to be wrong, stop and tell me. Do not change it silently.
```

### Rishi, first message to Claude Code in `My-AI-Engineering-Journey`

```text
Create a NEW project projects/house-fetch/ (package house_fetch). Never edit projects/vision-rl-pickplace/
or projects/pickplace-abcd/. Follow the House Fetch robot plan v1.2, tasks R0 and R1 only.
- R0: Python 3.12 (uv), layout, CLAUDE.md and docs/PLAN.md as given, ROADMAP.md, docs/failures.md,
  PR checklist, guard script, CI for this folder only.
  Pin mujoco==4.2.0 and mink==1.5.0. Vendor stanford_tidybot from mujoco_menagerie c78175e with licences.
- R1: config/house_2bhk.yaml as given; house.py (load + validate), world.py (build with MjSpec, rebuild
  after any size change), seeded reset with one block per room. Measure seconds per run.
Stop after R1 and paste the "Done when" results in the PR.
```
