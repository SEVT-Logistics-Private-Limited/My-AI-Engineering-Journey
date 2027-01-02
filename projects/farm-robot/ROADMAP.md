# Roadmap: Farm Robot

Every task with its steps and numbers is in [docs/PLAN.md](docs/PLAN.md). Where [docs/design.md](docs/design.md) says something else, that counts. This page shows where we stand.

**Rule:** zero failures. One failure stops a gate until it has a cause, a fix and a test ([failures](docs/failures.md)). Then the gate starts again from 0 on new seeds.

## Status, 2 January 2027

The tasks are done in this order, one at a time. Each ends with its "Done when" in the plan.

| Step | Task | Status |
|---|---|---|
| 1 | **J1** approve Plan Spec v4 | Approved by Rishi on 2 January 2027, revision 1, unchanged |
| 2 | **R0** set up the project | Done |
| | **R1** build the field | Done: the small and the full field pass every check ([results](docs/results.md#r1-the-field)) |
| | **R2** drive the lanes, gate G1 | Done: 1,200 of 1,200 drives, 0 failures ([results](docs/results.md#r2-driving-the-lanes-gate-g1)) |
| | **R3** photos | Done: 1,080 of 1,080 plants, 0 failures ([results](docs/results.md#r3-the-photos)) |
| | **R4** which plant it is | Next |
| | **R5** measure and score, gate G2 | In preparation |
| | **F0 to F2** in Farmora | Merged there on 2 January 2027 |
| | **R6** talk to Farmora, **R7** one whole survey, gate G3 | In preparation |
| 3 | **R8** 1,000 plants, **F3, F4**, **M1 to M3** driving by hand, gate G6, **J2** joint test with the rule reader | Open |
| 4 | **F5**, **R9** collect, gate G4, **R10** mark, gate G5, **J3** joint test with the trained model | Open |
| 5 | **R11, F6** from F2 to F3, **R12, F7** trials, **F8** image analysis | Open |
| 6 | **R13** final test, **R14** what the real robot must be able to do, **J4** online | Open |

## Gates

Each gate needs 0 failures. Practise with seeds 10000 to 49999. Gates use seeds from 200000 on, each only once.

| Gate | What | Runs |
|---|---|---|
| **G1** lanes | at least three rows, so both kinds of turn: (a) all markers there, (b) every second one covered, (c) one in four covered at random, (d) something lies in the lane, and goes in half of the runs. None may touch a stem, stake or label | 300 each |
| **G2** photo and label | right plant, usable photo, the score for height exactly right, pods within the limit set in R5 | 3,000 plants |
| | label missing, covered by a leaf, or exchanged with the neighbour's: all noticed | 300 |
| **G3** survey with Farmora | 1 to 40 plants each: every observation once, at the right plant | 300 |
| **G4** harvest round | 5 plants each, with slow, absent and wrong "people" | 300 |
| **G5** markers | markers put down beside the right plant | 300 |
| **G6** by hand | careful, wandering and wild drivers, then a typed mission; and a real browser on 3 devices | 300 |
| **Final** | mixed short missions of all kinds, each from a typed sentence through Farmora, planner and robot | 3,000 |

**What counts as passed:** the test knows which faults it put in, and so the right ending of each run. A skipped plant or a safe stop without such a fault is a failure. Skips and stops are counted and reported in every result.
