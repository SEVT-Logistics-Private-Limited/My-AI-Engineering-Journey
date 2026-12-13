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
| 8 | Release verification (below) | RELEASE_SUMMARY | RELEASE_COMMIT |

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

RELEASE_RESULTS

### Tuning

Before the release run, on tuning seeds at the same code: a 10% look at contract, stops and both matrices, then the full mixed run.

| Run | Seeds | Contract | Stops | Rotated | Flat | Mixed | Failures |
|---|---|---|---|---|---|---|---|
| 10% look | 10000–17199 | 60/60 | 34/34 | 360/360 | 360/360 | | none |
| Mixed, full | 17200–20199 | | | | | 3,000/3,000 (longest run 3,000) | none |

The mixed tuning run: moves 2,399/2,399 and refusals 601/601 (already there 148, wrong "from" 120, other object 121, no such station 112, no single destination 100); 2,547 plans, all from the planner; the most a refusal moved anything was 6.16e-07; place distance mean 4.01 mm, max 18.44 mm; 1.90 commands/s on 4 workers (a refusal costs well under a second).
