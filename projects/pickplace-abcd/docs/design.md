# Design notes

Decisions and measurements that set the configuration. The plan is *Plan 1: Pick & Place ABCD (robot side) v1.2*.

## Joint-limit audit (Phase 1b)

`python scripts/limit_audit.py --json docs/data/limit_audit.json`. It runs the live release controllers unchanged (live `config/default.yaml`, release switches on, camera mode) at today's front box. Joints 1 and 7 are recorded after every physics step, on tuning seeds 10000–10299. Raw numbers: [data/limit_audit.json](data/limit_audit.json).

| Condition (camera) | Episodes | Outcomes | Joint 1 (deg) | Joint 7 (deg) |
|---|---|---|---|---|
| Learned pick + scripted place (release) | 300 | 300 success | −23.32 … 21.93 | 11.24 … 93.78 |
| Same, cube rotated up to ±45° | 300 | 300 success | −26.31 … **27.85** | −26.85 … 120.17 |
| Fully learned (extra condition) | 300 | 300 success | −25.14 … 22.48 | 11.24 … 93.78 |
| Fully learned, cube rotated up to ±45° | 300 | 300 success | −37.41 … **38.88** | −26.85 … 120.17 |

- **Limit used: ±166°,** the real Franka Panda's joint 1 and joint 7. PyBullet's URDF allows ±170°. The stricter value is used, so nothing here relies on the simulator's looser model.
- **Back-station angle:** 166 − 8 (margin) − 27.85 (release excursion, rotated cubes included because the start rule turns the cube at random) = 130.15°, rounded down to 5° → **±130°**.
- **Joint 7:** at most 120.17°, a margin of 45.8° to its limit. A station does not change joint 7: in the station frame the wrist sees the same cube yaws, and the IK solution at a station is the front solution with joint 1 turned (E-IK, Phase 2).

## Decision D5a: neighbour masks (camera overlap)

**The problem:** the live camera looks straight down from 0.75 m with a 40° vertical view. Its floor footprint, in each station's frame, is x 0.252 … 0.798 m, y ±0.364 m. Two stations closer than about 86.5° apart see the edge of each other's box, counting a cube there reaching half its diagonal (3.5 cm) out of the box. A at 45° and B at 130° are 85° apart. Without a fix, a four-camera search FIND could see the block twice.

**Options weighed:**

1. Front stations at ±43.5°: every pair at least 86.5° apart, but the camera clears the neighbour by 0.5 mm. Too fragile.
2. Three stations instead of four: changes spec v2.
3. **Masks (chosen with the user, 11 December 2026):** each camera blanks the floor area of every other station's box, grown by the cube's reach, before the unchanged live detector runs.

