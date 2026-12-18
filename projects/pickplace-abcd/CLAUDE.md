# Working in pickplace-abcd

- **Edit only inside `projects/pickplace-abcd/`** (plus its one CI workflow, `.github/workflows/pickplace-abcd.yml`).
- **Never edit, move or reformat anything in `projects/vision-rl-pickplace/`**: it is the live v10 project. Import `pickplace`; don't copy its code. Never run its deploy script.
- Before every PR: `scripts/check_live_untouched.sh` must pass, and the PR description pastes the gate results ([docs/PR_CHECKLIST.md](docs/PR_CHECKLIST.md)).
- The zero-failure quality bar ([ROADMAP.md](ROADMAP.md)) applies to every phase: a single failure stops the gate until it has a root cause in [docs/failures.md](docs/failures.md), a fix and a regression test.
- Seeds: tuning 10000–49999, gates 50000–89999 (65000–89999 added for Phase 6, chosen with the user), final mixed run 90000+. Never tune on gate seeds; never reuse a gate seed after a failure.
- **Next direction (lead's input, 16 Dec 2026):** after Phase 9, a staged move to a learned (VLA) Physical AI stack and a mobile-manipulation use case in Isaac Lab. Read [docs/physical_ai_direction.md](docs/physical_ai_direction.md) before planning beyond Phase 9; it has the agreed reading, the stages and the open decisions. Stage 1 [decision record](docs/stage1_decision_record.md) proposed (lead sign-off pending); Stage 2 (PyBullet data foundations, no cost) in progress. Nothing paid before the lead signs.
