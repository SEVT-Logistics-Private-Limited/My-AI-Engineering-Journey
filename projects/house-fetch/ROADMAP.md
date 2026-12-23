# Roadmap: House Fetch

The full plan, with every task and number, is [docs/PLAN.md](docs/PLAN.md). This page shows where it stands. Results as measured: [docs/results.md](docs/results.md).

**Rule:** zero failures. One failure stops a gate until it has a cause, a fix and a test ([failures](docs/failures.md)); then the gate starts again from 0 on new seeds.

## Status, 23 December 2026

| Task | Status |
|---|---|
| **R0–R7** project, house, driving, finding, picking, carrying, placing, commands | Done |
| **R8, gate S1** one table in each room | Passed: 9,444/9,444 |
| **M1–M4, gate M** driving by hand on a laptop, a phone and a gamepad | Passed: 300/300 sessions, 3 full runs in a real browser |
| **R20–R24, M5, gate S2** counter, bed edge, floor | Passed: 4,800/4,800 commands, 300/300 sessions by hand |
| **R30–R35, M6, gate S3** room search, wheels that slip, floor markers | Passed: 5,700/5,700 commands, 300/300 sessions by hand. Still to do here: repeat J2 with the planner in use then |
| **R9** recorder and takeover | Passed: 600/600 |
| **R10** online demo | Prepared and tested in its container on this machine: 300/300 commands, 10 visitors at once. Not deployed: that costs money and needs an OK |
| **Tags** `house-stage1`, `-stage2`, `-stage3` | After J2, as the plan says |

## Waiting for others

| What | Who | Blocks |
|---|---|---|
| **J1:** agree Plan Spec v3 and the [open points](docs/joint_test.md#open-points-for-j1), tag `spec-v3.0` | Rekha and Rishi | J2 |
| **K4:** the rule release `planner-v3.0.0` | Rekha | J2 |
| **J2:** 1,200 fetches and 144 refusals through her planner. The robot side is ready: [how to run it](docs/joint_test.md) | both | tag `house-stage1` |
| **J3:** the same with the model reader | both | the model replaces the rules |
| An OK to spend money | the lead, then Rishi | the Azure app |

## Not in this plan

"Bring the red block" without naming a room, moving obstacles, learned skills, Isaac Lab, a real robot. Each needs its own decision.