Each mask is a sliver at one image corner (the neighbour's far edge, at |y| ≥ 0.35 m). `stations.validate()` refuses a layout whose mask would touch the station's own box grown by the cube's reach. Phase 3 rasterises the masks into the image and proves them in its gates: 1,200 four-camera searches, each finding exactly one block at the right station, and empty stations with no false detection.

## Decision D5b: the fully learned controller at the front stations only

The fully learned controller reaches 38.88° (rotated cubes). At a 130° station that is 168.9°, past the 166° limit. It is an extra, non-release condition (Phase 6), so it runs only at `learned_stations: [STATION_A, STATION_D]`: 45 + 38.88 + 8 = 91.9°. `validate()` refuses a back station in that list. The release controller (learned pick + scripted place + supervisors) covers all 12 pairs.

## The layout

[`config/abcd.yaml`](../config/abcd.yaml), checked by `stations.validate()`:

| Station | Angle | Zone colour | Nearest neighbour |
|---|---|---|---|
| STATION_A (front-left) | +45° | green | D: 90° · B: 85° (masked) |
| STATION_B (back-left) | +130° | blue | A: 85° (masked) · C: 100° |
| STATION_C (back-right) | −130° | purple | D: 85° (masked) · B: 100° |
| STATION_D (front-right) | −45° | yellow | A: 90° · C: 85° (masked) |

- **Box spacing:** boxes are at least 0.245 m apart (needed: 0.15 m).
- **Drop zone:** (0.525, 0.0), 0.10 m square, in every station's frame, inside the box shrunk by the 3 cm place tolerance.
- **Zone colours:** none is red-ish, by the live zone rule and the detector's HSV ranges.

## Phase 2: the adapters

The live env, pipelines and supervisors reach the simulator through `scene` (15 members used), `controller` (6) and `camera` (3). E0 checks that no reused module calls PyBullet any other way. The adapters turn every world-frame value on that boundary, so the live code works in the station's frame, which is today's front box:

| Adapter | Built as | Converts | Passes through (frame-invariant) |
|---|---|---|---|
| `FramedScene` | wraps the live `Scene` (composition) | `object_state`, `object_velocity`, `place_object`, `randomize_object` (the live draw, same numbers, in the station frame), `add_goal_marker`, `reset`/`reset_robot` (home turned to face the station), `zones` (this station's drop zone, Phase 3) | ids, `cfg`, `step`, contacts, `is_grasped`, tilt, bottom height. **Anything else raises** |
| `StationController` | subclass of the live `PandaController` | `ee_pose`, `command_pose` (wrist yaw + θ), `solve_ik` (rest pose faces the station); `move_home` uses home with joint 1 + θ | `move_to`/`move_linear` call the converted methods; gripper; joint readings |
| `FramedCamera` | wraps a live `RGBDCamera` built at the turned pose | `T_world_cam` → R(−θ)·T_world_cam | images, intrinsics |
| `StationPickPlaceEnv` | subclass of the live `PickPlaceEnv` | swaps in the three adapters; `set_station(name)` | everything else is the live env |

- **Why composition for the scene:** the live `Scene`'s methods call each other (`randomize_object` → `place_object` → `object_state`). A subclass would feed them station-frame values.
- **The boundary is checked, not assumed:**
  - Unit tests fail if the live `Scene`, `PandaController` or `RGBDCamera` gains a member that the adapters have not classified.
  - `FramedScene` raises on any member that is neither converted nor known to be frame-invariant.

## Finding D6: the live robot model's wrist rubs on itself, so physics is not the same in every direction

**Measured:**

- `panda_link7` and `panda_hand` are in contact on **100% of physics steps** (2,255 of 2,255 in 20 episodes).
- On the real arm they are bolted together, through `panda_link8`. pybullet_data's URDF doesn't exclude the pair from self-collision, so the live sim has a permanent contact inside the wrist.

**Why it breaks rotation symmetry:**

- When a contact does not slide, Bullet resolves its friction along two tangent directions picked in world axes (the friction pyramid). `enableConeFriction` has no effect on the multibody solver.
- So the same joint motion at a turned station meets slightly different wrist friction.

**Bisected, one control tick from home with the same turned joint targets, joint 2 difference:**

| Variant | Difference |
|---|---|
| Live | 2.1e-3 rad |
| Gear constraint removed | 2.1e-3 rad |
| Cube removed | 2.1e-3 rad |
| Floor removed | 2.1e-3 rad |
| **Only the link7–hand pair filtered** | **4e-16 rad** |

The difference scales like sin 2θ: 1.9e-3 at 45°, 8.7e-5 at 90°, 2.1e-3 at 130°.

**Consequences:**

- **In episodes:** the station-frame paths at A–D drift from the front's by millimetres, and by centimetres when the drift shifts *when* a move converges, which is a discrete event.
- **The front box is not chaotic by itself:** a control run nudging the cube by 1 µm left the median path deviation at 0 mm.
- **The plan's E2 bar ("station-frame paths within 1 mm") cannot hold in the live physics.** The plan says to investigate a larger deviation: this is the physical cause.

**What the gate does instead:**

- **E2 gates on the plan's hard criterion,** the same outcome for every seed at A–D. It runs flat and rotated cubes; a missed wrist-yaw conversion would show only with rotated cubes.
- It reports the path and final-cube deviations as measured.
- **E2-free (new) proves the adapters exact once no contact is left:**
  - Scripted `move_to`/`move_linear` motions at every station. In that diagnostic world only, the wrist pair and robot–floor contact are switched off (a full-force `move_to` to a low, far target can strike the floor with a fingertip: [F3](failures.md)).
  - Counts the robot's contacts on every tick: any contact fails the gate.
  - Must stay within 1 mm. Measured: about 0.0001 mm (100 nm) at every station.

**Not changed:**

- **The live model:** never edited.
- **The station world:** filtering the pair there would change the physics that the v10 skills were measured in.
- **Phases 4–8 measure success at every station directly** (300 runs per station per gate), which is where any per-direction effect would show.

## Finding D7: the live IK ignores its rest pose and joint limits

**What happens:**

- The live `PandaController.solve_ik` passes 7-value `lowerLimits`/`upperLimits`/`jointRanges`/`restPoses`. The Panda has **9** movable joints (7 arm joints and 2 fingers).
- With mismatched lengths, PyBullet silently falls back to plain damped-least-squares IK, iterating from the current joint state.
- Measured: two very different rest poses give bit-identical solutions with 7 values, and solutions up to 0.058 rad apart with 9.

**Consequences here:**

1. **Plan risk T1 (a wrist rest pose computed from the world yaw pulls the wrist the wrong way at a turned station) cannot happen today.** The IK is rotation-equivariant by itself; E-IK passes with or without the override.
   - `StationController.solve_ik` still overrides the rest pose, as the plan says. It costs nothing, and it is required the day the live code passes 9 values.
   - A canary test (`test_live_ik_ignores_the_rest_pose_canary`) fails when that day comes.
2. **The IK does not keep joints inside their limits either.** Joint-limit safety is therefore enforced by the per-tick limit check in code (Phase 5, stage `limit`), never by the solver.

Both findings are in the live project, which this project never edits. They are reported to its owner and not fixed here.

## The ABCD release: checking the pick and the place (failures F2, F4, F5)

The gate runs found three rare misses of the live hybrid controller (learned pick, scripted place). Each happened **at the live front box too**, and none is a frame defect. All three start with a cube held imperfectly:

| # | Seed | Hold | What went wrong |
|---|---|---|---|
| F2 | 50146@B, 10097@A | Edge to edge (fingers 28–36 mm on a 40 mm cube, cube tipped 39–41°) | Set down on a corner, stayed balanced there (toppled) |
| F4 | 56169@C, @D | Wide and tilted (48.6 mm, 33.5°), under the live diagonal check (52 mm) | Its corner met the table on the way down and it slipped out (`dropped_in_transit`) |
| F5 | 56044 (front, camera, the pure live loop in E1) | Normal width, but 27 mm off-centre and 15° tilted | The place carries the hand, not the cube, to the goal: it landed 33 mm off (tolerance 30 mm) |

Width alone cannot tell a tilted hold: wide holds range from 0° to 41° at the same widths. So `release.ABCDRelease` checks twice, using only what a real arm knows:

- **Pick check (`pick.ABCDPick`):** the live `SupervisedPick` plus one rule once the cube is lifted. Fingers under `NARROW_HOLD_FRACTION` = 0.975 × the cube (39.0 mm) mean an edge hold, and the live recovery for a diagonal hold runs: put it down, let go, back off, look, pick again. Over 3,000 tuning picks, every edge hold measured 25.8–38.7 mm (tipped 36–45°), and every face-to-face hold 39.5 mm or more.
- **Place check (`release.check_place`), after the live place:**
  - the grasp was lost on the way (the live place's own `dropped_in_transit` abort);
  - or the camera, with the arm home, sees no cube, sees it off the goal (more than the tolerance less the live `GOAL_MARGIN`, 5 mm), or sees its top more than `FLAT_Z_MARGIN` (6 mm) above a flat cube's.
  - Any of these: back off, look, re-pick (with the pick check) and place again, at most 3 times, each recorded with its reason. `place_unreachable` stops at once, labelled.
- **Never steered by simulator truth:** the success rule only scores the episode.
- **Where it runs:** E2 runs it at the live front box and at every station, and requires success on every seed as well as the same outcome. E1 keeps the pure live loop, since it proves the env bit-identical to live.

**Tuning sweeps** (ground truth, live front and A–D, flat and turned cubes, 3,000 runs each):

| Seeds | Loop | Result | Checks that fired |
|---|---|---|---|
| 11000–11299 | ABCD pick, live place | 3,000/3,000 | narrow 8 |
| 12000–12299 | ABCD release (both checks) | 3,000/3,000 | narrow 4, re-place (off goal) 1; the camera saw every placed cube's top at 19.99 mm (limit 26 mm) |

The live supervisor's own recoveries fired as usual (diagonal 88 in each sweep; missed plus stalled 24 and 26). A check firing on a good hold costs one extra pick or place, never a failure.

## Phase 2 gate results

`python scripts/equivalence.py --seed 57000 --json docs/data/phase2_equivalence.json` (run 4, 566 s on 4 cores; full numbers in [data/phase2_equivalence.json](data/phase2_equivalence.json)):

| Gate | Criterion | Result |
|---|---|---|
| E0 | No reused live module calls PyBullet outside scene / controller / camera | PASS: 17 live modules reached, 0 bypasses (rechecked 21 Dec 2026 with manual control: still 17, 0 bypasses) |
| E-IK | 4 × 1,000 reachable targets: joint 1 = front + θ, joints 2–7 equal, within 1e-4 rad | PASS: max error 2.35e-08 rad |
| E2-free | Contact-free motion per station vs the front: 0 contacts, within 1 mm | PASS: 0 contact ticks, max 0.000 mm over 2,586 ticks |
| E1 | Station env at 0° vs the live env, camera, pure live loop: bit-identical | PASS: 300/300 bit-identical (both 300/300 success) |
| E2 | A–D vs the live front, ground truth, flat and turned cubes, ABCD release: same outcome and success on every seed | PASS: 3,000/3,000 success, same outcome on all 2,400 station runs; final cube position vs front p95 ≤ 5.3 mm, max 19.8 mm (D6) |

Earlier runs, each stopped by one failure and rerun on fresh seeds after the fix: run 1 (seed 50000: F1, F2), run 2 (55000: F3), run 3 (56000: F4, and F5 inside E1's live loop).

## Phase 3: four cameras and the station world

- **Station world (`world.py`):** the four drop zones drawn on the floor, one colour per station. Visual only: no collision shape and no mass, so the physics is bit-identical with or without them (`test_station_world_leaves_the_physics_bit_identical`). E0 allows `world` for that reason.
- **Manual control and E0 (21 Dec 2026):** manual control (`manual.py`, web demo) takes only the live teleop's pure input mapping (`CONTROLS`, `TeleopState`, `to_action`); the `teleop` module also runs the live web app's own simulator, so E0 does not follow it and refuses any other name imported from it (`boundary.LIVE_PURE`, `test_e0_only_the_pure_teleop_names_may_be_imported`). Its joint solve (`motion.solve_pose`, F18) sets joint states between a saved and a restored world, inside `motion`, which E0 already allows.
- **Station cameras (`cameras.StationCameras`):** one live camera per station, turned with it (eye, target and up). Built on first use; only the cameras a step needs are rendered.
- **Neighbour masks (D5a):** each mask is the neighbour's box grown by the cube's reach, from the floor to the cube's height. `FramedCamera` projects it with the live detector's own camera model, fills it, grows it by one pixel and blacks those pixels out before anything reads the image. Each station masks 38 pixels: a sliver at one image corner. A test checks that no point of the station's own grown box, floor or cube height, is ever masked.
- **FIND (`StationCameras.find`):** renders all four cameras and names the station only if exactly one camera sees the block. Otherwise it says why (`no block at any station` or `block seen at N stations`), which is a `perception` failure.

### Phase 3 gate results

`python scripts/perception_gate.py --seed 58000 --json docs/data/phase3_perception.json` (135 s on 4 cores; seeds 59000–62299, none used before):

| Check | Criterion | Result |
|---|---|---|
| Detection | 300 spawns per station over the whole box, any yaw: mean ≤ 2 mm, max ≤ 5 mm, none missed | PASS at every station: 300/300, mean 1.652 mm, p95 2.663 mm, max 3.131 mm |
| Search | 1,200 runs, block at a random station, arm at home facing a random station: exactly one block, at the right station | PASS: 1200/1200; error mean 1.633 mm, max 3.28 mm |
| Empty | 300 runs, no block, arm reaching over a random station: no camera reports a block | PASS: 300/300 |

The detection errors are the same at all four stations, to the micrometre: with the same seeds, each station's camera sees the same image of the same spawn (the cameras and spawns are the front's, turned), so the live detector returns the same answer.

## Phase 4: turn, then pick

- **`motion.turn_to`:** from the tucked home pose, empty-handed, joint 1 only. Minimum-jerk profile (zero speed and acceleration at both ends) peaking at 54°/s: 0.9 × the 60°/s limit, because the measured speed lags the command slightly (a profile peaking at 60°/s measured 59.65°/s, too close to the limit). Joints 2–7 are commanded to home throughout. The limits live in `config/abcd.yaml` (`turn:`).
- **Checks, in code, every control tick** (24 Hz), each with its stage label:

  | When | Check | On a breach |
  |---|---|---|
  | Before moving | Joints 2–7 within 0.5° of home, joint 1 still | `turn` "not at home", nothing moves |
  | Before moving | Target within the joint-1 limit − margin (166° − 8°) | `limit`, nothing moves |
  | Every tick | Joint 1 (measured) within 158° | `limit` |
  | Every tick | Joint-1 speed (measured) ≤ 60°/s | `turn` "speed" |
  | Every tick | Joints 2–7 within 0.5° of home | `turn` "drift" |
  | Every tick | No contact with anything except the live model's permanent wrist self-contact (D6) | `turn` "contact" |
  | At the end | Joint 1 within 0.1° of the target and still, within 1 s after the profile | `turn` "did not arrive" |

  A breach commands every joint to hold where it is. `tests/test_motion.py` injects each breach (an obstacle on the hand's path, a 90°/s profile, a knocked elbow, a start past the limit, an unreachable tolerance) and checks the label and the hold.
- **In the episode:** `env.reset(seed, options={"turn_from": station})` builds the world with the cube in the pick station's box and the arm at home facing `turn_from`, turns, then lets the live reset continue (camera primed, wrist aligned, hand to its start). The turn draws nothing from the seed's generator, so the cube, the goal and the hand's start are the same as without it. A stopped turn raises `TurnError`; `pick.turn_and_pick` turns it into a labelled episode. B ↔ C turns go the long way, through the front (260°), because joint 1 cannot pass ±166°.
- **The pick** is the Phase 2 release pick (`pick.ABCDPick`): the learned pick with `pick_recovery`, `align_wrist`, the occlusion check and the narrow-hold check. The gate script refuses to run if any of the live release switches is off.

### Phase 4 gate results

`python scripts/pick_gate.py --seed 51000 --json docs/data/phase4_pick.json` at commit `f296f8b` (671 s on 4 cores; seeds 51000–51299 flat and 52000–52299 rotated, at every station; none used before). Camera mode, release switches on. Each episode starts with the arm at home facing the front or one of the other three stations, 75 times each per condition, so every turn of the layout is covered (39–217 ticks, 45°–260°).

| Condition | Result | Pick recoveries (all recovered) |
|---|---|---|
| A flat / rotated | PASS 300/300 · 300/300 | diagonal 14, missed 3 · diagonal 2 |
| B flat / rotated | PASS 300/300 · 300/300 | diagonal 12, missed 3 · diagonal 1 |
| C flat / rotated | PASS 300/300 · 300/300 | diagonal 12, missed 4 · diagonal 1 |
| D flat / rotated | PASS 300/300 · 300/300 | diagonal 14, missed 4 · diagonal 1 |
| **All** | **PASS 2,400/2,400**, 0 failures (0 `turn`, 0 `limit`, 0 `perception`, 0 `grasp`) | |

- **Turns:** 2,400, 0 stops. Measured peak speed 53.73°/s mean, 53.92°/s max (limit 60); joint 1 lags the profile by at most 1.20°; joints 2–7 drift at most 0.0116° (limit 0.5°); 0 contacts.
- **Holds** (simulator truth, scoring only): fingers 40.98 mm mean, p95 44.71 mm, max 51.91 mm; lift 63.3 mm mean (min check 50 mm); tilt in the hand 2.42° mean, p95 7.74°, max 31.26°. The widest, most tilted holds (about 52 mm, 31°) pass the live diagonal check (52 mm) and are the F4 kind: the ABCD place check recovers them at the place. Phase 5's per-tick swing checks (block offset in the hand < 1 cm) must decide what to do with them before the swing.
- **Tuning sweep first** (seeds 13000–13299 and 14000–14299, same script): 2,400/2,400, the same turn statistics, recoveries diagonal 66, missed 23, narrow 2, stalled 1.

**Run time and the worker pool.** A turn-and-pick episode takes 1.10 s mean (p95 1.47 s, max 3.09 s) on one worker; 4 workers on 4 cores run 3.58 episodes/s. A 3,600-episode matrix of these takes 0.28 h here. The later matrices add the swing and the place; the Phase 2 release episodes (pick and place) ran at about the same cost per episode, so a full 3,600-run matrix is estimated at well under 1 h on these 4 cores: the laptop is enough, no Azure VM is needed. Phase 6 measures it again.

## Phase 5: the swing

`motion.swing(env, b)` carries the block the release pick holds at station a to station b and hands over to the place skill there. Before it, `reseat(env)` (the transport grasp, F9) makes the hold one that can be carried. Every step is scripted, so it is the same every time:

| Step | What | Why |
|---|---|---|
| re-seat | `reseat.reseat`: set the block down where it is, let go, look with the arm out of view (push it over first if it rests on an edge, F8), pick it again with the live scripted pick (hand centred on the camera's estimate, wrist at the block's seen yaw, closed at its centre height); a hold outside the face-to-face widths is retried, at most twice, then refused `grasp` (`perception` if the block is not seen) | In the tuning sweep 3 learned holds in 4,200 were off-centre along the pads or wedged against the palm and turned or fell out when carried, and the robot cannot tell these holds apart (F9). The scripted pick gives a centred, shallow hold by construction (0.25–0.38 s) |
| check | Block grasped and lifted ≥ 5 cm, else stop `grasp` (nothing moves); b = a is a `plan` refusal | No swing without a verified hold |
| up | Straight up to a hand height of 0.20 m | Inside the place skill's trained hand-over range (0.07–0.22 m) |
| centre | Straight, at 0.20 m, to above a's drop-zone centre (station frame (0.525, 0)) | Every station's zone is at this same station-frame point |
| rotate | Joint 1 only, by θb − θa, minimum jerk, joints 2–7 held at the controller's IK for that pose | The hand moves on a circle at constant height and radius and ends exactly above b's zone centre. The plain difference is used, so B ↔ C goes the long way (260°, through the front) and never through the back (±180°, past the limit) |
| rebase | `env.rebase(b)`: the env works in b's frame | Needed before any station-frame move at b |
| lower | Straight down to 0.10 m | Inside the place skill's trained "above the goal" start |
| hand-over | Hand within 3 cm of b's zone centre along x and y, height 0.05–0.15 m, else stop `transit` | The live `_reset_grasped(above_goal=True)` range (fix T2) |
| settle | 10 ticks held, then `env.reprime()`: one camera update from b's camera, target at the hand | |

**Checks on every control tick**, each with its label; a breach holds every joint where it is:

| Check | Limit | Label |
|---|---|---|
| Block still grasped (both fingers on it) | — | `transit` "dropped" |
| Block's movement in the hand since the swing began (simulator truth, standing in for a wrist camera or finger force sensing) | < 1 cm | `transit` "slip" |
| Contacts other than gripper–block (palm and fingers, F7) and the live model's wrist self-contact (D6), of the arm or of the block | none | `transit` "contact" |
| Joint 1 within 166° − 8° | 158° | `limit` |
| Rotation: measured joint-1 speed and acceleration | 45°/s, 90°/s² (profile peaks at 0.9 of each: 40.5°/s) | `transit` |
| Rotation: joints 2–7 drift from where they are held | 0.5° | `transit` |
| Rotation: arrives within 0.1° and still, within 1 s after the profile | — | `transit` |

**`rebase(b)`** switches the adapters (scene, controller, camera and its masks, zones) to b, and re-expresses the env's world-fixed positions (pick spot, goal, a free-standing object estimate) in b's frame. Positions carried with the arm need nothing: rotated together with the station frame, a held block's offset from the hand, the hand's target and the wrist yaw keep their station-frame values. The start height (`_object_z0`) is a height, which the rotation does not change. A rebase with a target zone set is refused: a's zone is not axis-aligned in b's frame (Phase 6 sets the target at b).

`tests/test_swing.py` (19 tests) picks with the live scripted pick (the same hold on every machine, F6) and injects each fault: the gripper opening mid-swing, the block shoved 12 mm in the hand, an obstacle on the swing circle, a target past the joint limit, a 67.5°/s profile, an unbounded-acceleration profile, a hand-over below the trained range; and F7's palm hold (carried) against arm and floor contacts (stopped). `tests/test_reseat.py` (4 tests) injects F9's off-centre hold (re-seated within 6 mm, then carried), a block the camera cannot see, a scripted pick that keeps failing, and a block left on an edge.

### Phase 5 gate results

`python scripts/swing_gate.py --json docs/data/phase5_swing.json` at commit `e597530`, camera mode, release switches on, gate seeds 53000–54799 (pairs A>B … B>D) and 63000–64799 (C>A … D>C), each pair 300 seeds of its own; the margin runs reuse the B>C and C>B seeds. 4,200 episodes in 32.1 min on 4 cores. [Data](data/phase5_swing.json).

| Test | Pass rule | Result |
|---|---|---|
| Swing: 12 pairs × 300 | 3,600/3,600, 0 drops, 0 limit stops | **PASS** 3,600/3,600 (every pair 300/300), 0 drops, 0 limit stops |
| Margin: B↔C × 300 at 1.5 × speed | 0 drops | **PASS** 600/600, 0 drops |
| Rebase: env positions vs ground truth | < 1 mm | **PASS** 4,200/4,200: pick spot, goal, hand and hand target 0.000 mm; held estimate changed by mean 0.50 mm, max 3.11 mm (inside its slip + 1 mm) |
| Hand-over: hand inside the trained start | 100% | **PASS** 4,200/4,200: hand height 0.1018–0.1019 m above b's zone centre |

Measured along the way (swing test; margin in brackets):

- **Rotation:** peak speed 40.48°/s (60.61°/s), limit 45°/s (67.5°/s). Peak acceleration max 39.6°/s² (39.3°/s²), limit 90°/s² (135°/s²). Joints 2–7 drift at most 0.133°, limit 0.5°.
- **The block in the hand:** slip mean 0.68 mm, max 3.09 mm (3.14 mm), limit 10 mm. Held estimate error mean 2.33 mm before the swing, 2.38 mm after.
- **Recoveries before the swing:** 0 re-seat retries. Pick recoveries: diagonal 117, missed 41, stalled 3, narrow 3, F8 push-over 3. Each is logged per pair in the JSON.
- **Time:** 1.79 s per swing episode (pick, re-seat and swing), 2.18 episodes/s on 4 workers.

### Phase 5 tuning

Three full sweeps of the gate on tuning seeds (15000+ and 17000+, 3,600 swings + 600 margin runs each), each failure root-caused before the next:

| Sweep | Swing | Margin | Failures | Fixed by |
|---|---|---|---|---|
| 1 | 3,509/3,600 | 590/600 | 100 `transit` "contact: robot link 8" (the palm on the held block, present before the swing moved); 1 `grasp` (15981 B>A) | F7: palm + fingers touching the block are the hold; F8: push over a block left on an edge |
| 2 (F7) | 3,596/3,600 | 600/600 | 2 `transit` slip 10.1 mm, 1 `transit` dropped (off-centre and palm-wedged holds); 15981 again (its workers predated F8) | F9: the transport grasp (`reseat`) |
| 3 (F7–F9) | 3,600/3,600 | 600/600 | none; rebase 4,200/4,200, hand-over 4,200/4,200 | |

Sweep 3: slip mean 0.69 mm, max 3.11 mm (was up to 9.04 mm without the re-seat); the held block's estimate error mean 2.35 mm, max 6.62 mm before the swing (was up to 27 mm); 9 F8 push-overs, 0 re-seat retries; 1.78 s per episode (4 workers).

## Phase 6: place at the target station

`chain.ABCDChain(env, lift_model).run(a, b, seed)` runs the full chain: *move the block from a to b*. Every step is a skill from the earlier phases, except the final check:

| Step | What | Failure label |
|---|---|---|
| pick | The release pick at a (`ABCDRelease.picker`: the learned pick and its recoveries, F2, F8) | `perception` if it lost sight of the block, else `grasp` |
| re-seat | The transport grasp (`reseat`, F9); since F11 the block is set down on a's centre line first | its own (`grasp` / `perception`) |
| swing | `motion.swing` to b, rebase to b's frame, hand-over above b's zone (Phase 5) | `transit` / `limit` / `plan` |
| place (release) | The live hybrid controller's planned place, goal = b's drop-zone centre, checked by the robot (camera, arm home) and redone at most 3 times (`ABCDRelease.place`: F4, F5); a finger that does not let go is closed, lowered and opened again (F10). It starts from wherever the hand is, so it needs no trained start range | `place` |
| place (extra, not release) | The live learned place skill and its supervisor (`place_recovery`) from the hand-over; the env scores it against b's zone. Only at A and D (D5b) | `place` |
| check | The live success rule (released low, fingers clear, at rest, upright, inside the zone; the planned place scores against `place.goal_tolerance` around the zone centre, which lies inside the zone), plus: simulator truth puts the block's centre in b's zone and in no other station's box, and a search over all four cameras sees it at b only | `place` (not at b only), `perception` (not seen at b only) |

`tests/test_chain.py` (10 tests) runs the planned place (A>C) and the learned place (B>D) end to end, refuses the learned place at a back station and an unknown mode, labels an injected place failure `place`, catches a block that ends in the wrong station's zone (`place`) and a block the cameras do not see (`perception`), and covers F10 (below). `tests/test_reseat.py` adds F11's regression test.

### Phase 6 gate results

`python scripts/chain_gate.py --seeds 65000-72199 --learned --json docs/data/phase6_chain.json` at commit `c567efc`, camera mode, release switches on, planned place. Gate seeds 65000–68599 flat (each pair 300 seeds of its own), 68600–72199 rotated block (random yaw in the live `object.yaw_range`); the learned place reuses the flat seeds of the 6 pairs ending at A or D. 9,000 episodes in 72.5 min on 4 cores. [Data](data/phase6_chain.json).

| Test | Pass rule | Result |
|---|---|---|
| Full chain, planned place: 12 pairs × 300 | 3,600/3,600 | **PASS** 3,600/3,600 (every pair 300/300); at b only 3,600, seen at b only 3,600 |
| Full chain, planned place, rotated block: 12 pairs × 300 | 3,600/3,600 | **PASS** 3,600/3,600 (every pair 300/300); at b only 3,600, seen at b only 3,600 |
| Extra (not gated): learned place, 6 pairs × 300 ending at A or D | measured | 1,800/1,800 (every pair 300/300); at b only 1,800, seen at b only 1,800 |

Measured along the way (flat; rotated; learned):

- **Place:** distance from b's zone centre mean 3.95 mm, max 18.12 mm; mean 3.83 mm, max 17.32 mm; mean 2.00 mm, max 8.88 mm (zone half-width 50 mm). The camera's estimate of that distance (planned place) agrees within about 1 mm on average: mean 3.29 mm, max 18.43 mm (flat); mean 3.27 mm, max 17.87 mm (rotated). Tilt at rest at most 0.012°.
- **Recoveries:** let-go retries (F10) in 86 flat places (84 once, 2 twice) and 65 rotated (64 once, 1 twice), 0 learned; 0 re-places, 0 re-seat retries. Pick recoveries: flat diagonal 110, missed 33, stalled 5, tip after diagonal 2; rotated diagonal 18, missed 8, stalled 1. Each is logged per pair in the JSON.
- **The block in the hand:** slip during the swing max 2.66 mm; 3.06 mm; 2.31 mm (limit 10 mm).
- **Time:** 1.86 s; 1.83 s; 2.22 s per full-chain episode (pick, re-seat, swing, place, check), 2.07 episodes/s on 4 workers.

### Phase 6 tuning

Before the gate, a quick look at 2% of the gate's size, then two full sweeps of the gate on tuning seeds (12 pairs × 300 flat, 12 × 300 rotated, and the learned place on the 6 pairs ending at A or D), each failure root-caused before the next:

| Run | Seeds | Flat | Rotated | Learned (extra) | Failures | Fixed by |
|---|---|---|---|---|---|---|
| Quick look | 20000+ | 71/72 | 72/72 | 36/36 | 1 `place` (21203 B>C: the cube hung on a finger after the open, then fell out of view) | F10: the let-go check |
| Sweep 1 (F10) | 20000–27199 | 3,600/3,600 | 3,588/3,600 | 1,800/1,800 | 12 `limit` in swing *up*, all rotated blocks from B or C (joint 1 at 160.3–160.9° after the re-seat) | F11: re-seat on the centre line |
| Sweep 2 (F10, F11) | 27200–34399 | 3,600/3,600 | 3,600/3,600 | 1,800/1,800 | none | |

Sweep 2: let-go retries in 57 flat and 55 rotated places (1.6%), 0 learned; 0 re-places, 0 re-seat retries. Planned place distance from the zone centre mean 3.95 mm, max 18.43 mm (flat), mean 3.86 mm, max 21.43 mm (rotated); learned mean 1.99 mm, max 9.02 mm. Slip in the hand max 3.05 mm. 1.84–2.24 s per episode, 2.05 episodes/s on 4 workers (9,000 episodes in 73 min): the full matrix runs on these 4 cores, no Azure VM needed.

## Phase 7: executor, Plan Spec v2, rule planner

A typed instruction in, the block moved, or a labelled stop before any motion. The contract is the planner side's **Plan Spec v2.1** (approved by both collaborators, 18 Dec 2026), vendored byte for byte with its source commit and hashes ([spec_v2/](../src/pickplace_abcd/planning/spec_v2/README.md)); how the robot and the planner talk, and the notes for the planner side, are in [planner_integration.md](planner_integration.md).

| Module | What |
|---|---|
| `planning/spec.py` | Loads the v2 schemas. `check_plan` adds what a schema cannot say: FIND and PICK name the same object, and the plan answers *this* request (PLACE = the requested destination, the requested object) |
| `planning/rules.py` | The rule planner. `parse_instruction`: exact phrases to a destination ("from A to C", "station d", "STATION_C", "the back-left station", "the blue zone"), refusing what it cannot read. `plan`: the v2 planning rules, in the planner side's check order, so both answer every shared case alike |
| `planning/client.py` | `POST /plan`, at most 5 s in total; a checked plan or refusal is the answer; anything else (down, slow, a body outside the contract, a plan for another request) falls back to the rule planner, recorded as `fallback` with the reason |
| `planning/server.py` | The rule planner behind the same HTTP endpoints and status codes as the planner service |
| `executor.py` | `ABCDExecutor`: sessions and commands (below) |

A command, each step checked, each failure labelled:

| Phase | What | Failure | Arm moves? |
|---|---|---|---|
| parse | The rule reading: destination, and "from X" if said | `plan` (v2 code) | no |
| find | Four-camera search, 3 looks 5 ticks apart: the block at exactly one station, the same each time | `perception` | no |
| check | "from X" is where the block is | `plan` | no |
| plan | v2 request (the scene from the search) to the planner; the answer checked against the request | `plan` (v2 code) | no |
| turn | PICK: turn joint 1 from where the arm faces to the block's station (Phase 4), the world kept | `turn` / `limit` | yes |
| pick … check | PICK and PLACE: the Phase 6 chain from the pick on (`ABCDChain.carry`): pick, re-seat, swing, planned place at the PLACE station's zone, final check (at b only, seen at b only) | its own stages | yes |
| end | END: arm home (the place ends there), both fingers clear of the block | `place` | yes |

**The world persists** (the start-and-reset rule): `new_session(seed, start_station=None)` puts the block at a random station (A–D with equal chance from the seed, or the one given), at a random spot and yaw in its box (the env's draw), and the arm at home facing the front; each command starts from the world the last one left (`env.reset(options={"keep_object": True, "turn_from": ...})`: nothing rebuilt or moved, the turn first checks the arm is at home). After a failed command, start a new session.

`tests/test_executor.py` (40 tests) runs commands end to end (A>C, then C>B in the same world) through the rule planner over HTTP, and injects every way to stop: each of the 25 shared error answers, 4 plans that do not answer the request, 5 refusals of the robot's own, no block seen, a search that disagrees with itself, an arm not at home. Each refusal must leave the arm and the block where they were. `tests/test_planning_*.py` hold the spec files to their recorded hashes, the rule planner and the client to the 60 shared cases (in process and over HTTP), the phrases to their readings, and the client's fallbacks to their reasons.

### Phase 7 gate results

`python scripts/executor_gate.py --seeds 75800-79399 --json docs/data/phase7_executor.json` at commit `ece7d9d`, camera mode, release switches on, the rule planner served over local HTTP. Gate seeds 75800–79399, each pair 300 seeds of its own; the block at any yaw (the live `object.yaw_range`), each command a new session with the block at a; the six phrasings cycle by seed. 3,600 commands in 41.7 min on 4 cores. [Data](data/phase7_executor.json).

| Test | Pass rule | Result |
|---|---|---|
| Contract: the 60 shared cases, fixtures checked and answered over HTTP | 60/60, healthy | **PASS** 60/60 (every category full); answer 1.88 ms mean, 3.32 ms max |
| Stops: 25 shared error answers, 4 plans that do not answer the request, 5 robot refusals | 34/34, nothing moves | **PASS** 34/34; max joint/pose change 1.91e-07 |
| Matrix: 12 pairs × 300 commands through the executor | 3,600/3,600, every plan from the planner | **PASS** 3,600/3,600 (every pair 300/300); 3,600 from the planner, 0 retried, 0 fallback; at b only 3,600, seen at b only 3,600 |

Measured along the way:

- **Place:** distance from b's zone centre mean 3.81 mm, max 22.74 mm (half-width 50 mm).
- **Recoveries:** pick diagonal 19, missed 9; let-go retries 62; 0 re-places, 0 re-seat retries.
- **The block in the hand:** slip during the swing max 4.08 mm (limit 10 mm).
- **Time:** the plan inside a command 3.44 ms mean, 19.0 ms max; 2.58 s per command (parse, 3 looks, plan, turn, pick, re-seat, swing, place, check), 1.44 commands/s on 4 workers.

**The first gate run failed** (seeds 72200–75799, commit `46f8144`): 3,599/3,600. B>C 73477 moved the block correctly but on the rule planner's plan, because the planner closed an idle keep-alive connection as the request went out (F12, [failures.md](failures.md)). Fixed in the client (one retry on a new connection, idle connections dropped after 1 s), with regression tests; the gate was rerun from 0 on fresh seeds (above). Those seeds are not reused. [Data of the failed run](data/phase7_executor_run1_f12.json). A run before it, on the same seeds, was stopped by the session's 30-minute limit on background jobs before it printed or saved anything; no result of it was seen.

### Phase 7 tuning

Before the gate, a quick look at 2% of the gate's size, then one full sweep of the gate on tuning seeds, with the rule planner served over local HTTP:

| Run | Seeds | Contract | Stops | Matrix | Failures |
|---|---|---|---|---|---|
| Quick look | 35000+ (2%) | 60/60 | 34/34 | 72/72 | none |
| Sweep 1 | 35000–38599 | 60/60 | 34/34 | 3,600/3,600 | none |

Sweep 1: every plan from the planner (3,600, no fallback); at b only 3,600, seen at b only 3,600. Pick recoveries: diagonal 19, missed 8, stalled 2, narrow 1; let-go retries 51; 0 re-places, 0 re-seat retries. Place distance from b's zone centre mean 3.89 mm, max 25.61 mm (half-width 50 mm); slip in the hand max 2.72 mm. Plan time inside a command mean 3.33 ms, max 22.01 ms; 2.78 s per command, 1.33 commands/s on 4 workers (45 min).

Found while writing the tests, not by a gate: "move the block to A and B" read as A (a bare letter after "and" was not a station). An upper-case letter after "and", "or" or "then" now counts as a station, so it is refused as two destinations; the article "a" is unaffected. Regression cases in `tests/test_planning_rules.py`.

**The planner side's own server**, run through the same gate as a smoke test (72 commands, tuning seeds 39000+): contract 60/60, stops 34/34, matrix 72/72 with every plan from it ([planner_integration.md](planner_integration.md#measured-the-planner-sides-own-server-end-to-end)).

## Deviations from the plan's letter (and why)

| Plan says | Done | Why |
|---|---|---|
| Phase 0.1: tag `pickplace-v10` and push it | The tag is created locally; pushing it needs the owner | This session may only push its work branch (the push was refused). The checklist assigns the tag to Rishi. |
| Back stations "about ±120°" | ±130° | The audit's formula gives 130°. 120° would also break the camera spacing worse (75° from A). |
| CI runs the guard script, which runs the live test suite | CI runs `check_live_untouched.sh --diff-only`; the full live suite runs locally for the gate and in the live project's own workflow | With no live file changed, the live suite's result cannot change. Rerunning it here would add about 20 minutes to every PR. |
| A PR template | [PR_CHECKLIST.md](PR_CHECKLIST.md), pasted into each PR | A repository-wide template would apply to every project's PRs. |
| Empty module stubs in Phase 0 | Each module is added in the phase that implements it | Empty files would only document intent. |
| E2: station-frame paths within 1 mm | E2 gates on the same outcome for every seed (flat and rotated cubes) and reports path deviations; new E2-free holds the adapters to 1 mm | The live robot model's permanent wrist self-contact makes PyBullet's physics direction-dependent (D6). |
| E2: same outcomes with the live release controller | E2 runs the ABCD release (the live controller plus a pick check and a place check with re-place) at the front and the stations, and also requires success on every seed | The live controller misses about 1 run in 2,000–3,000 from an imperfect hold (F2, F4, F5), at the front too. E1 still runs the pure live loop. |
| Phase 4: `turn_to` at most 60°/s | The profile peaks at 54°/s; 60°/s is the hard limit on the measured speed, checked every tick | A profile peaking at 60°/s measured 59.65°/s: a hard check at the limit would have no margin. |
| Phase 4: turn "from the tucked home pose" | Each gate episode starts at home facing the front or another station (cycled by seed) | Covers every turn the executor can ask for, including B ↔ C (260°, through the front), not only turns from the front. |
| Phase 5 step 7: settle, then rebase | Rebase right after the rotation, before lowering; the estimator is re-primed after the settle | Lowering is a station-frame move at b, so the frame must be b's first. The rebase itself does not depend on the settle. |
| Phase 5: "block offset in the hand < 1 cm" | The block's movement in the hand since the swing began < 1 cm (simulator truth) | The re-seat centres the hold first (within about 6 mm, camera error); what must not happen after it is the block moving in the hand. A real arm would watch this with a wrist camera or finger force sensing. |
| Phase 5 swing test: "block held from a verified grasp" | The release pick, then the transport grasp (`reseat`: set down, look, scripted pick) before every swing | No robot-side signal tells a hold that will turn in the hand from a good one (F9: the overhead camera sees none of a held block; width, hand height and the estimate at contact do not separate them), so the hold is made good instead of checked. |
| Phase 5 margin test: 1.5 × nominal speed | The rotation's profile and its speed and acceleration limits are all scaled by 1.5 (peak 60.75°/s) | The test proves grip margin; with the 45°/s limit unscaled, it would only prove that the speed check fires. |
| Phase 5 rebase test: env positions vs ground truth < 1 mm | Pick spot, goal, hand and hand target < 1 mm; the held block's estimate changes by less than the measured slip + 1 mm | The held estimate carries the live estimator's own error (centring on the hand, F5: up to about 17 mm for an off-centre hold) before and after the swing; the rebase must not add to it. |
| FramedScene `zones`: this station's drop zone | Phase 3 draws every station's zone and gives `FramedScene` its own (`set_station`); the live `zones=True` (front-box zones) stays refused | The place uses the zones from Phase 6. Phase 2's gates use the random goals, as the live evaluations do. |
| Phase 6: "success rule unchanged (task.py) … inside the zone" | The planned place keeps the live rule's goal tolerance around the zone centre (which lies inside the zone); the learned place uses the env's zone rule; the final check adds simulator truth that the centre is in b's zone | The live hybrid place scores against a goal point, not a zone; a tolerance circle inside the zone is the stricter of the two. |
| Phase 6: the fully learned place for every pair | Measured on the 6 pairs ending at A or D | Decision D5b: the learned controllers run only at the front stations. |
| Phase 6: the live planned place unchanged | Unchanged, behind a controller wrapper that, after the open, re-closes, lowers and re-opens when a finger still touches the cube (F10) | A cube snagged on a finger was carried off and lost (1 in 72 in the quick look); about 2% of planned places now take this retry (151 of 7,200 in the gate). |
| Phase 5's re-seat: set down where the block is | Set down on the station's centre line (drop-zone centre), then re-picked (F11) | A rotated block at a back box's edge drove joint 1 past the swing limit. Phase 5's results predate this change; Phase 6's gate covers the swing with it. |
| Gate seeds 50000–64999 | 50000–89999; Phase 6 uses 65000–72199 | Phases 2–5 used most of the original range; extended with the user. |
| Phase 7: a v2 executor that reuses the live `PlanExecutor`'s step checks by import | The executor runs the ABCD skills (Phases 4–6), whose own checks and recoveries replace the live ones | The live executor is a per-tick state machine for the front-box learned pick and place; the ABCD chain is the scripted turn, release pick, re-seat, swing and planned place, each already checked. |
| Phase 7: low-confidence plans (< 0.90) wait for confirmation | A plan below 0.90 is not used (it breaks the v2 plan schema); the rule planner answers instead | Plan Spec v2 makes the planner refuse below 0.90 (`PLAN_NOT_POSSIBLE`), so no low-confidence plan reaches the robot. |
| Phase 7: the rule planner turns phrases into plans | It turns phrases into the v2 request's `destination_station`; the planner (or the rule planner's v2 rules) plans from that | v2 makes `destination_station` authoritative and the planner does not read the instruction. Who reads language is open with the planner side ([planner_integration.md](planner_integration.md)). |
| Phase 7: "same POST /plan contract" (v1) | The v2 contract: 200 with a plan, 400/422 with a v2 error | The planner side's Plan Spec v2. |
| Phase 7: FIND "3 frames in a row" | 3 four-camera searches, 5 physics ticks apart, that must agree | A static scene renders the same image twice; ticks in between make the looks separate observations. |
| Phase 7 matrix: "12 pairs × 300 through the executor" | Each command in a new session with the block at a, at any yaw (the start rule), phrased in one of 6 ways | Every command starts from a known pair; the persistent world (several commands in one session) is covered by the tests and by `run_task.py`. |
