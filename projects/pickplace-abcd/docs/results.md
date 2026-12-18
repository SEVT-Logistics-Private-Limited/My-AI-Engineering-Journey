# Results: Pick & Place ABCD (robot side)

Every gate, as measured, with 0 failures required. Each row links to its full write-up in [design.md](design.md) and its data in [data/](data/). Failures that stopped a gate, with root cause, fix and regression test, are in [failures.md](failures.md) (F1–F12). Seeds: tuning 10000–49999, gates 50000–89999, mixed run 90000+; a gate seed is never reused after a failure.

## The gates

| Phase | Gate | Result | Commit · seeds |
|---|---|---|---|
| 2 | Equivalence: E0, E-IK 4 × 1,000, E2-free, E1 300 bit-identical, E2 3,000 | **PASS** all five ([results](design.md#phase-2-gate-results)) | run 4 · 57000+ |
| 3 | Perception: detection 4 × 300, search 1,200, empty 300 | **PASS** 1,200 · 1,200 · 300 ([results](design.md#phase-3-gate-results)) | 59000–62299 |
| 4 | Turn + pick: 4 stations × 300, flat and rotated | **PASS** 2,400/2,400 ([results](design.md#phase-4-gate-results)) | `f296f8b` · 51000+, 52000+ |
| 5 | Swing: 12 pairs × 300, margin, rebase, hand-over | **PASS** 3,600/3,600, 600/600, 4,200, 4,200 ([results](design.md#phase-5-gate-results)) | `e597530` · 53000–54799, 63000–64799 |
| 6 | Full chain: 12 × 300 flat, 12 × 300 rotated (+ learned place 1,800) | **PASS** 3,600/3,600, 3,600/3,600 (1,800/1,800) ([results](design.md#phase-6-gate-results)) | `c567efc` · 65000–72199 |
| 7 | Executor: 60 shared cases, 34 stops, 12 × 300 commands | **PASS** 60/60, 34/34, 3,600/3,600 ([results](design.md#phase-7-gate-results)) | `ece7d9d` · 75800–79399 |
| 8 | Release verification (below) | **PASS** 60/60, 34/34, 3,600/3,600, 3,600/3,600, 3,000/3,000 in a row ([below](#phase-8-release-verification)) | `611d0d9` · 79400–86599, 90000–92999 |
| 9 | Planner side's release `planner-v2.1.0` reads held-out sentences: health, 60 shared cases, 12 × 100 moves, 6 × 24 refusals | **PASS** 60/60, 1,200/1,200, 144/144 ([below](#phase-9-the-planner-sides-release)) | `036b631` + planner `2d93d7d` · 86600–87943 |
| 10 | Web demo's own code path (numpy policy runtime, planner service reads the sentences, block kept): 4 chains × 75 commands in a row | **PASS** 300/300: 252/252 moves, 48/48 refusals, 0 fallbacks ([web_demo](web_demo.md#phase-10-gate-18-dec-2026-pass)) | 88544–88843 |

## Phase 8: release verification

The whole robot side again, at one commit, on fresh seeds, through the executor (a typed instruction in, the plan over HTTP from the rule planner, the arm), with `scripts/verify_abcd.py`:

| Test | What | Pass rule |
|---|---|---|
| contract | The 60 shared Plan Spec v2 cases, over HTTP | 60/60 |
| stops | 25 shared error answers, 4 plans that do not answer the request, 5 robot refusals: nothing moves | 34/34 |
| rotated | 12 pairs × 300 commands, the block at any yaw | 3,600/3,600 |
| flat | 12 pairs × 300 commands, the block square to its box | 3,600/3,600 |
| mixed | 3,000 commands in a row, as a user would give them: 300 sessions of 10 commands, each session one kept world (the block stays where the last command put it). Each command is drawn from its seed: 80% a move to another station in one of six phrasings, 20% a command to refuse without moving (the block already there, a wrong "from X", another object, a station that does not exist, no single destination) | 3,000/3,000 |

A move succeeds when the block ends at its destination only, is seen there only, and the plan came from the planner (no fallback). A refusal succeeds when it stops in the expected phase with the expected error code and the arm and block have not moved (max change < 1e-4). 0 failures in 3,000 in a row bounds the failure rate below 0.1% (95% confidence); the matrices, below 0.1% per condition too (3,600 each).

### Release run

At commit `611d0d9`, camera mode, release switches on, the rule planner served over local HTTP, 4 workers on 4 cores. In three parts at that one commit (each part well inside the 2-hour job limit), every part on fresh seeds:

```bash
python scripts/verify_abcd.py --tests contract,stops,rotated --rotated-seeds 79400-82999 --mixed-seeds 90000-92999 --json docs/data/phase8_release_1.json
python scripts/verify_abcd.py --tests flat --flat-seeds 83000-86599 --json docs/data/phase8_release_2.json
python scripts/verify_abcd.py --tests mixed --mixed-seeds 90000-92999 --json docs/data/phase8_release_3.json
```

| Test | Seeds | Pass rule | Result |
|---|---|---|---|
| contract | | 60/60 | **PASS** 60/60, healthy; answer 1.91 ms mean, 3.42 ms max |
| stops | 90000 | 34/34, nothing moves | **PASS** 34/34; max joint/pose change 2.35e-09 |
| rotated | 79400–82999 | 3,600/3,600 | **PASS** 3,600/3,600 (every pair 300/300); at b only and seen at b only 3,600 |
| flat | 83000–86599 | 3,600/3,600 | **PASS** 3,600/3,600 (every pair 300/300); at b only and seen at b only 3,600 |
| mixed | 90000–92999 | 3,000/3,000 in a row | **PASS** 3,000/3,000, longest run 3,000: moves 2,435/2,435; refusals 565/565 (already there 102, wrong "from" 109, other object 125, no such station 120, no single destination 109) |

Failures by label: none in any test. Every plan came from the planner: 3,600 + 3,600 + 2,537, with 0 retries (F12) and 0 fallbacks. 10,200 commands in 1.91 h of compute (6,889 s).

Measured along the way (rotated; flat; mixed):

- **Place:** distance from b's zone centre mean 3.91 mm, max 19.84 mm; mean 3.91 mm, max 23.82 mm; mean 4.09 mm, max 19.6 mm (half-width 50 mm).
- **The block in the hand:** slip during the swing max 3.03 mm; 3.02 mm (limit 10 mm).
- **Refusals:** the most any refusal in the mixed run moved the arm or the block was 7.88e-06 (rule < 1e-4).
- **Recoveries:** pick diagonal 20, missed 8, tip after diagonal 2, narrow 1 (rotated); diagonal 105, missed 52, tip after diagonal 5, narrow 1, stalled 1 (flat); let-go retries 64 and 57; 0 re-places, 0 re-seat retries. All recovered; each is logged per pair in the JSON.
- **Time:** the plan inside a command 3.62 / 3.54 / 3.61 ms mean, 33.1 ms max; 2.77 / 2.66 s per command, 2.58 s per move in the mixed run; 1.35–1.82 commands/s on 4 workers.

**What this supports:** 0 failures in 3,600 runs per matrix and 3,000 mixed commands in a row put the failure rate below 0.1% per condition and for mixed use (95% confidence), in simulation, through the robot side's rule planner. Phase 9 repeats the end-to-end test with the planner side's service.

**Before the release run:** the first start was refused by the seed check (`parse_seeds` accepted only tuning and gate seeds, not the roadmap's 90000+ range for the final mixed run); nothing ran. The mixed run now takes 90000+ seeds, matrices still refuse them (`test_only_the_mixed_run_takes_seeds_from_90000`), and the run started at the commit with that change.

### Tuning

Before the release run, on tuning seeds at the same code: a 10% look at contract, stops and both matrices, then the full mixed run.

| Run | Seeds | Contract | Stops | Rotated | Flat | Mixed | Failures |
|---|---|---|---|---|---|---|---|
| 10% look | 10000–17199 | 60/60 | 34/34 | 360/360 | 360/360 | | none |
| Mixed, full | 17200–20199 | | | | | 3,000/3,000 (longest run 3,000) | none |

The mixed tuning run: moves 2,399/2,399 and refusals 601/601 (already there 148, wrong "from" 120, other object 121, no such station 112, no single destination 100); 2,547 plans, all from the planner; the most a refusal moved anything was 6.16e-07; place distance mean 4.01 mm, max 18.44 mm; 1.90 commands/s on 4 workers (a refusal costs well under a second).

## Phase 9: the planner side's release

The planner side's service, not the robot, reads the typed sentence: the robot sends the instruction without a
destination (Plan Spec v2.1, approved by both collaborators on 18 Dec 2026), checks the answer, and moves the block.
The release is `planner-v2.1.0` (commit `2d93d7d`), run locally from its tag; the sentences are drawn from the
release commit, so neither side could tune on them, and the planner side's own development sentences are excluded.
First run on the reserved seeds 86600–87943; 0 failures, so the rerun range 87944–89287 stays unused.

| Test | Result |
|---|---|
| Health | PASS (`planner_version` 2.1.0) |
| Contract: 60 shared v2 cases over HTTP | 60/60 |
| Moves: 12 pairs × 100 held-out sentences | 1,200/1,200; every pair 100/100; every plan from the planner; block at b only and seen at b only 1,200/1,200 |
| Refusals: 6 categories × 24 | 144/144; every category 24/24; nothing moved |

Failures by stage (`plan` / `perception` / `grasp` / `place`): none. Place error 4.00 mm mean, 18.10 mm max;
2.79 s per move; 1,344 commands in 931.3 s on 4 workers. Full table, the sentence-set hash and the exclusions:
[planner_integration.md](planner_integration.md#phase-9-gate-result-18-dec-2026-pass); data:
[data/phase9.json](data/phase9.json).

**What this supports:** move failure rate below 0.25% and refusal failure rate below 2.1% (95% confidence), in
simulation, with this release. The planner reads with the agreed rule grammar (§4.1), not a trained model.

