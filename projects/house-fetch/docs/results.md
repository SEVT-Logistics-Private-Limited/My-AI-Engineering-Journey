# Results

Every release gate as measured, on the seeds the plan sets aside for it. A run counts only if everything about it is right: the result, every limit, every touch. The files the tables come from are in [`gates/`](gates/).

- **Rule:** one failure stops a gate. It starts again from zero, on new seeds, once the cause is found and fixed.
- **Nine gate runs failed first.** The tables show the reruns on new seeds. Everything else in [failures.md](failures.md) was found on practice seeds, in studies of the worst case or by reading the code.

  | Gate | Commit | Seeds from | Failures | Causes |
  |---|---|---|---|---|
  | M, Stage 3 | `b15f77c` | 135000 | 5 sessions before it was stopped | [H23](failures.md#h23-no-room-to-turn), [H24](failures.md#h24-setting-off-without-knowing-where-it-is) |
  | M, Stage 1 | `1d12b65` | 151000 | 1 in 210 | [H45](failures.md#h45-the-upper-arm-on-a-block) |
  | S3 | `1d12b65` | 183000, 211000 | 1 in 4,962 | [H46](failures.md#h46-lining-up-beside-the-bed-with-the-hand-far-out) |
  | R9 | `ef9bcb2` | 142000, 143000 | 1 in 589 | [H48](failures.md#h48-wall-ahead-was-not-enough) |
  | Web demo | `9daa2e5` | 145000 | 9 of 10 visitors cut off | the test's own mistake: [H52](failures.md#h52-visitors-that-never-pinged) |
  | J3 | `9ed4dec` | 113000 | 2 in 1,444 | the planner's: [H56](failures.md#h56-read-right-but-not-sure-enough) |
  | S3, the faster robot | `3ca7652` | 540000, 550000 | 1 in 6,123 | [H60](failures.md#h60-no-place-to-stand-at-the-corner-of-the-bedside-table) |
  | R9, the faster robot | `3ca7652` | 564000, 565000 | 2 in 559 | the test's own mistake: [H61](failures.md#h61-a-person-who-did-not-think-of-driving-back) |
  | Driving in a real browser | `51cbdcb` | – | 1 in 270 checks | the test's own mistake: [H65](failures.md#h65-silence-taken-for-the-end-of-a-drive) |

- **Everything ran again on 30 December 2026,** on new seeds, after the robot learned to drive faster, 0.8 instead of 0.5 m/s and 0.5 instead of 0.3 m/s with a block, and to say clearly when there is nothing to fetch ([H62](failures.md#h62-right-but-no-help)). The tables show that pass, on commit `51cbdcb`. Only the joint test J2 and the first pass of J3 are from an earlier robot, without the cameras on the ceilings.
- **On that commit: 24,523 runs, 0 failures.** The three stages 20,979, by hand 900, recording and takeover 600, the difficult visitor 300, the joint test with the trained planner 1,444, the web demo 300.
- **Stages 1, 2 and 3 had passed before,** on each of seven earlier commits, on seeds of their own: all 19,944 runs on `694598a`, `52cee02`, `ef9bcb2`, `877e6c7` and `460df3a`, and all 20,979 on `7ad9a36`, the first with the cameras, and on `780f61e`, the first with the faster driving.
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
| Gate T: a difficult visitor at the page, 300 sessions | **300/300** |
| Web demo: 10 visitors at once | **300/300** |
| Joint test with the planner that reads with rules, in Stage 1 and again in Stage 3 | **2,888/2,888** |
| Joint test with the trained planner, in Stage 1 and again in Stage 3 | **2,888/2,888** |

## Stage 1: one table in each room

`python scripts/verify_house.py --stage 1 --first 700000 --first-mixed 710000 --stop` · commit `51cbdcb` · [data](gates/s1.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| A drive to KITCHEN | 300/300 | 700000–700299 | stops 1.6 mm off (most 1.6), 0.2° off (most 0.2), 23 s (most 24) |
| A drive to BEDROOM 1 | 300/300 | 700300–700599 | stops 1.1 mm off (most 1.1), 0.2° off (most 0.2), 30 s (most 31) |
| A drive to BEDROOM 2 | 300/300 | 700600–700899 | stops 0.8 mm off (most 0.8), 0.2° off (most 0.2), 40 s (most 40) |
| A drive, 80 cm doors | 300/300 | 700900–701199 | stops 1.1 mm off (most 1.6), 0.2° off (most 0.2), 31 s (most 40) |
| B find on kitchen low table | 300/300 | 701200–701499 | off by 0.2 mm (most 0.7) |
| B find on bedside 1 | 300/300 | 701500–701799 | off by 0.2 mm (most 0.7) |
| B find on study table | 300/300 | 701800–702099 | off by 0.1 mm (most 0.5) |
| B empty surface | 300/300 | 702100–702399 |  |
| C pick on kitchen low table | 300/300 | 702400–702699 | lifted 100 mm (most 100) |
| C pick on bedside 1 | 300/300 | 702700–702999 | lifted 100 mm (most 100) |
| C pick on study table | 300/300 | 703000–703299 | lifted 100 mm (most 100) |
| D carry from kitchen low table | 300/300 | 703300–703599 | slips 0.2 mm (most 0.3) |
| D carry from bedside 1 | 300/300 | 703600–703899 | slips 0.2 mm (most 0.2) |
| D carry from study table | 300/300 | 703900–704199 | slips 0.5 mm (most 0.6) |
| E place on slot 1 | 300/300 | 704200–704499 | 0.4 mm from the middle of the slot (most 1.3) |
| E place on slot 2 | 300/300 | 704500–704799 | 0.3 mm from the middle of the slot (most 1.0) |
| E place on slot 3 | 300/300 | 704800–705099 | 0.4 mm from the middle of the slot (most 1.1) |
| Full command, kitchen low table | 300/300 | 705100–705399 | 0.1 mm from the middle of the slot (most 0.6), 50 s (most 52) |
| Full command, bedside 1 | 300/300 | 705400–705699 | 0.2 mm from the middle of the slot (most 0.5), 59 s (most 61) |
| Full command, study table | 300/300 | 705700–705999 | 1.2 mm from the middle of the slot (most 1.6), 69 s (most 72) |
| Block missing or other colour | 300/300 | 706000–706299 |  |
| Refusals | 144/144 | 706300–706443 |  |
| Mixed in a row | 3,000/3,000 | 710000–710499 | 0.9 mm from the middle of the slot (most 1.6), 65 s (most 71) |

## Stage 2: counter, bed edge and floor

The test tells the robot which surface is in use.

`python scripts/verify_house.py --stage 2 --first 720000 --first-mixed 730000 --stop` · commit `51cbdcb` · [data](gates/s2.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Full command, counter south | 300/300 | 720000–720299 | 3.7 mm from the middle of the slot (most 4.1), 53 s (most 55) |
| Full command, bed 1 | 300/300 | 720300–720599 | 0.2 mm from the middle of the slot (most 0.6), 56 s (most 61) |
| Full command, floor pick | 300/300 | 720600–720899 | 0.2 mm from the middle of the slot (most 0.8), 63 s (most 65) |
| Full command, kitchen low table | 300/300 | 720900–721199 | 0.2 mm from the middle of the slot (most 0.8), 50 s (most 52) |
| Full command, bedside 1 | 300/300 | 721200–721499 | 0.2 mm from the middle of the slot (most 0.4), 59 s (most 62) |
| Full command, study table | 300/300 | 721500–721799 | 1.2 mm from the middle of the slot (most 1.6), 69 s (most 72) |
| Mixed over six surfaces | 3,000/3,000 | 730000–730499 | 1.9 mm from the middle of the slot (most 3.9), 63 s (most 71) |

## Stage 3: a block anywhere in the room, with wheels that slip

The block may lie on any surface of the room, and the robot is told only the room. A camera on the ceiling shows where the block is, and a run counts only if the robot drove to that surface and no other. If the block is not in the room, it must say so without moving. The wheels are 2% off, and the robot plans only with its own estimate.

`python scripts/verify_house.py --stage 3 --first 740000 --first-mixed 750000 --stop` · commit `51cbdcb` · [data](gates/s3.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Position at every surface | 300/300 | 740000–740099 | stops 3.3 mm off (most 6.6), 0.3° off (most 0.7), position estimate at worst 50.5 mm off (most 112.3), 49 s (most 65) |
| Block on kitchen low table | 300/300 | 740100–740399 | 4.1 mm from the middle of the slot (most 13.9), position estimate at worst 36.1 mm off (most 51.4), 52 s (most 54) |
| Block on counter south | 300/300 | 740400–740699 | 5.5 mm from the middle of the slot (most 15.7), position estimate at worst 36.1 mm off (most 52.1), 54 s (most 56) |
| Block on bedside 1 | 300/300 | 740700–740999 | 3.9 mm from the middle of the slot (most 10.3), position estimate at worst 60.5 mm off (most 142.8), 62 s (most 64) |
| Block on bed 1 | 300/300 | 741000–741299 | 3.9 mm from the middle of the slot (most 11.3), position estimate at worst 62.7 mm off (most 147.6), 59 s (most 63) |
| Block on study table | 300/300 | 741300–741599 | 4.0 mm from the middle of the slot (most 12.1), position estimate at worst 54.3 mm off (most 73.5), 70 s (most 73) |
| Block on floor pick | 300/300 | 741600–741899 | 4.2 mm from the middle of the slot (most 17.9), position estimate at worst 54.3 mm off (most 77.0), 64 s (most 67) |
| Room with no block | 300/300 | 741900–742199 |  |
| Room with another colour | 300/300 | 742200–742499 |  |
| Straight to the block, 15 places in the kitchen | 345/345 | 742500–742844 | 4.8 mm from the middle of the slot (most 15.4), position estimate at worst 36.1 mm off (most 48.7), 53 s (most 56) |
| Straight to the block, 15 places in bedroom 1 | 345/345 | 742845–743189 | 4.2 mm from the middle of the slot (most 12.6), position estimate at worst 60.4 mm off (most 146.3), 61 s (most 65) |
| Straight to the block, 15 places in bedroom 2 | 345/345 | 743190–743534 | 4.1 mm from the middle of the slot (most 14.9), position estimate at worst 54.4 mm off (most 75.8), 69 s (most 73) |
| Mixed: everything | 3,000/3,000 | 750000–750499 | 5.5 mm from the middle of the slot (most 13.7), 64 s (most 73) |

**The 15 places in each room:** corners, edges and middle of both surfaces, 23 fetches from each place, 1,035 in all.

**Before and now:** the same 240 blocks (practice seeds 45000–45239), with the robot that looked at one surface after the other, with the cameras above, and with the faster driving. All 720 came home.

| Block on | One surface after the other | With the cameras above | And faster: today |
|---|---|---|---|
| Low table, kitchen | 58 s | 56 s | 52 s |
| Counter, kitchen | 82 s | 57 s | 54 s |
| Bed, bedroom 1 | 78 s | 67 s | 59 s |
| Bedside table, bedroom 1 | 103 s | 73 s | 62 s |
| Floor, bedroom 2 | 74 s | 72 s | 64 s |
| Study table, bedroom 2 | 100 s | 81 s | 70 s |
| All, on average (most) | 83 s (107) | 68 s (83) | 60 s (72) |

## Driving by hand

Three scripted people use the same controls as the page: a careful one fetches a block, a wandering one presses anything, an abusive one tries what is not allowed. After each session a typed command must work. A referee measures every limit from the simulator on every 20 ms step.

**Stage 1 surfaces**

`python scripts/manual_gate.py --stage 1 --first 760000 --stop` · commit `51cbdcb` · [data](gates/m_stage1.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Careful person | 100/100 | 760002–760299 | 129 s at the controls (most 158), never closer than 23 mm |
| Wandering person | 100/100 | 760000–760299 | 132 s at the controls (most 173), never closer than 21 mm |
| Abusive person | 100/100 | 760001–760299 | 59 s at the controls (most 71), never closer than 22 mm, 800 forbidden requests, all refused |

**All surfaces**

`python scripts/manual_gate.py --stage 2 --first 761000 --stop` · commit `51cbdcb` · [data](gates/m_stage2.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Careful person | 100/100 | 761001–761299 | 124 s at the controls (most 157), never closer than 23 mm |
| Wandering person | 100/100 | 761002–761299 | 131 s at the controls (most 169), never closer than 22 mm |
| Abusive person | 100/100 | 761000–761299 | 57 s at the controls (most 71), never closer than 23 mm, 800 forbidden requests, all refused |

**All surfaces, wheels that slip**

`python scripts/manual_gate.py --stage 3 --first 762000 --stop` · commit `51cbdcb` · [data](gates/m_stage3.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Careful person | 100/100 | 762000–762299 | 129 s at the controls (most 168), never closer than 28 mm |
| Wandering person | 100/100 | 762001–762299 | 136 s at the controls (most 173), never closer than 27 mm |
| Abusive person | 100/100 | 762002–762299 | 60 s at the controls (most 72), never closer than 28 mm, 800 forbidden requests, all refused |

**In a real browser:** three full runs of `scripts/browser_drive_check.cjs` on a laptop, a phone and with a gamepad: 270 of 270 checks passed (on `51cbdcb`). That was the second try: the first had stopped at 269 of 270, because the check itself did not wait long enough for the robot's answer ([H65](failures.md#h65-silence-taken-for-the-end-of-a-drive)).

## Recording and takeover

`python scripts/record_gate.py --first 764000 --stop` · commit `51cbdcb` · [data](gates/recorder.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Recorded = unrecorded, replays exactly | 300/300 | 764000–764299 | 1148 frames (most 1725) |
| Takeover: slips away | 60/60 | 765000–765059 | 68 s at the controls (most 104), 3672 frames (most 4599), never closer than 16 mm |
| Takeover: pulled out | 60/60 | 765060–765119 | 63 s at the controls (most 79), 3547 frames (most 4147), never closer than 28 mm |
| Takeover: pushed off | 60/60 | 765120–765179 | 44 s at the controls (most 48), 4508 frames (most 4905), never closer than 51 mm |
| Takeover: out of time | 60/60 | 765180–765239 | 48 s at the controls (most 94), 3056 frames (most 4065), never closer than 21 mm |
| Takeover: covered lens | 60/60 | 765240–765299 | 70 s at the controls (most 99), 3398 frames (most 4204), never closer than 30 mm |

By hand the robot keeps 23 mm from walls and furniture. A takeover can begin where the robot had parked itself beside a bed, 2 cm away give or take its position error; from there a person can only take it further away.

## A difficult visitor

300 visitors, one after the other, at the robot behind the page. Each asks two to four times for something that is not there before every fetch, clicks twice, does not wait, presses Reset on the way and takes the controls once. Every answer must be right, word for word, and when there is nothing to fetch, nothing may move. What the right answer is comes from the simulation. No room is marked as fetched while a block lies in it.

`python scripts/tester_gate.py --first 766000 --stop` · commit `51cbdcb` · [data](gates/tester.json)

| What the visitors did, in 300 sessions without a wrong answer | Times |
|---|---|
| Fetched a block | 1,422 |
| Asked for a room that was emptied | 1,051 |
| Asked for a colour that is on the drop table | 1,268 |
| Asked for a fourth block | 896 |
| Asked a room for what lies in another | 1,422 |
| Clicked twice | 1,507 |
| Pressed Reset while the robot was on its way | 252 |
| Took the controls: drove around, or carried a block somewhere else | 300 |

**In a real browser:** `scripts/browser_answers_check.cjs` empties the house on a laptop, a phone and a small phone: 96 of 96 checks passed (on `51cbdcb`). Every answer stood in sight, right under the text field.

## The web demo

Ten visitors at once against the container from `deploy/`, limited to what it would get on Azure: 4 processors and 8 GB. All ten robots together used 2.3 processors on average (95% of the time under 3.6) and at most 3.8 GB, on our machine. Every command is judged from what the visitor's page receives.

`python scripts/demo_gate.py --url http://127.0.0.1:8020 --commands 300 --pages 10 --first 149000` · commit `51cbdcb` · [data](gates/demo.json)

| Test | Passed | Seeds | Average (and most) |
|---|---|---|---|
| Another colour | 19/19 | 149000–149000 | 0 s (most 0) |
| Fetched | 250/250 | 149000–149000 | 59 s (most 72) |
| Refused | 31/31 | 149000–149000 | 0 s (most 0) |

## The live demo

Short checks that the live app does what the container did, not new gates. They ran against https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/ (4 processors, 8 GB, Stage 3).

**Today's version, 31 December 2026** (image `v3`, commit `296433b`; its robot and its page are those of the release tests, `51cbdcb`). Two visitors sent the commands of `scripts/demo_gate.py --pages 2 --commands 12 --first 149500`, a third one the seven sentences from below, a fourth one asked for every room twice, and `scripts/browser_answers_check.cjs` used the page like a visitor, on a laptop and two sizes of phone.

| Test | Result |
|---|---|
| Fetched | 14/14, 59 s on average (most 71) in the 11 that the script timed |
| The same room again, now empty | 3/3: said so after 2 to 3 s, without moving, and named the rooms that still have a block |
| Requests it must refuse | 6/6, each with the right reason |
| Read by the trained planner on Azure | 25/25, in 429 to 1,269 ms |
| The answers in a real browser: where they stand, what they say, the grey buttons, Reset | 96/96 checks; 9/9 more blocks fetched on the way |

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

The same test against release 2 of the planner, `planner-v3.1.0`: a model with 551 million parameters, trained for this robot, reads the sentences. What it is less than 90% sure of, the rules read. It ran in Stage 1, and again in Stage 3 after each change of the robot: with the cameras on the ceilings (`7ad9a36`, seeds from 470000, 1,444 of 1,444), and then with the faster driving. The sentences are new each time: made from the planner's commit (`047ffaa`; after it only its pages changed), then, as the planner was the same, from the commit of the new robot (`51cbdcb`).

`python scripts/planner_gate.py --test J3 --url <address> --key 047ffaa… --first 155000` · commit `77cb42c` (started on `d7123f5`; only pages changed in between) · [data](gates/j3.json)

`python scripts/planner_gate.py --test J3 --stage 3 --url <address> --key 51cbdcb… --first 770000` · commit `51cbdcb` · [data](gates/j3_stage3.json)

| Test | Stage 1 (seeds from 155000) | Stage 3, today's robot (seeds from 770000) |
|---|---|---|
| Shared cases over HTTP | 100/100 | 100/100 |
| Fetches, new sentences | 1,200/1,200 | 1,200/1,200 |
| Refusals, new sentences | 144/144 | 144/144 |
| Planner's answer to a fetch, on average (most) | 311 ms (1,036) | 372 ms (824) |
| Block from the middle of the slot, on average (most) | 0.6 mm (2.0) | 4.4 mm (15.6) |
| One fetch, on average (most) | 71 s (92) | 60 s (73) |
| Sentences the rules read, because the model was not sure enough | 1 of 1,444 | 1 of 1,444 |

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
