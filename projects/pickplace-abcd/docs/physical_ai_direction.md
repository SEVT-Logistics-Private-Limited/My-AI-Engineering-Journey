# Next direction: Physical AI (lead's input, 16 Dec 2026)

Status: **Stages 0 and 2 done, Stage 1 proposed (waiting for the lead).** Nothing here changes the release path. Phase 9 passed on
18 Dec 2026 ([results](results.md#phase-9-the-planner-sides-release)). Stage 1: the
[decision record](stage1_decision_record.md) is drafted with our recommended answers and waits for the lead's
sign-off. Stage 2 (no cost) was started ahead of that sign-off at the user's request; it fixes none of the Stage 1
decisions ([stage2_data.md](stage2_data.md)).
Full plan with steps and exit gates: *Physical_AI_Staged_Plan.pdf* (16 Dec 2026, draft for discussion with the lead).

## What the lead asked for

1. **Close the current release first.** Rekha applies the S4 patch, runs the self-check and CI, and approves spec v2.1 jointly with us. She tags `planner-v2.1.0`. We then run the Phase 9 gate on seeds 86600–87943 (target 1,200/1,200 moves, 144/144 refusals).
2. **Then move towards a learned Vision-Language-Action (VLA) stack** ("Aktoria / Physical AI" pattern). It records robot data in the Hugging Face LeRobot format (MP4 + Parquet + `meta/`). It logs human takeover corrections DAgger-style, with a 2 s pre-roll, `is_intervention` and `failure_stage`, and oversamples them 3–5× in training. It uses a wrist camera and relative end-effector delta actions. It moves to Real-to-Sim-to-Real: Isaac Lab, 3D Gaussian Splatting scans and SkillGen/MimicGen. Later it adds UMI handheld capture and fine-tunes a VLA (SmolVLA, OpenVLA, π₀ or GR00T).
3. **Target use case (simulation first, hardware later).** A wheeled **mobile manipulator** drives from a living room to a kitchen. It gets past randomly spawned obstacles, with a human taking over when it stalls, and picks items from the counter. The proposed stack:
   - NVIDIA Isaac Sim / Isaac Lab
   - SimReady or RoboCasa scenes
   - Nav2 (ROS 2) for navigation and cuRobo for arm motion
   - Isaac Lab teleop (keyboard / SpaceMouse / XR)
   - LeRobot export, and a VLA such as GR00T or π₀
   - Cameras: head RGB-D + wrist RGB
   - Actions: base velocity (vx, vy, ωz) + 6-DoF arm delta
   - Failure stages extended with `navigation`

   He asked two questions: which **robot configuration** (arm type, base, gripper or hand), and which **GPU** (workstation or cloud).

## Our agreed reading (corrections to keep)

- **F1–F12 are not runtime checks.** They are the 12 bug records in [failures.md](failures.md), and 4 of them were test issues. The runtime hooks are the recovery detectors: narrow hold, place check, push-over, re-seat, let-go and carry contact.
- **Takeover is not triggered on every detection.** The bounded automatic recoveries are why we reach 0 failures. A human takes over when the retries run out (safe stop), when the operator asks, or in a deliberate fault-injection data run.
- **Action format.** Our policies act in 4-D `[dx, dy, dz, gripper]` at 24 Hz (240 Hz physics, 10 substeps). Store both the native action and a unified 6-DoF end-effector delta + gripper, computed from forward kinematics so that scripted turns and swings are covered.
- **GPU.** Isaac Sim needs an **RTX** GPU (RT cores). A100/H100-class GPUs suit training, not Isaac Sim rendering; check NVIDIA's current requirements. This cloud container has no GPU.
- **HDF5 vs LeRobot.** Isaac Lab's own recorders write HDF5, so plan a LeRobot converter and check the current release.
- **Nav2.** It runs through Isaac Sim's ROS 2 bridge. Start with a simpler planner, and add Nav2 once the task loop works.
- **Real hardware is not "zero changes".** Plan for calibration, latency work and real-data fine-tuning.

## Reusable assets

- The zero-failure gate method and the stage labels.
- The per-tick `on_step` hook in `executor.py` / `chain.py` / `motion.py`, for the recorder.
- v10 teleop (`teleop.py`: same 4-D action as the policies) and the Watch-the-AI takeover. Reuse them by import; never edit v10.
- Plan Spec v2.1, extended with a `NAVIGATE_TO` step.
- Fault injection from the regression tests.

## Candidate robot sources (from the user, 18 Dec 2026)

The robots we are looking at. Use them once Stage 1 decision 2 (the robot) is signed; nothing waits on them before that.

| Repository | What it gives us | Simulator |
|---|---|---|
| [google-deepmind/mujoco_menagerie](https://github.com/google-deepmind/mujoco_menagerie) | Curated, tested robot models (arms such as the Panda and UR, mobile bases, Unitree legged robots and humanoids) | MuJoCo |
| [robot-descriptions/robot_descriptions.py](https://github.com/robot-descriptions/robot_descriptions.py) | One Python import that loads URDF / MJCF robot models from many sources, Menagerie included | Any (URDF or MJCF) |
| [unitreerobotics/unitree_mujoco](https://github.com/unitreerobotics/unitree_mujoco) | Unitree robots in MuJoCo through the same control interface as the real robots (sim-to-real path) | MuJoCo |
| [unitreerobotics/unitree_rl_gym](https://github.com/unitreerobotics/unitree_rl_gym) | Reinforcement-learning training for Unitree legged robots and humanoids, with a MuJoCo sim-to-sim check | Isaac Gym, MuJoCo |

Before using them, take these to the lead with the Stage 1 record:

- **Robot type.** Decision 2 recommends one 7-DoF arm + parallel-jaw gripper on a **wheeled** base. Unitree's robots are **legged** (quadrupeds) and **humanoids**. Choosing one changes decision 2 and adds walking and balance: more data, more failure modes and a new safety concern (falls), which needs its own stage label and limits in code.
- **Simulator.** Three of the four are MuJoCo-based; the staged plan uses Isaac Lab. MuJoCo runs on a CPU, so a MuJoCo route could start Stage 3-style bring-up with no GPU cost; Isaac Lab needs an RTX GPU. A real cost option, and the lead's call (decisions 3 and 6).
- **Licences.** Each model carries its own licence (Menagerie lists one per robot). Check it before copying a model into this repository; prefer loading it as a dependency.

## Staged plan (each stage gated; money only after the previous gate)

| Stage | Goal | Needs |
|---|---|---|
| 0 | Close Phase 9 (**done**, 18 Dec 2026) | Planner release |
| 1 | Decision record with the lead: goal, robot, compute, navigation stack, success measures, budget (**drafted, proposed**: [record](stage1_decision_record.md)) | Lead sign-off |
| 2 | Simulator-independent foundations, proven in PyBullet. 2.1 LeRobot schema, mobile-ready; 2.2 recorder (300/300 bit-identical on vs off, replay 300/300, wrist camera); 2.3 takeover switch, safety-filtered; 2.4 small expert dataset (**done** 18 Dec 2026: record 300/300, takeover 300/300, dataset 144/144; [stage2_data.md](stage2_data.md)) | No cost |
| 3 | Isaac Lab bring-up on ABCD (known task): 12 × 300 parity gate, recorder and takeover adapters, throughput | RTX machine |
| 4 | Mobile use case: robot, two-room scene, obstacle spawner, labelled triggers, scripted-expert gate, 50–100 assisted episodes, Mimic | RTX machine |
| 5 | Learned policy (start small: SmolVLA / Diffusion Policy / ACT): DAgger rounds, measured against the expert | Training GPUs |
| 6 | Digital twin (3DGS) and real-robot pilot | Exco approval (scope change: the release is simulation-only) |

Principles:
- The scripted pipeline stays as expert, baseline and fallback.
- Safety limits stay in code.
- Learned success is reported as measured.
- New work goes on separate branches; the release path stays frozen.
- Training data comes from tuning seeds only.

## Open decisions (Stage 1)

1. Goal: demo, research, or a path to a product?
2. Target robot: arm, base, gripper or hand? We recommend a single arm + parallel-jaw gripper first.
3. Compute: an RTX workstation or cloud RTX VMs for Isaac Sim, plus training GPUs.
4. Navigation: Nav2 from day one, or a simple planner first?
5. Success measures for learned parts, and the budget per stage.

Next step: the lead signs the [Stage 1 record](stage1_decision_record.md) (or changes it). Stage 3 needs an RTX machine and starts only after that sign-off.
