# Working in house-fetch

Goal: a wheeled robot (TidyBot, MuJoCo) in a 2BHK house. A typed command ("bring the red block from the kitchen") makes it fetch the block to the drop table in the hall. A person can also take the controls and drive it by hand.

- **The plan is `docs/PLAN.md` (v1.2).** Read it before any task. Do one task at a time, in its order, and stop when its "Done when" is true.
- **Edit only `projects/house-fetch/`** and its one CI workflow. Never edit, move or reformat `projects/vision-rl-pickplace/` or `projects/pickplace-abcd/`, and never run their deploy scripts. Copy from them if needed and note the source commit; do not import them.
- **House, surface and grasp numbers live only in `config/house_2bhk.yaml`.** Never type them into code.
- **`src/house_fetch/planning/spec_v3/` is a copy.** Never edit it here. Changes are made in `Robot_Brain_project/spec_v3`, approved by Rishi, then copied. `sha256sum -c SHA256SUMS` must pass.
- **Python 3.12.** MuJoCo 4.2.0 does not install on 3.10. Rebuild the model after changing any size; a compiled model keeps old collision data.
- **Zero failures.** A gate stops at the first failure: label, reproduce by seed, root cause in `docs/failures.md`, fix, regression test, rerun from 0 on fresh seeds. Never hide a failure with more retries. Never tune on gate seeds (100000 and up).
- **Where gates run:** each is one command (listed in `docs/results.md`). They can also run side by side on GitHub: Actions, `house-fetch`, "Run workflow", with a list of gates. That costs nothing while the repository is public. A long one goes faster in shares (`--part 1/3`, `2/3`, `3/3`); `scripts/merge_gate.py` puts them together and refuses if a run is missing.
- **Report as measured:** command, commit, seeds, counts. Never round up or claim a gate that was not run.
- **If a number or step in the plan is wrong, stop and tell Rishi.** Do not change it silently.
- No tokens in code, commits or pull requests. Nothing that costs money, and no deployment, without Rishi's OK.
