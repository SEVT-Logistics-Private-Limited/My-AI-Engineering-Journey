# Roadmap: Pick & Place ABCD

Goal: "move the block from A to C". Find it, pick it, swing it and place it, for all 12 station pairs, with 0 failures in every gate. The live `vision-rl-pickplace` (v10) is imported, never edited.

## Quality bar: zero failures

The repository's [quality bar](../../ROADMAP.md#quality-bar-zero-failures) applies to every phase:

| Runs in a row with 0 failures | What it proves (95% confidence) |
|---|---|
| 300 | true failure rate below 1% |
| 3,000 | below 0.1% |

1. **Reuse, don't retrain:** the pick and place skills that passed 3,600/3,600 are reused as they are.
2. **New parts are maths, not learning:** the station frame is a rotation, and the swing is a scripted joint move.
3. **Prove equivalence:** before any gate, tests prove the skills see exactly the front box at every station.
4. **Check every step:** recoveries run before anything counts as a failure.
5. **No silent failures:** every run ends as success, recovered or a labelled safe stop. A safe stop counts as a failure.
6. **300 in a row, fresh seeds:** tuning seeds 10000–49999, gates 50000–89999 (65000–89999 added for Phase 6, chosen with the user), final mixed run 90000+.
7. **A failure resets the count:** stop, label it (`plan` · `perception` · `turn` · `grasp` · `transit` · `limit` · `place`), reproduce it by seed, find the root cause ([docs/failures.md](docs/failures.md)), fix it, add a regression test, rerun the whole gate from 0.

## Phases

| # | Phase | Gate (0 failures) | Status |
|---|---|---|---|
| 0 | Project set-up and guardrails | Package imports `pickplace`; guard passes; live suite passes; CI runs only for this folder | Done |
| 1 | Stations, frame maths, joint-limit audit | Frame tests; audit report; `validate()` passes the layout and rejects bad ones | Done ([design](docs/design.md)) |
| 2 | Adapters + equivalence proof | E0 no bypass; E-IK 4 × 1,000; E1 300/300 bit-identical at 0°; E2 4 × 300 same outcomes (flat and turned cubes, every seed a success) | Done ([results](docs/design.md#phase-2-gate-results), [F1–F5](docs/failures.md)) |
| 3 | Four cameras + perception (with neighbour masks) | Detection 4 × 300; search 1,200/1,200; empty-station checks | Done ([results](docs/design.md#phase-3-gate-results)) |
| 4 | Turn + pick at each station | 4 × 300, plus 4 × 300 with a rotated block | Done ([results](docs/design.md#phase-4-gate-results)) |
| 5 | Swing between stations | 12 × 300 swings, 0 drops; margin, rebase and hand-over tests | Done ([results](docs/design.md#phase-5-gate-results), [F7–F9](docs/failures.md)) |
| 6 | Place at the target station | 12 × 300 full runs, plus 12 × 300 rotated | Done ([results](docs/design.md#phase-6-gate-results), [F10–F11](docs/failures.md)) |
| 7 | Executor, spec v2, rule planner | Shared cases 100%; 12 × 300 through the executor | Done ([results](docs/design.md#phase-7-gate-results), [F12](docs/failures.md)) |
| 8 | Release verification | Full matrix plus 3,000 mixed in a row | Done ([results](docs/results.md#phase-8-release-verification)) |
| 9 | Real planner (with Person A) | 1,200/1,200 end to end (held-out sentences, the planner reads them), plus 144/144 refusals | Done: 1,200/1,200 and 144/144 against `planner-v2.1.0`, spec v2.1 approved and vendored ([results](docs/results.md#phase-9-the-planner-sides-release)) |
| 10 | (Optional) web demo, own Azure app | Smoke tests; live app untouched | **Done.** Gated 300/300 commands in a row through the demo's own code path with the planner service; deployed 18 Dec 2026 as its own app `abcd`, smoke test 3/3 moves + 2/2 refusals read by the planner service, live apps untouched ([web_demo](docs/web_demo.md#deployed-18-dec-2026)) |

## After Phase 9: Physical AI stages

The lead's next direction ([docs/physical_ai_direction.md](docs/physical_ai_direction.md)). Same zero-failure bar; no money spent before the previous stage's gate passes.

| Stage | What | Gate (0 failures) | Status |
|---|---|---|---|
| 0 | Close Phase 9 | Phase 9 gate | Done (18 Dec 2026) |
| 1 | Decision record with the lead | Lead sign-off | Proposed ([record](docs/stage1_decision_record.md)); waiting for the lead |
| 2 | Data foundations in PyBullet: LeRobot schema, recorder, takeover switch, small dataset | Record 300/300 (on = off, replay exact); takeover 300/300 (safe stop, safety limits, hand-back, success, labels, replay) | Done (18 Dec 2026): record 300/300, takeover 300/300, dataset 144/144 ([results](docs/stage2_data.md#gate-results), [F13](docs/failures.md)) |
| 3–6 | Isaac Lab bring-up, mobile use case, learned policy, digital twin and real pilot | See the direction doc | Not started (needs Stage 1 sign-off and an RTX machine) |
