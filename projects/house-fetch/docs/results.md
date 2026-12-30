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

- **Stages 1, 2 and 3 had passed before.** All 19,944 runs were right on each of four earlier commits, on seeds of their own: `694598a`, `52cee02`, `ef9bcb2` and `877e6c7`. Practice runs, studies and failed gates then found more to fix ([H38](failures.md) to H52), so everything was repeated on the final code with fresh seeds. The tables show that last pass.
- **Four commits.** The stage gates ran on `460df3a`. After it only `manual.py` changed ([H51](failures.md#h51-a-twisted-hand-that-could-not-fold)), which they never load, so only the runs by hand and the takeovers were repeated, on `9daa2e5`. The web demo ran on `56194ff`, where only its own test script is different. The joint test ran on `c413284`: since `56194ff` only the reading of sentences and the link to the planner changed.
- **Where:** on GitHub's machines, the longer gates split into shares that run side by side. `scripts/merge_gate.py` puts the shares together and refuses if one is missing, doubled or from another version.
- **What 0 failures in 300 says:** with 95% confidence fewer than 1 run in 100 fails. 0 in 3,000: fewer than 1 in 1,000.
- **Simulation only.** Nothing here was measured on a real robot. Only in the joint tests (J2, J3) did a planner service read the sentences; everywhere else the robot's own copy of the rules did.

## Summary

| What | Passed |
|---|---|
| Gate S1: one table in each room, every step on its own and full commands | **9,444/9,444** |
| Gate S2: also the counter, the bed and the floor | **4,800/4,800** |
| Gate S3: search the room, with wheels that slip | **5,700/5,700** |
| Gate M: three scripted people at the controls, 300 sessions in each stage | **900/900** |
| Gate R9: recordings that replay exactly, and takeovers | **600/600** |
| Web demo: 10 visitors at once | **300/300** |
| Joint test with the planner that reads with rules, in Stage 1 and again in Stage 3 | **2,888/2,888** |
| Joint test with the trained planner | **1,444/1,444** |

## Stage 1: one table in each room

`python scripts/verify_house.py --stage 1 --first 280000 --first-mixed 290000 --stop` · commit `460df3a` · [data](gates/s1.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| A drive to KITCHEN | 300/300 | 280000–280299 | stops 1.7 mm off (most 1.7), 0.2° off (most 0.2), 25 s (most 25) |
| A drive to BEDROOM 1 | 300/300 | 280300–280599 | stops 1.5 mm off (most 1.5), 0.2° off (most 0.2), 38 s (most 38) |
| A drive to BEDROOM 2 | 300/300 | 280600–280899 | stops 0.8 mm off (most 0.8), 0.2° off (most 0.2), 46 s (most 46) |
| A drive, 80 cm doors | 300/300 | 280900–281199 | stops 1.3 mm off (most 1.6), 0.2° off (most 0.2), 36 s (most 46) |
| B find on kitchen low table | 300/300 | 281200–281499 | off by 0.2 mm (most 0.6) |
| B find on bedside 1 | 300/300 | 281500–281799 | off by 0.2 mm (most 0.6) |
| B find on study table | 300/300 | 281800–282099 | off by 0.1 mm (most 0.4) |
| B empty surface | 300/300 | 282100–282399 |  |
| C pick on kitchen low table | 300/300 | 282400–282699 | lifted 100 mm (most 100) |
| C pick on bedside 1 | 300/300 | 282700–282999 | lifted 100 mm (most 100) |
| C pick on study table | 300/300 | 283000–283299 | lifted 100 mm (most 100) |
| D carry from kitchen low table | 300/300 | 283300–283599 | slips 0.2 mm (most 0.3) |
| D carry from bedside 1 | 300/300 | 283600–283899 | slips 0.2 mm (most 0.2) |
| D carry from study table | 300/300 | 283900–284199 | slips 0.6 mm (most 0.7) |
| E place on slot 1 | 300/300 | 284200–284499 | 0.4 mm from the middle of the slot (most 1.1) |
| E place on slot 2 | 300/300 | 284500–284799 | 0.3 mm from the middle of the slot (most 0.9) |
| E place on slot 3 | 300/300 | 284800–285099 | 0.4 mm from the middle of the slot (most 1.3) |
| Full command, kitchen low table | 300/300 | 285100–285399 | 0.2 mm from the middle of the slot (most 0.6), 55 s (most 59) |
| Full command, bedside 1 | 300/300 | 285400–285699 | 0.2 mm from the middle of the slot (most 0.5), 71 s (most 73) |
| Full command, study table | 300/300 | 285700–285999 | 1.4 mm from the middle of the slot (most 1.8), 87 s (most 92) |
| Block missing or other colour | 300/300 | 286000–286299 | 44 s (most 64) |
| Refusals | 144/144 | 286300–286443 |  |
| Mixed in a row | 3,000/3,000 | 290000–290499 | 1.1 mm from the middle of the slot (most 1.9), 80 s (most 92) |

## Stage 2: counter, bed edge and floor

The test tells the robot which surface is in use.

`python scripts/verify_house.py --stage 2 --first 287000 --first-mixed 291000 --stop` · commit `460df3a` · [data](gates/s2.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Full command, counter south | 300/300 | 287000–287299 | 3.9 mm from the middle of the slot (most 4.3), 61 s (most 66) |
| Full command, bed 1 | 300/300 | 287300–287599 | 0.2 mm from the middle of the slot (most 0.4), 75 s (most 83) |
| Full command, floor pick | 300/300 | 287600–287899 | 0.2 mm from the middle of the slot (most 0.7), 73 s (most 76) |
| Full command, kitchen low table | 300/300 | 287900–288199 | 0.2 mm from the middle of the slot (most 0.9), 56 s (most 59) |
| Full command, bedside 1 | 300/300 | 288200–288499 | 0.2 mm from the middle of the slot (most 0.4), 71 s (most 73) |
| Full command, study table | 300/300 | 288500–288799 | 1.4 mm from the middle of the slot (most 1.7), 86 s (most 92) |
| Mixed over six surfaces | 3,000/3,000 | 291000–291499 | 1.8 mm from the middle of the slot (most 4.0), 77 s (most 92) |

## Stage 3: search the room, with wheels that slip

The block may lie on any surface of the room. The wheels are 2% off, and the robot plans only with its own estimate.

`python scripts/verify_house.py --stage 3 --first 292000 --first-mixed 295000 --stop` · commit `460df3a` · [data](gates/s3.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Position at every surface | 300/300 | 292000–292099 | stops 3.9 mm off (most 8.3), 0.3° off (most 0.8), position estimate at worst 48.6 mm off (most 129.2), 56 s (most 73) |
| Search, block on kitchen low table | 300/300 | 292100–292399 | 4.0 mm from the middle of the slot (most 13.2), position estimate at worst 36.2 mm off (most 49.3), 58 s (most 62) |
| Search, block on counter south | 300/300 | 292400–292699 | 5.6 mm from the middle of the slot (most 16.5), position estimate at worst 35.9 mm off (most 49.4), 81 s (most 85) |
| Search, block on bedside 1 | 300/300 | 292700–292999 | 4.2 mm from the middle of the slot (most 13.4), position estimate at worst 60.3 mm off (most 150.5), 103 s (most 107) |
| Search, block on bed 1 | 300/300 | 293000–293299 | 4.1 mm from the middle of the slot (most 13.4), position estimate at worst 59.4 mm off (most 148.9), 77 s (most 87) |
| Search, block on study table | 300/300 | 293300–293599 | 4.5 mm from the middle of the slot (most 13.0), position estimate at worst 53.6 mm off (most 71.5), 99 s (most 106) |
| Search, block on floor pick | 300/300 | 293600–293899 | 4.3 mm from the middle of the slot (most 15.1), position estimate at worst 53.4 mm off (most 69.3), 75 s (most 78) |
| Room with no block | 300/300 | 293900–294199 | position estimate at worst 50.2 mm off (most 141.7), 67 s (most 73) |
| Room with another colour | 300/300 | 294200–294499 | position estimate at worst 49.3 mm off (most 144.0), 66 s (most 78) |
| Mixed: everything | 3,000/3,000 | 295000–295499 | 5.5 mm from the middle of the slot (most 16.4), 92 s (most 107) |

## Driving by hand

Three scripted people use the same controls as the page: a careful one fetches a block, a wandering one presses anything, an abusive one tries what is not allowed. After each session a typed command must work. A referee measures every limit from the simulator on every 20 ms step.

**Stage 1 surfaces**

`python scripts/manual_gate.py --stage 1 --first 330000 --stop` · commit `9daa2e5` · [data](gates/m_stage1.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Careful person | 100/100 | 330000–330299 | 146 s at the controls (most 176), never closer than 23 mm |
| Wandering person | 100/100 | 330001–330299 | 145 s at the controls (most 190), never closer than 22 mm |
| Abusive person | 100/100 | 330002–330299 | 70 s at the controls (most 92), never closer than 23 mm, 800 forbidden requests, all refused |

**All surfaces**

`python scripts/manual_gate.py --stage 2 --first 331000 --stop` · commit `9daa2e5` · [data](gates/m_stage2.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Careful person | 100/100 | 331002–331299 | 141 s at the controls (most 173), never closer than 23 mm |
| Wandering person | 100/100 | 331000–331299 | 142 s at the controls (most 189), never closer than 21 mm |
| Abusive person | 100/100 | 331001–331299 | 69 s at the controls (most 91), never closer than 22 mm, 800 forbidden requests, all refused |

**All surfaces, wheels that slip**

`python scripts/manual_gate.py --stage 3 --first 332000 --stop` · commit `9daa2e5` · [data](gates/m_stage3.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Careful person | 100/100 | 332001–332299 | 158 s at the controls (most 211), never closer than 26 mm |
| Wandering person | 100/100 | 332002–332299 | 156 s at the controls (most 200), never closer than 28 mm |
| Abusive person | 100/100 | 332000–332299 | 80 s at the controls (most 106), never closer than 29 mm, 800 forbidden requests, all refused |

**In a real browser:** three full runs of `scripts/browser_drive_check.cjs` on a laptop, a phone and with a gamepad: 270 of 270 checks passed (on `460df3a`).

## Recording and takeover

`python scripts/record_gate.py --first 334000 --stop` · commit `9daa2e5` · [data](gates/recorder.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Recorded = unrecorded, replays exactly | 300/300 | 334000–334299 | 1706 frames (most 2544) |
| Takeover: slips away | 60/60 | 335000–335059 | 72 s at the controls (most 100), 4714 frames (most 5672), never closer than 13 mm |
| Takeover: pulled out | 60/60 | 335060–335119 | 68 s at the controls (most 87), 4646 frames (most 5495), never closer than 28 mm |
| Takeover: pushed off | 60/60 | 335120–335179 | 45 s at the controls (most 49), 5601 frames (most 6701), never closer than 55 mm |
| Takeover: out of time | 60/60 | 335180–335239 | 63 s at the controls (most 93), 3877 frames (most 4862), never closer than 31 mm |
| Takeover: covered lens | 60/60 | 335240–335299 | 71 s at the controls (most 95), 3983 frames (most 5193), never closer than 29 mm |

By hand the robot keeps 23 mm from walls and furniture. A takeover can begin where the robot had parked itself beside a bed, 2 cm away give or take its position error; from there a person can only take it further away.

## The web demo

Ten visitors at once against the container from `deploy/`, limited to what it would get on Azure: 4 processors and 8 GB. All ten robots together used 1.6 processors on average (95% of the time under 2.4) and at most 3.4 GB, on our machine. Every command is judged from what the visitor's page receives.

`python scripts/demo_gate.py --url http://127.0.0.1:8020 --commands 300 --pages 10 --first 146000` · commit `56194ff` · [data](gates/demo.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Refused | 31/31 | 146000–146000 | 0 s (most 0) |
| Another colour | 21/21 | 146000–146000 | 65 s (most 76) |
| Fetched | 248/248 | 146000–146000 | 80 s (most 107) |

## The live demo

Short checks that the live app does what the container did, not new gates. They ran against https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/ (4 processors, 8 GB, Stage 3, commit `f9cbb09`: the robot without the cameras above).

**With the trained planner, 30 December 2026.** Two visitors sent the commands of `scripts/demo_gate.py --pages 2 --commands 12 --first 147000`, a third one seven more sentences.

| Test | Result |
|---|---|
| Fetched | 9/9, 83 s on average (most 105) |
| Another colour in the room | 3/3, 64 s on average (most 75) |
| The two sentences that failed the first J3 ([H56](failures.md#h56-read-right-but-not-sure-enough)) | 2/2 read right |
| Requests it must refuse, such as "make me a cup of tea" | 5/5, each with the right reason |
| Read by the trained planner on Azure, not by the robot's own rules | 19/19 |
| Its answer | 380 to 685 ms |

**With the robot's own rules, 29 December 2026,** with 2 visitors sending commands and up to 3 more pages open:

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

The same test against release 2 of the planner: a model with 551 million parameters, trained for this robot, reads the sentences. What it is less than 90% sure of, the rules read. The sentences are new again, made from the commit of that release (`047ffaa`).

`python scripts/planner_gate.py --test J3 --url <address> --key 047ffaa… --first 155000` · commit `77cb42c` (started on `d7123f5`; only pages changed in between) · [data](gates/j3.json)

| Test | Stage 1 (seeds from 155000) |
|---|---|
| Shared cases over HTTP | 100/100 |
| Fetches, new sentences | 1,200/1,200 |
| Refusals, new sentences | 144/144 |
| Planner's answer to a fetch, on average (most) | 311 ms (1,036) |
| Block from the middle of the slot, on average (most) | 0.6 mm (2.0) |
| One fetch, on average (most) | 71 s (92) |
| Sentences the rules read, because the model was not sure enough | 1 of 1,444 |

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
