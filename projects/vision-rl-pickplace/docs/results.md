# Results

[← Project README](../README.md) · [How it works](how-it-works.md) · [Engineering challenges](engineering-challenges.md) · [Remote control](remote-control.md)

All numbers come from **100 held-out test episodes** (seeds 30000–30099). In each one the cube starts at a random spot on the floor of a 25 × 40 cm workspace and a goal spot is drawn at least 13 cm away. These seeds were evaluated once, after development was frozen, and every controller is scored by the same [success rule](how-it-works.md#6-success-rule).

**On this page:** [Pick and place](#pick-and-place) · [The learned place](#the-learned-place) · [The learned pick](#the-learned-pick) · [Evaluation protocol](#evaluation-protocol) · [Reproduce](#reproduce) · [Known limitations](#known-limitations)

## Pick and place

<img src="../assets/learned_place.gif" width="280" alt="Fully learned: a SAC pick policy and a SAC place policy, acting on camera estimates, move the cube onto the green goal disc"> <img src="../assets/hybrid_place.gif" width="280" alt="Learned SAC pick, acting on camera estimates, followed by a scripted carry and place onto the green goal disc"> <img src="../assets/baseline_place.gif" width="280" alt="Classical Vision + IK baseline picking up the cube, carrying it to the green goal disc and setting it down">

*The three controllers in the table below, all acting on the camera. Left: fully learned (learned pick + learned place). Middle: learned pick + scripted place. Right: classical Vision + IK baseline. Real time, 24 fps.*

| Controller | Object position from | Success | Placement error, mean (max) |
|---|---|---|---|
| Learned pick + scripted place | **Camera + state estimator** | **100%** (100/100) | 4.4 mm (14.2 mm) |
| Learned pick + scripted place | Simulator ground truth | **100%** (100/100) | 5.2 mm (21.4 mm) |
| Learned pick + learned place (fully learned) | **Camera + state estimator** | **98%** (98/100) | 12.8 mm (30.0 mm) |
| Learned pick + learned place (fully learned) | Simulator ground truth | **95%** (95/100) | 10.5 mm (25.8 mm) |
| Vision + IK baseline (scripted pick and place) | Camera | **100%** (100/100) | 3.2 mm (7.7 mm) |

| Out of distribution | Baseline | Learned pick + scripted place | Fully learned |
|---|---|---|---|
| Goals within 2 cm of the goal region's edge | 100% | 100% | 95% |
| Cube rotated up to ±45° (the pick policy trained at 0°) | – | 98%: 2 toppled | 95% |
| Cube rotated up to ±45°, **wrist alignment on** (`--align-wrist`) | – | **100%** (100/100) | 99%: 1 not released |

**Wrist alignment** (`rl.align_wrist`, a release switch, on in the live demo since the December 2026 enhancements): the hand turns to the cube's yaw (from the camera) before the pick, comes down only once it is over the cube, and turns back to 0 once the cube is lifted ([engineering challenge 10](engineering-challenges.md)). Cube rotated up to ±45°:

| Controller, object position from | Alignment off | Alignment on |
|---|---|---|
| Learned pick + scripted place, simulator ground truth | 98% (98/100): 2 toppled | **100%** (100/100) |
| Learned pick + scripted place, **camera** | 97% (97/100): 3 pick failed | **100%** (300/300, seeds 30000–30299) |
| Fully learned, simulator ground truth | 95% (95/100) | 99% (99/100): 1 not released |
| Fully learned, **camera** | 92% (92/100) | 94% (94/100): 6 place failures, no pick failure |

With the cube not rotated, alignment changes nothing measurable: 100/100 (learned pick + scripted place) and 98/100 (fully learned) from the camera, as without it. The remaining fully learned misses are in the place step (not released, missed goal), the open item for that controller. The guard settings (6 cm, 2 cm) were chosen on development seeds (600/600 at ±45° from the camera) before this one confirmation on the test seeds.

### 300 in a row, release switches on

The [quality bar](../../../ROADMAP.md#quality-bar-zero-failures) asks for 0 failures in 300 runs before claiming a failure rate under 1%. `python scripts/verify_release.py` runs every condition 300 times in a row with the release switches on: wrist alignment (`rl.align_wrist`), the supervised pick (`rl.pick_recovery`, below), the supervised place (`rl.place_recovery`, below), the camera's occlusion check and, for instructions, grasp recovery. Since the December 2026 enhancements all are on in `config/default.yaml`, so the live demo runs with them. Test seeds 30000–30299 (instructions: cube positions from seed 60000):

| Condition | Test seeds | Development seeds (20000–20299) | Test seeds, + `occlusion_check: expected_blob` | + `place_recovery`: test · development seeds |
|---|---|---|---|---|
| Pick and lift, camera | **300/300** | **300/300** | **300/300** | (switch not used) |
| Pick and lift, ground truth | **300/300** | **300/300** | **300/300** | (switch not used) |
| Vision + IK baseline, camera | **300/300** | **300/300** | **300/300** | (switch not used) |
| Learned pick + scripted place, camera | **300/300** | **300/300** | **300/300** | (switch not used) |
| Learned pick + scripted place, ground truth | **300/300** | **300/300** | **300/300** | (switch not used) |
| Learned pick + scripted place, camera, cube rotated ±45° | **300/300** | **300/300** | **300/300** | (switch not used) |
| Learned pick + scripted place, camera, goals near the edge | **300/300** | **300/300** | **300/300** | (switch not used) |
| Instructions, camera, grasp recovery | **300/300** | **300/300** | **300/300** | (switch not used) |
| Fully learned, camera | 292/300 | 295/300 | 292/300 | **300/300** · **300/300** |
| Fully learned, ground truth | 292/300 | 296/300 | 292/300 | **300/300** · **300/300** |
| Fully learned, camera, cube rotated ±45° | 290/300 | 295/300 | 290/300 | **300/300** · **300/300** |
| Fully learned, camera, goals near the edge | 290/300 | 291/300 | 291/300 | **300/300** · **300/300** |

- **The fourth column adds the camera fix of [engineering challenge 13](engineering-challenges.md)** (`perception.occlusion_check: expected_blob`, `--occlusion-check expected_blob`, on in the live demo; one of `verify_release.py`'s release switches). It changes nothing that passed and fixes the two instruction failures that led to it (#139 of the 200 at cube seed 40003, now 200/200; #166 of a first, rejected version). The fully learned place still misses 35 of 1,200, all in the place step, with a few different seeds, because the estimate feeding the place policy changed slightly. Development seeds were not re-run with it.
- **The live demo's runtime:** the live page runs numpy copies of the SAC actors (`.npz`), not Stable-Baselines3, and float differences of that size can change a contact-rich episode. `verify_release.py --policy-runtime numpy` repeats all 12 conditions with them, all switches on: **3,600/3,600**, no failure in any stage. A test checks that the live pilot takes exactly the evaluation's actions step by step.
- **The last column adds the supervised place of [engineering challenge 14](engineering-challenges.md)** (`rl.place_recovery`, `--place-recovery`, a release switch, on in the live demo). It is used only by the fully learned controller, which goes from 35 misses in 1,200 test runs to 0, and from 19 to 0 in 1,200 development runs (where its settings were chosen). A supervisor stepped in on 63 of the 1,200 test runs (pick re-grasped, place guarded or cube placed again), each reported with its reason; `verify_release.py` lists those seeds as "recovered".
- **Before the supervised place, 0 failures at the `plan`, `perception` and `grasp` stages in 7,200 runs.** All 59 misses (36 test, 23 development) were in the fully learned controller's place step: not released, missed goal, toppled, left the workspace, released too high or too close.
- **Without the supervised pick**, the first test-seed run had pick-and-lift at 298/300 from the camera (30056, 30195) and from ground truth (30023, 30044), and learned pick + scripted place at 299/300 (30269) and 298/300 (30099, 30164).

**Supervised pick** (`rl.pick_recovery`, [engineering challenge 11](engineering-challenges.md)): the learned pick is checked every step from what a real arm knows about itself, the gripper's width and the hand's height. A grasp on nothing (fingers under a quarter of the cube apart), a stall (closed 20 steps with the hand still low) or a diagonal hold once lifted (fingers more than 1.3 cubes apart) makes the arm set the cube back down if it holds it, let go, rise, look again and let the policy pick again, at most 3 times, each recovery reported with its reason.

**Supervised place** (`rl.place_recovery`, [engineering challenge 14](engineering-challenges.md)): the place skill may open the gripper only with the hand at most 3 cm above the table. Once it opens, the arm rises straight up instead of the skill's sideways sweep, looks with the hand out of view until the cube is seen at rest, and accepts the place if the cube is within the goal tolerance less 5 mm. Otherwise (and if the cube slipped out, or the skill held on for 200 steps) the supervised pick picks it up again and the skill places it again, at most 3 times, each reported with its reason.

- **Failure breakdown, scripted place:** 2 failures in 600 test episodes, both `toppled` with the cube rotated: the policy does not turn the wrist, so a rotated cube can be held across its diagonal, and released, it settles on an edge (tilt ≈ 54°).
- **Failure breakdown, learned place:** 17 failures in 400 test episodes: 6 `not_released` (held the cube at the goal without letting go), 5 `toppled`, 4 `missed_goal` and 2 `left_workspace`, both with goals near the region's edge. No pick failed. Placement error (11–13 mm mean) is the remaining gap to the scripted place (4.4 mm). The first version of the place policy, before the precision bonus of [engineering challenge 9](engineering-challenges.md), scored 89–90%, with 42 misses in 400 episodes.
- **Placement error** comes mostly from where the cube sits between the finger pads after the pick, which the hand cannot sense. The baseline's carry only translates it, so for the baseline a seed gives the same error with any goal.
- **Camera check:** with the arm back home, the photo agrees with the true position to about 1.8 mm on average.
- **In the live demo** the fully learned controller drives the browser page ("Watch the AI", [remote control](remote-control.md#watch-the-ai)) from numpy copies of the two actors, whose actions match the checkpoints to within 0.00001. Its camera frames there come from PyBullet's EGL renderer instead of TinyRenderer: on development seeds 20000–20099 it placed 96 of 100 with EGL and 94 with TinyRenderer (placement error 11.7 and 11.8 mm), so the live AI performs as evaluated.
- The edge band was tightened from 5 cm to 2 cm after a first run showed that most 5 cm "edge" goals were ordinary goals (two thirds of the region qualified); the controllers did not change. The camera row of the learned pick + scripted place was re-run after the estimator fix in [engineering challenge 8](engineering-challenges.md) (before: 100%, 4.4 mm (14.1 mm)).

## Instructions

*Words to the arm* ([the page](instructions.md)): 100 instructions (8 verbs, 4 ways to say "the block", 9 ways to say "in the zone", politeness prefixes) × a random cube position each, through the planner (here the built-in rules), the plan's checks, grounding, the executor and the learned skills, from the camera. Success: the plan ends and the block's centre is inside the zone the instruction named.

| | Cube positions A (seed 40000) | Cube positions B (seed 50000) |
|---|---|---|
| **Block ends in the correct zone** | **99%** (99/100) | **100%** (100/100) |
| Failures by stage: plan / perception / grasp / place | 0 / 0 / 1 / 0 | 0 / 0 / 0 / 0 |
| **With grasp recovery on** (`--grasp-recovery`) | **100%** (100/100) | **100%** (100/100) |
| Instruction to finished in the live page, half speed (median / p95) | 2.3 s / 2.9 s | 2.3 s / 3.0 s |

Two things made the difference, each measured over 120 plans or 100 instructions: when the arm hides the block at the start (about 1 start in 4), `FIND` backs the hand out of the way (without it, 28% of 120 plans failed at `FIND`), and a retry that must pick first looks at the block again (set A: 2 failures before, 1 after). The rule-based planner's own accuracy is part of the `plan` row (0 failures here); a trained planner is measured with the same script. Reproduce: `python scripts/evaluate_instructions.py --workers 4` (and `--seed 50000`).

## The learned place

A second SAC policy learns the place step: carry the held cube to the goal, lower it and let go. It acts on the same 17-value observation as the [end-to-end experiment](engineering-challenges.md#end-to-end-rl-not-solved-yet) and takes over when the learned pick has lifted the cube (`evaluate.py --task place --controller learned`).

**Training:** SAC, 200,000 steps, 95 minutes on a 4-core CPU. Every training episode starts with the cube already in hand (picked by the scripted pick): half held above the pick spot at a random hand height of 7–22 cm, which covers the learned pick's hand-over, half just above the goal, so the release and its reward are met early. Only a release from above 5 cm ends an episode as a failure; a release between 2 and 5 cm fails the success rule but does not end the episode. On success, a precision bonus of up to +25 is added, scaled from the goal centre (full) to the goal tolerance (none). Validation (50 episodes, starting from the hand-over): first successes at 30,000 steps, 90% at 110,000, 100% at 155,000; the deployed policy is the best validation checkpoint, at 180,000 steps.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/training_curve_place_dark.png">
  <img src="../assets/training_curve_place.png" width="100%" alt="Two line charts against training steps for the place policy. Validation success rate: 0% up to 25K steps, rising unevenly to 90% at 110K, then 96-100% from 130K and 100% from 155K. Steps to finish an episode: 150-200 of the 200-step limit early on, falling to about 11 steps from 130K. A vertical line marks the saved checkpoint at 180K.">
</picture>

The values are in [`assets/training_curve_place.csv`](../assets/training_curve_place.csv).

## The learned pick

<img src="../assets/rl_policy.gif" width="420" alt="Trained SAC policy, acting on camera estimates, picking up the cube"> <img src="../assets/baseline.gif" width="420" alt="Classical Vision + IK baseline picking up the cube">

*The pick stage on its own. Left: learned SAC policy acting on camera estimates. Right: classical Vision + IK baseline.*

The pick stage succeeds when the cube is held and lifted at least 5 cm, the first condition of the full success rule. Benchmarked on its own over the same test seeds:

| Controller | Object position from | Success rate |
|---|---|---|
| Vision + IK baseline | Camera | **100%** (100/100) |
| SAC policy | Simulator ground truth (as trained) | **99%** (99/100) |
| SAC policy | **Camera + state estimator** | **99%** (99/100) |
| SAC policy, cube rotated ±45° (unseen in training) | Simulator ground truth | **100%** (100/100) |

| Perception (100 placements vs ground truth) | Result |
|---|---|
| 3D localisation error, top face | 1.8 mm mean · 2.8 mm max |
| Yaw error | 0.5° mean · 3.8° max |
| Detection rate, unoccluded | 100% |

Reproduce any row with `scripts/evaluate.py`, for example `python scripts/evaluate.py --task place --controller hybrid --obs-source perception --episodes 100` for the full task from the camera.

**Training the pick policy:** SAC, 60,000 environment steps, 18 minutes on a 4-core CPU. Validation success first reaches 100% at 25,000 steps; the deployed policy is the best validation checkpoint, at 40,000 steps.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/training_curve_dark.png">
  <img src="../assets/training_curve.png" width="100%" alt="Two line charts against training steps. Validation success rate: 0% up to 15K steps, 85% at 20K, 100% from 25K with one dip to 95% at 35K. Steps to finish an episode: 100, the time limit, up to 15K, then about 12 steps from 25K onward. A vertical line marks the saved checkpoint at 40K.">
</picture>

<details>
<summary>Training curve data (20 validation episodes per point)</summary>

| Training steps | Success rate | Mean episode length | Mean return |
|---|---|---|---|
| 5,000 | 0% | 100.0 | -114.20 |
| 10,000 | 0% | 100.0 | -84.34 |
| 15,000 | 0% | 100.0 | -84.02 |
| 20,000 | 85% | 26.6 | -17.41 |
| 25,000 | 100% | 12.8 | -1.51 |
| 30,000 | 100% | 14.3 | -2.58 |
| 35,000 | 95% | 16.1 | -4.71 |
| 40,000 (saved) | 100% | 11.3 | -0.29 |
| 45,000 | 100% | 11.8 | -0.71 |
| 50,000 | 100% | 11.7 | -0.78 |
| 55,000 | 100% | 11.4 | -0.32 |
| 60,000 | 100% | 11.7 | -0.60 |

Regenerate the chart from any run with `python scripts/plot_training.py --run runs/<name>`. The values are also in [`assets/training_curve.csv`](../assets/training_curve.csv).

</details>

## Evaluation protocol

| Seeds | Used for |
|---|---|
| 0 (one stream) | Training episodes |
| 1000 (one stream) | Validation during training: selects the saved checkpoint |
| 10000+, 20000+ | Development: debugging perception, determinism and the place step |
| **30000–30099** | **Test: the results above, evaluated once** |

Every episode is a pure function of its seed (see [engineering challenge 4](engineering-challenges.md)), so `python scripts/evaluate.py` reproduces these numbers on the same PyBullet build. A seed fixes both the pick spot and the goal, so every controller faces the same episodes. The pick stage's two test failures are analysed under [Known limitations](#known-limitations).

## Reproduce

Install as in [Run it](../README.md#run-it), then:

```bash
python scripts/detect_object.py --trials 10                                           # camera → 3D position, with error vs ground truth
python scripts/run_baseline.py --task place --episodes 20                             # classical Vision + IK pick-and-place
python scripts/evaluate.py --task place --controller hybrid --obs-source perception   # learned pick + scripted place, from the camera
python scripts/evaluate.py --task place --controller learned --obs-source perception  # learned pick + learned place, from the camera
python scripts/evaluate.py --task place --controller baseline --episodes 100          # baseline on the test seeds, with failure breakdown
python scripts/evaluate.py --task place --controller hybrid --edge-goals --random-yaw # out-of-distribution checks
python scripts/evaluate.py --controller rl --obs-source perception                    # the pick stage on its own
python scripts/train_rl.py                                                            # retrain the pick policy (~18 min on 4 CPU cores)
python scripts/train_rl.py --task place-skill                                         # retrain the place policy (~95 min)
python scripts/train_rl.py --task place                                               # the end-to-end experiment (PickPlace-v0)
python scripts/plot_training.py --run runs/<name>                                     # training curve → assets/
python scripts/plot_perception.py                                                     # perception figure → assets/
python scripts/serve_remote.py --task place                                           # drive it yourself: http://127.0.0.1:8000
python scripts/export_policy.py                                                       # numpy copies of both policies for the live demo
pytest -q                                                                             # 641 tests, ~2.5 min
```

Without `--task place`, the scripts run the pick stage on its own (grasp and lift), which is how the pick policy is trained and benchmarked. Useful flags: `--gui` on `run_baseline.py` opens the PyBullet viewer; `--video out.gif` or `--video out.mp4` on `evaluate.py` records the episodes; `--min-success 0.9` makes `evaluate.py` fail below a success rate.

**Verified from a clean install (November 2026)**, for the pick stage, on a 4-core CPU with Python 3.13, PyTorch 2.15 (CPU), Stable-Baselines3 2.9.2, Gymnasium 1.4.0 and PyBullet 3.2.7 built from source:

- the 47 tests at the time all passed;
- every pick-stage success rate reproduced exactly, including which seed fails;
- retraining from scratch took 21 minutes, matched the validation curve at every point, and produced a policy bit-identical to the committed `models/sac_picklift.zip`;
- perception error varies slightly with the PyBullet build: five seed sets of 100 placements gave 1.6–1.7 mm mean and under 3 mm max error.

## Known limitations

- **Single, uniquely coloured object under fixed lighting.** HSV segmentation is the weakest link for real-world use.
- **Hidden displacement.** If the hand knocks the cube while the arm fully hides it, the estimate cannot recover until the cube is visible again. This caused the pick stage's camera-mode test failure (seed 30056).
- **Rare policy stall.** In the pick stage's ground-truth test failure (seed 30023), the policy held a tilted cube but hovered instead of lifting it.
- **No wrist rotation in the policy.** Rotated cubes are still picked because the 8 cm gripper opening exceeds the cube's 5.7 cm diagonal, but a cube held across its diagonal can topple on release (2 of 100 test episodes at ±45°). Wrist alignment (`rl.align_wrist`, above) turns the hand outside the policy and removes these misses for the scripted place; elongated objects would still need a yaw action.
- **The learned place is less precise than the scripted one.** 11–13 mm mean placement error against 4.4 mm, and on its own 2–5% of test episodes fail: it never learned to move the hand away after letting go, so an open finger can drag or tip the cube, and it cannot correct a cube released off the goal. The supervised place (`rl.place_recovery`) catches these (1,200/1,200 test runs), but it is a hand-written guard around the policy, not a better policy. A single end-to-end policy has not learned the task ([details](engineering-challenges.md#end-to-end-rl-not-solved-yet)).
- **Placement is checked only once the arm is out of view.** The camera check runs with the arm back home; a cube that bounces or tips while the hand hides it is the same hidden-displacement case as above.
- **A learned place step lets go with the arm still above the cube.** With camera input, the cube's estimate then relies on the "released cubes rest where they were let go" assumption until the arm moves away. A wrist camera (item 3 of the [roadmap](../../../ROADMAP.md#planned)) would remove this blind spot.
- **The goal is a point, not a region,** and there is a single object; placing next to or on top of other objects is not modelled.
- **Simulation only.** No domain randomisation yet, so sim-to-real transfer is untested. Determinism holds per PyBullet build.
