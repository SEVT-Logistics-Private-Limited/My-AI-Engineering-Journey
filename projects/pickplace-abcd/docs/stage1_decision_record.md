# Stage 1 decision record: Physical AI direction

| | |
|---|---|
| Status | **PROPOSED**: our recommended answers, waiting for the lead's sign-off. Nothing below is decided until he signs. |
| Drafted | 18 Dec 2026 (after Phase 9 passed) |
| Context | [physical_ai_direction.md](physical_ai_direction.md): the lead's input, our agreed reading and the stages |
| Signs off | The lead (decisions 1–6); the user and Rekha as collaborators |
| Note | Stage 2 (no cost, PyBullet only) started before this sign-off, at the user's request. It fixes nothing below: its schema is robot-agnostic and mobile-ready (base actions and a `navigation` stage are already in it, as zeros or unused). |

How to sign: the lead writes **Agree** or a change in the last column. Then this file goes to status ACCEPTED with the date. Changes after that need a new record.

## Decisions

| # | Question | Options | Our recommendation | Why | Lead |
|---|---|---|---|---|---|
| 1 | **Goal** | a) demo, b) research, c) a path to a product | **b) research with a demo at each stage gate**, product decided at Stage 6 | We can measure each stage against the scripted expert (which stays as baseline and fallback). A product needs real hardware and Exco approval (Stage 6) first. | |
| 2 | **Robot** (arm, base, end effector) | single arm or two; wheeled base type; parallel-jaw gripper or hand | **One 7-DoF arm + parallel-jaw gripper on a wheeled base**, in simulation first. Pick a model that ships as a ready asset in Isaac Lab with a real counterpart. | It is the closest step from our Panda work (same skills, same action format). A hand or a second arm multiplies the data needed and the failure modes. Upgrade later if the use case needs it. | |
| 3 | **Compute** | RTX workstation; cloud RTX VMs; data-centre GPUs | **An RTX GPU for Isaac Sim** (workstation or cloud RTX VM: lead's choice on cost) **plus separate training GPUs only from Stage 5** | Isaac Sim needs RT cores; A100/H100-class GPUs suit training, not Isaac Sim rendering. Check NVIDIA's current requirements before buying. Nothing in Stages 3–4 needs training GPUs. | |
| 4 | **Navigation stack** | Nav2 (ROS 2) from day one; a simple planner first | **A simple planner first, then Nav2** once the pick-and-place loop works end to end | Nav2 runs through Isaac Sim's ROS 2 bridge: real set-up cost. One unproven layer at a time keeps every failure attributable to one stage label. | |
| 5 | **Success measures** | — | **The zero-failure method for the scripted parts** (300 in a row, stage-labelled, every failure root-caused). **Learned parts: success rate measured against the scripted expert on the same held-out seeds**, reported as measured with a 95% bound, never rounded. Safety limits (workspace, speed, joint limits, collisions, e-stop) are enforced in code, never left to a success rate. | A learned policy will not hit 0 failures early; the expert fallback keeps the system safe while it improves. | |
| 6 | **Budget per stage** | — | **No spend before the previous stage's gate passes.** Stages 0–2: no cost. Stage 3: one RTX machine for ~2–4 weeks. Stage 4: the same machine. Stage 5: training GPUs. Stage 6: needs Exco approval (the release is simulation-only). Figures to be set by the lead. | Each paid stage starts only with a passed gate and an explicit OK. | |

## What each answer unblocks

- 1 + 5 → the exit gates of Stages 3–5.
- 2 → the Stage 4 robot asset, the action layout (base vx, vy, ωz + arm delta + gripper: already in the Stage 2 schema) and the camera mounts.
- 3 + 6 → Stage 3 can start (Isaac Lab bring-up on the known ABCD task).
- 4 → the Stage 4 navigation work and when the `NAVIGATE_TO` step joins Plan Spec v2.1.

## Not decided here

- Which VLA (SmolVLA, OpenVLA, π₀, GR00T): Stage 5, after the dataset exists.
- 3D Gaussian Splatting scans and UMI capture: Stage 6.
