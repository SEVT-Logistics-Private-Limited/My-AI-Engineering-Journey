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
- **Joint 7:** at most 120.17°, a margin of 45.8° to its limit. A station does not change joint 7: in the station frame the wrist sees the same cube yaws, and the controller's rest pose turns with the station (Phase 2).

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

## Deviations from the plan's letter (and why)

| Plan says | Done | Why |
|---|---|---|
| Phase 0.1: tag `pickplace-v10` and push it | The tag is created locally; pushing it needs the owner | This session may only push its work branch (the push was refused). The checklist assigns the tag to Rishi. |
| Back stations "about ±120°" | ±130° | The audit's formula gives 130°. 120° would also break the camera spacing worse (75° from A). |
| CI runs the guard script, which runs the live test suite | CI runs `check_live_untouched.sh --diff-only`; the full live suite runs locally for the gate and in the live project's own workflow | With no live file changed, the live suite's result cannot change. Rerunning it here would add about 20 minutes to every PR. |
| A PR template | [PR_CHECKLIST.md](PR_CHECKLIST.md), pasted into each PR | A repository-wide template would apply to every project's PRs. |
| Empty module stubs in Phase 0 | Each module is added in the phase that implements it | Empty files would only document intent. |
