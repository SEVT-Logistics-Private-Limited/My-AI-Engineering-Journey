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
| `FramedScene` | wraps the live `Scene` (composition) | `object_state`, `object_velocity`, `place_object`, `randomize_object` (the live draw, same numbers, in the station frame), `add_goal_marker`, `reset`/`reset_robot` (home turned to face the station), `zones` (none until Phase 3) | ids, `cfg`, `step`, contacts, `is_grasped`, tilt, bottom height. **Anything else raises** |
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

## The ABCD pick: refusing an edge hold (failure F2)

The first E2 run found one topple (50146@B, [failures.md F2](failures.md)). Its root cause is in the live release controller, not the frames:

- **What happens:** the descending fingers tip the cube about 11°. In about 1 pick in 300 they close on a cube tipped 36–45°, gripping two **edges** instead of two faces. Set down like that, the cube can land on a corner and stay balanced there.
- **How it shows:** the fingers stand **narrower** than the cube. Over 3,000 tuning picks (seeds 10000–10299, live front and A–D, flat and turned cubes):

  | Hold | Picks | Finger width | Cube tilt in the hand |
  |---|---|---|---|
  | Edge to edge | 10 | 25.8–38.7 mm | 36–45° |
  | Face to face | 2,990 | 39.5 mm and up | any (wide holds reach 41° too, and set down safely) |

- **The fix (`pick.ABCDPick`):** a subclass of the live `SupervisedPick` that adds one check once the cube is lifted. Fingers under `NARROW_HOLD_FRACTION` = 0.975 × the cube (39.0 mm) mean an edge hold. The live supervisor's own recovery for a diagonal hold then runs: put the cube down, let go, back off, look, pick again (at most 3 times, each recorded).
  - Uses only the gripper's width, as a real arm would.
  - The live diagonal check is unchanged; the live project is not edited.
- **Where it runs:** E2 runs it at the live front box and at every station, and requires success on every seed as well as the same outcome. E1 keeps the pure live loop, since it proves the env bit-identical to live.

- **Tuning sweep (fresh tuning seeds 11000–11299, ground truth, live front and A–D, flat and turned cubes):** 3,000/3,000 success. The narrow check fired 8 times (seed 11013 at A, B and D; 11024 and 11278 at D; 11278 at C; 11245 turned at A; 11083 at the live front), and each pick recovered. The live recoveries also fired as usual: diagonal 88, stalled 19, missed 5. A check firing on a good hold would cost only one extra pick, never a failure.

## Deviations from the plan's letter (and why)

| Plan says | Done | Why |
|---|---|---|
| Phase 0.1: tag `pickplace-v10` and push it | The tag is created locally; pushing it needs the owner | This session may only push its work branch (the push was refused). The checklist assigns the tag to Rishi. |
| Back stations "about ±120°" | ±130° | The audit's formula gives 130°. 120° would also break the camera spacing worse (75° from A). |
| CI runs the guard script, which runs the live test suite | CI runs `check_live_untouched.sh --diff-only`; the full live suite runs locally for the gate and in the live project's own workflow | With no live file changed, the live suite's result cannot change. Rerunning it here would add about 20 minutes to every PR. |
| A PR template | [PR_CHECKLIST.md](PR_CHECKLIST.md), pasted into each PR | A repository-wide template would apply to every project's PRs. |
| Empty module stubs in Phase 0 | Each module is added in the phase that implements it | Empty files would only document intent. |
| E2: station-frame paths within 1 mm | E2 gates on the same outcome for every seed (flat and rotated cubes) and reports path deviations; new E2-free holds the adapters to 1 mm | The live robot model's permanent wrist self-contact makes PyBullet's physics direction-dependent (D6). |
| E2: same outcomes with the live release controller | E2 runs the ABCD pick (the live supervised pick plus a narrow-hold check) at the front and the stations, and also requires success on every seed | The live pick lets an edge hold through, which toppled 2 times in 6,000 measured runs (F2). E1 still runs the pure live loop. |
| FramedScene `zones`: this station's drop zone | No zones yet (`zones=True` is refused) | The drop zones are drawn with the station world (Phase 3) and used by the place (Phase 6). Phase 2's gates use the random goals, as the live evaluations do. |
