# Roadmap: House Fetch

The full plan, with every task and number, is [docs/PLAN.md](docs/PLAN.md). This page shows where it stands. Results as measured: [docs/results.md](docs/results.md).

**Rule:** zero failures. One failure stops a gate until it has a cause, a fix and a test ([failures](docs/failures.md)); then the gate starts again from 0 on new seeds.

## Status, 26 December 2026

Since 26 December both sides, the robot and the planner, are built by the same team.

| Task | Status |
|---|---|
| **R0–R7** project, house, driving, finding, picking, carrying, placing, commands | Done |
| **R8, gate S1** one table in each room | Passed: 9,444/9,444 |
| **M1–M4, gate M** driving by hand on a laptop, a phone and a gamepad | Passed: 300/300 sessions, 3 full runs in a real browser |
| **R20–R24, M5, gate S2** counter, bed edge, floor | Passed: 4,800/4,800 commands, 300/300 sessions by hand |
| **R30–R35, M6, gate S3** room search, wheels that slip, floor markers | Passed: 5,700/5,700 commands, 300/300 sessions by hand. Still to do here: repeat J2 with the planner in use then |
| **R9** recorder and takeover | Passed: 600/600 |
| **R10** online demo | Prepared and tested in its container on this machine: 300/300 commands, 10 visitors at once. Not deployed: that costs money and needs an OK |
| **J1** Plan Spec v3 | Approved on 26 December 2026: [the spec](src/house_fetch/planning/spec_v3/PLAN_SPEC_V3.md), 100 shared cases. Revision 3 reads sentences more strictly ([H54](docs/failures.md#h54-words-nobody-looked-at)) and waits for approval |
| **Tags** `house-stage1`, `-stage2`, `-stage3` | After J2, as the plan says |

## What comes next

| What | Who | Needed for |
|---|---|---|
| **K2–K4:** the planner service that reads with rules, release `planner-v3.0.0`. Built and tested; the release waits for the approval of revision 3 | us, in `Robot_Brain_project` | J2 |
| **J2:** 1,200 fetches and 144 refusals through that service ([how to run it](docs/joint_test.md)). [Practised](docs/results.md#practice-with-the-planner-service) in Stage 1 and Stage 3 without a failure | us | tag `house-stage1` |
| **J3:** the same with the model reader (K5–K9) | us | the model replaces the rules |
| An OK to spend money | the lead, then Rishi | the Azure app |

## Not in this plan

"Bring the red block" without naming a room, moving obstacles, learned skills, Isaac Lab, a real robot. Each needs its own decision.
