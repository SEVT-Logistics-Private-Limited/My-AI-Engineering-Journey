# Working in farm-robot

Goal: a simulated robot drives through an okra field, photographs and scores every plant that a typed sentence asks for, and each result arrives at the right plant in Farmora's demo farm.

- **The plan is `docs/PLAN.md`.** Where `docs/design.md` says something else, that counts. Tasks may be prepared side by side, each in its own copy. They are tested and merged one at a time, in the order of `ROADMAP.md`, when their "Done when" is true.
- **Edit only `projects/farm-robot/`** and its one CI workflow. House Fetch is imported, never edited or copied; Vision-RL and ABCD are never touched. `scripts/check_live_untouched.sh` checks this.
- **This repository is public.** No keys, no real photos, no breeding data. Of Farmora only the robot's few calls may be visible here (decided by Rishi on 2 January 2027). Everything else about it belongs in the internal repository `Twin-digital-app`.
- **`src/farm_robot/planning/spec_v4/` is a copy.** Never edit it here. A change needs Rishi and the planner side, new checksums, and the same files on both sides.
- **Field and robot numbers live in `config/`** (from R1 on). Never type them into code.
- **The robot never uses the simulator's truth.** Only the tests may, to judge. A score that was not measured is marked as made up.
- **Python 3.12**, the same versions as House Fetch. Run pip and the tests inside this folder.
- **Zero failures.** A gate stops at the first failure: label, reproduce by seed, root cause in `docs/failures.md`, fix, regression test, rerun from 0 on fresh seeds. Never tune on gate seeds (200000 and up). Skips and safe stops without a built-in fault are failures.
- **Report as measured:** command, commit, seeds, counts. Never round up or claim a gate that was not run.
- **If a number or step in the plan is wrong, stop and tell Rishi.** Do not change it silently.
- Rishi agreed on 2 January 2027 that each step of the robot is merged here without asking, once its test has passed with 0 failures and GitHub is green. The same holds for the plan's steps in Farmora (F0 to F8), where a merge goes live at once. Costs and every other deployment need an OK each time.
