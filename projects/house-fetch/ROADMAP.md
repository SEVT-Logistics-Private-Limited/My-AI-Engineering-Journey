# Roadmap: House Fetch

The full plan, with every task and number, is [docs/PLAN.md](docs/PLAN.md). This page shows where it stands. Results as measured: [docs/results.md](docs/results.md).

**Rule:** zero failures. One failure stops a gate until it has a cause, a fix and a test ([failures](docs/failures.md)); then the gate starts again from 0 on new seeds.

## Status, 31 December 2026: project completed

Since 26 December both sides, the robot and the planner, are built by the same team.

| Task | Status |
|---|---|
| **R0–R7** project, house, driving, finding, picking, carrying, placing, commands | Done |
| **R8, gate S1** one table in each room | Passed: 9,444/9,444 |
| **M1–M4, gate M** driving by hand on a laptop, a phone and a gamepad | Passed: 300/300 sessions, 3 full runs in a real browser |
| **R20–R24, M5, gate S2** counter, bed edge, floor | Passed: 4,800/4,800 commands, 300/300 sessions by hand |
| **R30–R35, M6, gate S3** a block anywhere in the room, wheels that slip, floor markers | Passed: 6,735/6,735 commands, 300/300 sessions by hand |
| **R9** recorder and takeover | Passed: 600/600 |
| **R10** online demo | Prepared and tested in its container on this machine: 300/300 commands, 10 visitors at once. [Online](https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/) since 29 December 2026, with the trained planner since 30 December and in today's version since 31 December: 14/14 blocks fetched and 25/25 sentences read right there ([results](docs/results.md#the-live-demo)) |
| **Cameras above** (new, instead of the room search in the plan) | Done on 30 December 2026: a camera on the ceiling shows where the block is, and the robot drives straight there. Every gate passed again on new seeds ([why](docs/failures.md#h57-a-trip-for-nothing)) |
| **Faster driving, clear answers** (new, decided by Rishi on 30 December 2026) 0.8 instead of 0.5 m/s, 0.5 instead of 0.3 m/s with a block; says what was fetched already and what is left | Done and online since 31 December 2026: a fetch takes 60 s instead of 68 s. Every gate passed again on new seeds ([results](docs/results.md)) |
| **Gate T** (new) a difficult visitor: asks twice, clicks twice, does not wait, presses Reset on the way, drives by hand in between | Passed: 300/300 sessions ([why](docs/failures.md#h62-right-but-no-help)) |
| **J1** Plan Spec v3 | Approved on 26 December 2026: [the spec](src/house_fetch/planning/spec_v3/PLAN_SPEC_V3.md), 100 shared cases. Revision 3, approved on 27 December 2026, reads sentences more strictly ([H54](docs/failures.md#h54-words-nobody-looked-at)) |
| **K2–K4** the planner service that reads with rules | Released on 27 December 2026 as `planner-v3.0.0` in `Robot_Brain_project` |
| **J2** the joint test with that release | Passed in Stage 1 and in Stage 3: 100/100 shared cases, 1,200/1,200 fetches, 144/144 refusals each ([results](docs/results.md#the-joint-test-with-the-planner-j2)) |
| **K5–K9** the trained planner: a model with 551 million parameters reads the sentences | Released on 30 December 2026 as `planner-v3.1.0` in `Robot_Brain_project`, after it had passed its release checks in the fifth training round. What it is less than 90% sure of, the rules read |
| **J3** the joint test with the trained planner | Passed in the second run: 100/100 shared cases, 1,200/1,200 fetches, 144/144 refusals ([results](docs/results.md#the-joint-test-with-the-trained-planner-j3)). The first run had 2 failures ([H56](docs/failures.md#h56-read-right-but-not-sure-enough)). Passed once more with the cameras above, in Stage 3 |
| **Tags** `house-stage1`, `-stage2`, `-stage3` | Added on 27 December 2026 |

## What comes next

Nothing is open: every task of the plan is done, and its newest version is online.

## Not in this plan

"Bring the red block" without naming a room, moving obstacles, learned skills, Isaac Lab, a real robot. Each needs its own decision.
