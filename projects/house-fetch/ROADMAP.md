# Roadmap: House Fetch

The full plan, with every task and number, is [docs/PLAN.md](docs/PLAN.md). This page shows where it stands. Results as measured: [docs/results.md](docs/results.md).

**Rule:** zero failures. One failure stops a gate until it has a cause, a fix and a test ([failures](docs/failures.md)); then the gate starts again from 0 on new seeds.

<!-- status -->**Status, 22 December 2026:** every task of the robot side is built. The release gates are still to be passed.

## Waiting for others

| What | Who | Blocks |
|---|---|---|
| **J1:** agree Plan Spec v3 and the [open points](docs/joint_test.md#open-points-for-j1), tag `spec-v3.0` | Rekha and Rishi | J2 |
| **K4:** the rule release `planner-v3.0.0` | Rekha | J2 |
| **J2:** 1,200 fetches and 144 refusals through her planner. The robot side is ready: [how to run it](docs/joint_test.md) | both | tag `house-stage1` |
| **J3:** the same with the model reader | both | the model replaces the rules |
| An OK to spend money | the lead, then Rishi | the Azure app |

## Not in this plan

"Bring the red block" without naming a room, moving obstacles, learned skills, Isaac Lab, a real robot. Each needs its own decision.
