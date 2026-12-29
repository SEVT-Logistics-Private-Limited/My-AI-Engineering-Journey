# Roadmap: House Fetch

The full plan, with every task and number, is [docs/PLAN.md](docs/PLAN.md). This page shows where it stands. Results as measured: [docs/results.md](docs/results.md).

**Rule:** zero failures. One failure stops a gate until it has a cause, a fix and a test ([failures](docs/failures.md)); then the gate starts again from 0 on new seeds.

## Status, 29 December 2026

Since 26 December both sides, the robot and the planner, are built by the same team.

| Task | Status |
|---|---|
| **R0–R7** project, house, driving, finding, picking, carrying, placing, commands | Done |
| **R8, gate S1** one table in each room | Passed: 9,444/9,444 |
| **M1–M4, gate M** driving by hand on a laptop, a phone and a gamepad | Passed: 300/300 sessions, 3 full runs in a real browser |
| **R20–R24, M5, gate S2** counter, bed edge, floor | Passed: 4,800/4,800 commands, 300/300 sessions by hand |
| **R30–R35, M6, gate S3** room search, wheels that slip, floor markers | Passed: 5,700/5,700 commands, 300/300 sessions by hand |
| **R9** recorder and takeover | Passed: 600/600 |
| **R10** online demo | Prepared and tested in its container on this machine: 300/300 commands, 10 visitors at once. [Online](https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/) since 29 December 2026: 12/12 commands there ([results](docs/results.md#the-live-demo)) |
| **J1** Plan Spec v3 | Approved on 26 December 2026: [the spec](src/house_fetch/planning/spec_v3/PLAN_SPEC_V3.md), 100 shared cases. Revision 3, approved on 27 December 2026, reads sentences more strictly ([H54](docs/failures.md#h54-words-nobody-looked-at)) |
| **K2–K4** the planner service that reads with rules | Released on 27 December 2026 as `planner-v3.0.0` in `Robot_Brain_project` |
| **J2** the joint test with that release | Passed in Stage 1 and in Stage 3: 100/100 shared cases, 1,200/1,200 fetches, 144/144 refusals each ([results](docs/results.md#the-joint-test-with-the-planner-j2)) |
| **Tags** `house-stage1`, `-stage2`, `-stage3` | Added on 27 December 2026 |

## What comes next

| What | Who | Needed for |
|---|---|---|
| **J3:** the joint test with the 551M model as the reader (K5–K9). Code and training data are ready; it is being trained on Colab, and round 1 did not reach 100% | us | the model replaces the rules |

## Not in this plan

"Bring the red block" without naming a room, moving obstacles, learned skills, Isaac Lab, a real robot. Each needs its own decision.
