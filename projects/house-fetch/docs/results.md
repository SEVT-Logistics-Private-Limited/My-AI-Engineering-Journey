# Results

Every release gate as measured, on the seeds the plan sets aside for it. A run counts only if everything about it is right: the result, every limit, every touch. The files the tables come from are in [`gates/`](gates/).

- **Rule:** one failure stops a gate. It starts again from zero, on new seeds, once the cause is found and fixed.
- **Six gate runs failed first.** The tables show the reruns on new seeds. Everything else in [failures.md](failures.md) was found on practice seeds, in studies of the worst case or by reading the code.

  | Gate | Commit | Seeds from | Failures | Causes |
  |---|---|---|---|---|
  | M, Stage 3 | `b15f77c` | 135000 | 5 sessions before it was stopped | [H23](failures.md#h23-no-room-to-turn), [H24](failures.md#h24-setting-off-without-knowing-where-it-is) |
  | M, Stage 1 | `1d12b65` | 151000 | 1 in 210 | [H45](failures.md#h45-the-upper-arm-on-a-block) |
  | S3 | `1d12b65` | 183000, 211000 | 1 in 4,962 | [H46](failures.md#h46-lining-up-beside-the-bed-with-the-hand-far-out) |
  | R9 | `ef9bcb2` | 142000, 143000 | 1 in 589 | [H48](failures.md#h48-wall-ahead-was-not-enough) |
  | Web demo | `9daa2e5` | 145000 | 9 of 10 visitors cut off | the test's own mistake: [H52](failures.md#h52-visitors-that-never-pinged) |
  | J3 | `9ed4dec` | 113000 | 2 in 1,444 | the planner's: [H56](failures.md#h56-read-right-but-not-sure-enough) |

- **Everything ran again on 30 December 2026,** on new seeds, after the robot got its cameras on the ceilings ([H57](failures.md#h57-a-trip-for-nothing)). The tables show that pass, on commit `7ad9a36`. After it only pages, one caption and one comment changed, and with that (`e443a94`) the web demo ran. Only the joint test J2 and the first pass of J3 are from the robot without the cameras.
- **Stages 1, 2 and 3 had passed before.** All 19,944 runs were right on each of five earlier commits, on seeds of their own: `694598a`, `52cee02`, `ef9bcb2`, `877e6c7` and `460df3a`.
- **Where:** on GitHub's machines, the longer gates split into shares that run side by side. `scripts/merge_gate.py` puts the shares together and refuses if one is missing, doubled or from another version.
- **What 0 failures in 300 says:** with 95% confidence fewer than 1 run in 100 fails. 0 in 3,000: fewer than 1 in 1,000.
- **Simulation only.** Nothing here was measured on a real robot. Only in the joint tests (J2, J3) did a planner service read the sentences; everywhere else the robot's own copy of the rules did.

## Summary

| What | Passed |
|---|---|
| Gate S1: one table in each room, every step on its own and full commands | **9,444/9,444** |
| Gate S2: also the counter, the bed and the floor | **4,800/4,800** |
| Gate S3: a block anywhere in the room, with wheels that slip | **6,735/6,735** |
| Gate M: three scripted people at the controls, 300 sessions in each stage | **900/900** |
| Gate R9: recordings that replay exactly, and takeovers | **600/600** |
| Web demo: 10 visitors at once | **300/300** |
| Joint test with the planner that reads with rules, in Stage 1 and again in Stage 3 | **2,888/2,888** |
| Joint test with the trained planner, in Stage 1 and again in Stage 3 | **2,888/2,888** |

## Stage 1: one table in each room

`python scripts/verify_house.py --stage 1 --first 400000 --first-mixed 410000 --stop` · commit `7ad9a36` · [data](gates/s1.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| A drive to KITCHEN | 300/300 | 400000–400299 | stops 1.7 mm off (most 1.7), 0.2° off (most 0.2), 25 s (most 25) |
| A drive to BEDROOM 1 | 300/300 | 400300–400599 | stops 1.5 mm off (most 1.5), 0.2° off (most 0.2), 38 s (most 38) |
| A drive to BEDROOM 2 | 300/300 | 400600–400899 | stops 0.8 mm off (most 0.8), 0.2° off (most 0.2), 46 s (most 46) |
| A drive, 80 cm doors | 300/300 | 400900–401199 | stops 1.3 mm off (most 1.6), 0.2° off (most 0.2), 36 s (most 46) |
| B find on kitchen low table | 300/300 | 401200–401499 | off by 0.2 mm (most 0.6) |
| B find on bedside 1 | 300/300 | 401500–401799 | off by 0.2 mm (most 0.8) |
| B find on study table | 300/300 | 401800–402099 | off by 0.1 mm (most 0.3) |
| B empty surface | 300/300 | 402100–402399 |  |
| C pick on kitchen low table | 300/300 | 402400–402699 | lifted 100 mm (most 100) |
| C pick on bedside 1 | 300/300 | 402700–402999 | lifted 100 mm (most 100) |
| C pick on study table | 300/300 | 403000–403299 | lifted 100 mm (most 100) |
| D carry from kitchen low table | 300/300 | 403300–403599 | slips 0.2 mm (most 0.3) |
| D carry from bedside 1 | 300/300 | 403600–403899 | slips 0.2 mm (most 0.2) |
| D carry from study table | 300/300 | 403900–404199 | slips 0.6 mm (most 0.7) |
| E place on slot 1 | 300/300 | 404200–404499 | 0.4 mm from the middle of the slot (most 1.1) |
| E place on slot 2 | 300/300 | 404500–404799 | 0.3 mm from the middle of the slot (most 1.1) |
| E place on slot 3 | 300/300 | 404800–405099 | 0.4 mm from the middle of the slot (most 1.0) |
| Full command, kitchen low table | 300/300 | 405100–405399 | 0.2 mm from the middle of the slot (most 0.5), 53 s (most 55) |
| Full command, bedside 1 | 300/300 | 405400–405699 | 0.2 mm from the middle of the slot (most 0.5), 71 s (most 73) |
| Full command, study table | 300/300 | 405700–405999 | 1.4 mm from the middle of the slot (most 1.8), 80 s (most 82) |
| Block missing or other colour | 300/300 | 406000–406299 |  |
| Refusals | 144/144 | 406300–406443 |  |
| Mixed in a row | 3,000/3,000 | 410000–410499 | 1.1 mm from the middle of the slot (most 1.9), 75 s (most 81) |

## Stage 2: counter, bed edge and floor

The test tells the robot which surface is in use.

`python scripts/verify_house.py --stage 2 --first 420000 --first-mixed 430000 --stop` · commit `7ad9a36` · [data](gates/s2.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Full command, counter south | 300/300 | 420000–420299 | 3.9 mm from the middle of the slot (most 4.4), 55 s (most 58) |
| Full command, bed 1 | 300/300 | 420300–420599 | 0.2 mm from the middle of the slot (most 0.4), 64 s (most 69) |
| Full command, floor pick | 300/300 | 420600–420899 | 0.2 mm from the middle of the slot (most 0.8), 70 s (most 72) |
| Full command, kitchen low table | 300/300 | 420900–421199 | 0.2 mm from the middle of the slot (most 0.6), 53 s (most 55) |
| Full command, bedside 1 | 300/300 | 421200–421499 | 0.2 mm from the middle of the slot (most 0.5), 70 s (most 73) |
| Full command, study table | 300/300 | 421500–421799 | 1.4 mm from the middle of the slot (most 1.9), 80 s (most 82) |
| Mixed over six surfaces | 3,000/3,000 | 430000–430499 | 1.8 mm from the middle of the slot (most 4.2), 71 s (most 81) |

## Stage 3: a block anywhere in the room, with wheels that slip

The block may lie on any surface of the room, and the robot is told only the room. A camera on the ceiling shows where the block is, and a run counts only if the robot drove to that surface and no other. If the block is not in the room, it must say so without moving. The wheels are 2% off, and the robot plans only with its own estimate.

`python scripts/verify_house.py --stage 3 --first 440000 --first-mixed 450000 --stop` · commit `7ad9a36` · [data](gates/s3.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Position at every surface | 300/300 | 440000–440099 | stops 3.5 mm off (most 6.4), 0.3° off (most 0.7), position estimate at worst 47.6 mm off (most 73.8), 55 s (most 72) |
| Block on kitchen low table | 300/300 | 440100–440399 | 4.3 mm from the middle of the slot (most 12.3), position estimate at worst 36.7 mm off (most 50.1), 56 s (most 58) |
| Block on counter south | 300/300 | 440400–440699 | 5.2 mm from the middle of the slot (most 15.9), position estimate at worst 36.1 mm off (most 50.4), 57 s (most 60) |
| Block on bedside 1 | 300/300 | 440700–440999 | 4.4 mm from the middle of the slot (most 16.6), position estimate at worst 58.9 mm off (most 127.2), 73 s (most 75) |
| Block on bed 1 | 300/300 | 441000–441299 | 4.1 mm from the middle of the slot (most 13.8), position estimate at worst 59.2 mm off (most 148.1), 67 s (most 72) |
| Block on study table | 300/300 | 441300–441599 | 4.3 mm from the middle of the slot (most 13.1), position estimate at worst 53.9 mm off (most 70.5), 81 s (most 84) |
| Block on floor pick | 300/300 | 441600–441899 | 4.1 mm from the middle of the slot (most 15.0), position estimate at worst 53.9 mm off (most 67.4), 72 s (most 77) |
| Room with no block | 300/300 | 441900–442199 |  |
| Room with another colour | 300/300 | 442200–442499 |  |
| Straight to the block, 15 places in the kitchen | 345/345 | 442500–442844 | 5.0 mm from the middle of the slot (most 15.0), position estimate at worst 36.1 mm off (most 52.5), 57 s (most 61) |
| Straight to the block, 15 places in bedroom 1 | 345/345 | 442845–443189 | 4.3 mm from the middle of the slot (most 13.1), position estimate at worst 58.8 mm off (most 144.0), 70 s (most 75) |
| Straight to the block, 15 places in bedroom 2 | 345/345 | 443190–443534 | 4.4 mm from the middle of the slot (most 14.0), position estimate at worst 53.2 mm off (most 70.7), 79 s (most 84) |
| Mixed: everything | 3,000/3,000 | 450000–450499 | 5.6 mm from the middle of the slot (most 15.1), 74 s (most 84) |

**The 15 places in each room:** corners, edges and middle of both surfaces, 23 fetches from each place, 1,035 in all.

**Before and now:** the same 240 blocks (practice seeds 45000–45239), first with the robot that looked at one surface after the other, then with the cameras above. All 480 came home.

| Block on | Before | Now |
|---|---|---|
| Low table, kitchen | 58 s | 56 s |
| Counter, kitchen | 82 s | 57 s |
| Bed, bedroom 1 | 78 s | 68 s |
| Bedside table, bedroom 1 | 103 s | 73 s |
| Floor, bedroom 2 | 75 s | 72 s |
| Study table, bedroom 2 | 100 s | 81 s |
| All, on average (most) | 83 s (107) | 68 s (83) |

## Driving by hand

Three scripted people use the same controls as the page: a careful one fetches a block, a wandering one presses anything, an abusive one tries what is not allowed. After each session a typed command must work. A referee measures every limit from the simulator on every 20 ms step.

**Stage 1 surfaces**

`python scripts/manual_gate.py --stage 1 --first 460000 --stop` · commit `7ad9a36` · [data](gates/m_stage1.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Careful person | 100/100 | 460002–460299 | 142 s at the controls (most 170), never closer than 23 mm |
| Wandering person | 100/100 | 460000–460299 | 141 s at the controls (most 179), never closer than 21 mm |
| Abusive person | 100/100 | 460001–460299 | 67 s at the controls (most 82), never closer than 23 mm, 800 forbidden requests, all refused |

**All surfaces**

`python scripts/manual_gate.py --stage 2 --first 461000 --stop` · commit `7ad9a36` · [data](gates/m_stage2.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Careful person | 100/100 | 461001–461299 | 136 s at the controls (most 166), never closer than 22 mm |
| Wandering person | 100/100 | 461002–461299 | 138 s at the controls (most 181), never closer than 22 mm |
| Abusive person | 100/100 | 461000–461299 | 67 s at the controls (most 81), never closer than 21 mm, 800 forbidden requests, all refused |

**All surfaces, wheels that slip**

`python scripts/manual_gate.py --stage 3 --first 462000 --stop` · commit `7ad9a36` · [data](gates/m_stage3.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Careful person | 100/100 | 462000–462299 | 143 s at the controls (most 171), never closer than 32 mm |
| Wandering person | 100/100 | 462001–462299 | 141 s at the controls (most 178), never closer than 25 mm |
| Abusive person | 100/100 | 462002–462299 | 65 s at the controls (most 82), never closer than 29 mm, 800 forbidden requests, all refused |

**In a real browser:** three full runs of `scripts/browser_drive_check.cjs` on a laptop, a phone and with a gamepad: 270 of 270 checks passed (on `e443a94`).

## Recording and takeover

`python scripts/record_gate.py --first 464000 --stop` · commit `7ad9a36` · [data](gates/recorder.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Recorded = unrecorded, replays exactly | 300/300 | 464000–464299 | 1361 frames (most 1990) |
| Takeover: slips away | 60/60 | 465000–465059 | 68 s at the controls (most 88), 3913 frames (most 4619), never closer than 13 mm |
| Takeover: pulled out | 60/60 | 465060–465119 | 66 s at the controls (most 81), 3895 frames (most 4564), never closer than 29 mm |
| Takeover: pushed off | 60/60 | 465120–465179 | 46 s at the controls (most 49), 4865 frames (most 5457), never closer than 53 mm |
| Takeover: out of time | 60/60 | 465180–465239 | 54 s at the controls (most 90), 3366 frames (most 4059), never closer than 34 mm |
| Takeover: covered lens | 60/60 | 465240–465299 | 73 s at the controls (most 105), 3657 frames (most 4480), never closer than 28 mm |

By hand the robot keeps 23 mm from walls and furniture. A takeover can begin where the robot had parked itself beside a bed, 2 cm away give or take its position error; from there a person can only take it further away.

## The web demo

Ten visitors at once against the container from `deploy/`, limited to what it would get on Azure: 4 processors and 8 GB. All ten robots together used 2.1 processors on average (95% of the time under 3.2) and at most 3.8 GB, on our machine. Every command is judged from what the visitor's page receives.

`python scripts/demo_gate.py --url http://127.0.0.1:8020 --commands 300 --pages 10 --first 148000` · commit `e443a94` · [data](gates/demo.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Refused | 23/23 | 148000–148000 | 0 s (most 0) |
| Another colour | 27/27 | 148000–148000 | 0 s (most 0) |
| Fetched | 250/250 | 148000–148000 | 66 s (most 84) |

## The live demo

Short checks that the live app does what the container did, not new gates. They ran against https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/ (4 processors, 8 GB, Stage 3).

**With the cameras above, 30 December 2026** (image `v2`, commit `fa51c95`). Two visitors sent the commands of `scripts/demo_gate.py --pages 2 --commands 12 --first 148500`, a third one the seven sentences from below, and a fourth one asked for every room twice.

| Test | Result |
|---|---|
| Fetched | 12/12, 65 s on average (most 81) in the 9 that the script timed |
| The same room again, now empty | 3/3: said so at once and named the rooms that still have a block, without moving |
| Requests it must refuse | 8/8, each with the right reason |
| Read by the trained planner on Azure | 25/25, in 438 to 998 ms |
| The kitchen's block fetched in a real browser, laptop and phone size, then asked again | 2/2, no error on the page |

**Without them, 30 December 2026** (commit `f9cbb09`, the first test with the trained planner). Two visitors sent the commands of `scripts/demo_gate.py --pages 2 --commands 12 --first 147000`, a third one seven more sentences.

| Test | Result |
|---|---|
| Fetched | 9/9, 83 s on average (most 105) |
| Another colour in the room | 3/3, 64 s on average (most 75) |
| The two sentences that failed the first J3 ([H56](failures.md#h56-read-right-but-not-sure-enough)) | 2/2 read right |
| Requests it must refuse, such as "make me a cup of tea" | 5/5, each with the right reason |
| Read by the trained planner on Azure, not by the robot's own rules | 19/19 |
| Its answer | 380 to 685 ms |

**Without them and with the robot's own rules, 29 December 2026** (commit `f9cbb09`), with 2 visitors sending commands and up to 3 more pages open:

`python scripts/demo_gate.py --url https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io --pages 2 --commands 12 --first 146001`

| Test | Result |
|---|---|
| Refused | 3/3 |
| Fetched | 9/9, 74 s on average (most 105) |
| The same command typed in a real browser, laptop and phone size | 2/2, no error on the page |
| Page opened until the robot is ready, app already running | 7 to 8 s in the test browsers, 2.5 s without drawing |
| Positions sent while the robot moves | 24.5 per second, 99% of them within 68 ms of the last |
| Driving by keyboard: key pressed until the robot is seen moving | 351 to 437 ms (6 keys), of which about 240 ms is the way to the server and back from the test machine |

Not measured: the wait when the app has to start first, and ten visitors at once on Azure itself.

## The joint test with the planner (J2)

The released planner `planner-v3.0.0` of `Robot_Brain_project`, started from a fresh copy of commit `fd579bb`, turns sentences into plans over HTTP; the robot carries them out. The sentences are made from the release's commit, so nobody could tune on them. A fetch counts only if the plan came from the service and the right block lies on the table in the hall. The plan asks for J2 after Stage 1 and once more on the final robot, Stage 3.

`python scripts/planner_gate.py --url <address> --key fd579bb… --stage <1 or 3> --first <seed>` · commit `c413284` · data: [Stage 1](gates/j2_stage1.json), [Stage 3](gates/j2_stage3.json)

| Test | Stage 1 (seeds from 111000) | Stage 3 (seeds from 153000) |
|---|---|---|
| Shared cases over HTTP | 100/100 | 100/100 |
| Fetches, new sentences | 1,200/1,200 | 1,200/1,200 |
| Refusals, new sentences | 144/144 | 144/144 |
| Planner's answer to a fetch, on average (most) | 3 ms (8) | 4 ms (21) |
| Block from the middle of the slot, on average (most) | 0.6 mm (1.8) | 4.4 mm (14.7) |
| One fetch, on average (most) | 71 s (92) | 82 s (107) |

**Before it, on other seeds:** a rehearsal with the reference planner ([1,407/1,407](gates/j2.json)) and a night of practice with the new service ([Stage 1](gates/j2_practice_stage1.json), [Stage 3](gates/j2_practice_stage3.json): 2,888/2,888).

## The joint test with the trained planner (J3)

The same test against release 2 of the planner, `planner-v3.1.0`: a model with 551 million parameters, trained for this robot, reads the sentences. What it is less than 90% sure of, the rules read. It ran in Stage 1, and once more in Stage 3 after the robot got its cameras on the ceilings. The sentences are new each time: made from the planner's commit (`047ffaa`; after it only its pages changed), then, as the planner was the same, from the commit of the new robot (`7ad9a36`).

`python scripts/planner_gate.py --test J3 --url <address> --key 047ffaa… --first 155000` · commit `77cb42c` (started on `d7123f5`; only pages changed in between) · [data](gates/j3.json)

`python scripts/planner_gate.py --test J3 --stage 3 --url <address> --key 7ad9a36… --first 470000` · commit `7ad9a36` · [data](gates/j3_stage3.json)

| Test | Stage 1 (seeds from 155000) | Stage 3, with the cameras above (seeds from 470000) |
|---|---|---|
| Shared cases over HTTP | 100/100 | 100/100 |
| Fetches, new sentences | 1,200/1,200 | 1,200/1,200 |
| Refusals, new sentences | 144/144 | 144/144 |
| Planner's answer to a fetch, on average (most) | 311 ms (1,036) | 337 ms (1,073) |
| Block from the middle of the slot, on average (most) | 0.6 mm (2.0) | 4.4 mm (15.0) |
| One fetch, on average (most) | 71 s (92) | 68 s (84) |
| Sentences the rules read, because the model was not sure enough | 1 of 1,444 | 3 of 1,444 |

- **The first run failed:** 2 of 1,444 (planner `c420a9a`, seeds from 113000). The model alone had to be sure, and refused two good sentences ([H56](failures.md#h56-read-right-but-not-sure-enough)). The rules now read such sentences.
- **Where:** planner and simulator side by side on one computer, the planner with 2 processor cores.

## Studies

Not gates: they show what comes next.

### Other objects (R34)

Three objects of the YCB set as plain shapes with the set's sizes and weights, 20 runs on each of two tables, seeds from 30000: `python scripts/study_objects.py`.

| Object | Table | Found by today's finder | Outlined by depth | Lifted | Folded for driving | Put back |
|---|---|---|---|---|---|---|
| Foam brick, 5 cm wide | 30 cm high | 0/20 | 20/20 | 20/20 | 20/20 | 20/20 |
| | 75 cm high | 0/20 | 20/20 | 14/20 | 14/20 | 14/20 |
| Tomato soup can | 30 cm high | 0/20 | 20/20 | 20/20 | 20/20 | 0/20 |
| | 75 cm high | 0/20 | 20/20 | 0/20 | 0/20 | 0/20 |
| Tennis ball | 30 cm high | 0/20 | 20/20 | 17/20 | 9/20 | 9/20 |
| | 75 cm high | 0/20 | 20/20 | 20/20 | 20/20 | 0/20 |

- **Finding:** the finder looks for the three block colours, so it sees none of these. Everything that rises above the table can be outlined from the depth picture: 120 of 120.
- **Brick:** works where the arm reaches. The 6 misses on the high table are out of reach, because the brick is gripped higher than a block.
- **Can:** heavy (349 g). It slides in the fingers, and on the high table the tilted hand hits it first. It needs a firmer grip and an approach of its own.
- **Ball:** it slips out while the arm folds, and rolls away when it is let go. It needs softer or curved fingers, or a bowl to put it in.
- **Any release** needs new object names in the plan spec, so it starts there.

### A soft mattress (R21)

The bed is firm in the gates. Here the block lies on a mattress that gives way, 20 runs each, seeds from 31000: `python scripts/study_soft_bed.py`.

| Block sinks | Fetched |
|---|---|
| 0.1 mm (as in the gates) | 20/20 |
| 2 mm | 20/20 |
| 5 mm | 20/20 |
| 10 mm | 0/20: stopped safely, "three looks at the block do not agree" |

A bed softer than 5 mm needs a finder that measures the surface's height instead of taking it from the house plan.
