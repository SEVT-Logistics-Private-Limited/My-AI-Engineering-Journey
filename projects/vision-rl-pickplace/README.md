<div align="center">

# Vision-RL Pick-and-Place

**Computer vision and robot learning for robotic pick-and-place.** A simulated Franka Panda robot arm finds a cube on the floor with a depth camera, keeps tracking it even when its own arm hides it, picks it up with a control policy learned by reinforcement learning on a standard CPU, and sets it back down at a different spot on the floor.

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/vision-rl-pickplace.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/vision-rl-pickplace.yml)
![Python](https://img.shields.io/badge/python-3.10%20%7C%203.12-2563eb)
![OpenCV](https://img.shields.io/badge/vision-OpenCV-5c3ee8)
![PyBullet](https://img.shields.io/badge/sim-PyBullet-16a34a)
![SAC](https://img.shields.io/badge/RL-SAC%20%C2%B7%20Stable--Baselines3-7c3aed)
![Gymnasium](https://img.shields.io/badge/env-Gymnasium-0f766e)

<img src="assets/learned_place.gif" width="280" alt="Fully learned: a SAC pick policy and a SAC place policy, acting on camera estimates, move the cube onto the green goal disc"> <img src="assets/hybrid_place.gif" width="280" alt="Learned SAC pick, acting on camera estimates, followed by a scripted carry and place onto the green goal disc"> <img src="assets/baseline_place.gif" width="280" alt="Classical Vision + IK baseline picking up the cube, carrying it to the green goal disc and setting it down">

*All acting on the camera. Left: fully learned (learned pick + learned place). Middle: learned pick + scripted place. Right: classical Vision + IK baseline. Real time, 24 fps.*

**100%** pick-and-place success from the camera · **98%** fully learned · **4.4 mm** mean placement error · **99%** learned-pick success · **1.8 mm** 3D localisation error · **231** tests in CI

**Try it now:** [open the live demo and drive the arm](https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/) from your browser or phone, with keyboard, touch or gamepad ([how it works](#play-it-in-your-browser)).

</div>

---

> [!NOTE]
> **Status: research prototype.** Developed and evaluated in a physics simulator (PyBullet); not yet tested on a physical robot. The path to hardware is in the [roadmap](#limitations-and-roadmap).

## Executive summary

| Area | Summary |
|---|---|
| **Challenge** | To move an object, a robot must see it, locate it precisely, grasp it reliably (including when its own arm hides it from the camera), carry it without dropping it, and set it down where it belongs. |
| **Solution** | A complete perception-to-action software stack, built and tested in simulation: computer vision locates the cube from a depth camera, a state estimator keeps tracking it through occlusion, a control policy trained by reinforcement learning picks it up, a slip-free carry sets it down at a goal spot elsewhere on the floor, and the camera confirms where it landed. |
| **Results** | 100% pick-and-place success from camera input on 100 held-out test episodes, 4.4 mm mean placement error; 98% with both the pick and the place learned; the learned pick alone succeeds 99% of the time from the camera and 100% on cube orientations never seen in training; 1.8 mm localisation error. |
| **Efficiency** | The pick policy trains in 18 minutes and the place policy in 95 minutes on a standard 4-core CPU, with no GPU and no robot hardware. |
| **Why it matters** | Pick-and-place is a core step in warehouse and logistics automation. This prototype demonstrates, without any robot hardware, the software such systems need: perception, tracking, learned control, motion planning and rigorous testing. |
| **Interactive** | Anyone can drive the arm from a browser or phone, with live video and about 0.1 s from key press to picture on the same machine; it deploys to Azure Container Apps with HTTPS and scales to zero when idle. |
| **Quality** | Every result is reproducible from its seed; 231 automated tests and continuous-integration gates on the trained policy, the full pick-and-place pipeline and the remote-control server image guard against regressions. |

## Contents

[Results](#results) · [Play it in your browser](#play-it-in-your-browser) · [How it works](#how-it-works) · [Engineering challenges](#engineering-challenges) · [End-to-end RL](#end-to-end-rl-not-solved-yet) · [Skills demonstrated](#skills-demonstrated) · [Key design decisions](#key-design-decisions) · [Quickstart](#quickstart) · [Testing and CI](#testing-and-ci) · [Project structure](#project-structure) · [Limitations and roadmap](#limitations-and-roadmap) · [Topics covered](#topics-covered-in-this-project) · [Resources](#resources)

## Results

All numbers come from **100 held-out test episodes** (seeds 30000–30099). In each one the cube starts at a random spot on the floor of a 25 × 40 cm workspace and a goal spot is drawn at least 13 cm away. These seeds were evaluated once, after development was frozen, and every controller is scored by the same [success rule](#6-success-rule).

### Pick and place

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

- **Failure breakdown, scripted place:** 2 failures in 600 test episodes, both `toppled` with the cube rotated: the policy does not turn the wrist, so a rotated cube can be held across its diagonal, and released, it settles on an edge (tilt ≈ 54°).
- **Failure breakdown, learned place:** 17 failures in 400 test episodes: 6 `not_released` (held the cube at the goal without letting go), 5 `toppled`, 4 `missed_goal` and 2 `left_workspace`, both with goals near the region's edge. No pick failed. Placement error (11–13 mm mean) is the remaining gap to the scripted place (4.4 mm). The first version of the place policy, before the precision bonus of engineering challenge 9, scored 89–90%, with 42 misses in 400 episodes.
- **Placement error** comes mostly from where the cube sits between the finger pads after the pick, which the hand cannot sense. The baseline's carry only translates it, so for the baseline a seed gives the same error with any goal.
- **Camera check:** with the arm back home, the photo agrees with the true position to about 1.8 mm on average.
- The edge band was tightened from 5 cm to 2 cm after a first run showed that most 5 cm "edge" goals were ordinary goals (two thirds of the region qualified); the controllers did not change. The camera row of the learned pick + scripted place was re-run after the estimator fix in engineering challenge 8 (before: 100%, 4.4 mm (14.1 mm)).

### The learned place

A second SAC policy learns the place step: carry the held cube to the goal, lower it and let go. It acts on the same 17-value observation as the end-to-end experiment and takes over when the learned pick has lifted the cube (`evaluate.py --task place --controller learned`).

**Training:** SAC, 200,000 steps, 95 minutes on a 4-core CPU. Every training episode starts with the cube already in hand (picked by the scripted pick): half held above the pick spot at a random hand height of 7–22 cm, which covers the learned pick's hand-over, half just above the goal, so the release and its reward are met early. Only a release from above 5 cm ends an episode as a failure; a release between 2 and 5 cm fails the success rule but does not end the episode. On success, a precision bonus of up to +25 is added, scaled from the goal centre (full) to the goal tolerance (none). Validation (50 episodes, starting from the hand-over): first successes at 30,000 steps, 90% at 110,000, 100% at 155,000; the deployed policy is the best validation checkpoint, at 180,000 steps.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/training_curve_place_dark.png">
  <img src="assets/training_curve_place.png" width="100%" alt="Two line charts against training steps for the place policy. Validation success rate: 0% up to 25K steps, rising unevenly to 90% at 110K, then 96-100% from 130K and 100% from 155K. Steps to finish an episode: 150-200 of the 200-step limit early on, falling to about 11 steps from 130K. A vertical line marks the saved checkpoint at 180K.">
</picture>

The values are in [`assets/training_curve_place.csv`](assets/training_curve_place.csv).

### The learned pick

<img src="assets/rl_policy.gif" width="420" alt="Trained SAC policy, acting on camera estimates, picking up the cube"> <img src="assets/baseline.gif" width="420" alt="Classical Vision + IK baseline picking up the cube">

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
  <source media="(prefers-color-scheme: dark)" srcset="assets/training_curve_dark.png">
  <img src="assets/training_curve.png" width="100%" alt="Two line charts against training steps. Validation success rate: 0% up to 15K steps, 85% at 20K, 100% from 25K with one dip to 95% at 35K. Steps to finish an episode: 100, the time limit, up to 15K, then about 12 steps from 25K onward. A vertical line marks the saved checkpoint at 40K.">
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

Regenerate the chart from any run with `python scripts/plot_training.py --run runs/<name>`. The values are also in [`assets/training_curve.csv`](assets/training_curve.csv).

</details>

<details>
<summary>Evaluation protocol</summary>

| Seeds | Used for |
|---|---|
| 0 (one stream) | Training episodes |
| 1000 (one stream) | Validation during training: selects the saved checkpoint |
| 10000+, 20000+ | Development: debugging perception, determinism and the place step |
| **30000–30099** | **Test: the results above, evaluated once** |

Every episode is a pure function of its seed (see [Engineering challenges](#engineering-challenges), item 4), so `python scripts/evaluate.py` reproduces these numbers on the same PyBullet build. A seed fixes both the pick spot and the goal, so every controller faces the same episodes. The pick stage's two test failures are analysed under [Limitations](#limitations-and-roadmap).

</details>

## Play it in your browser

> **Live demo: [open it and drive](https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/).** No sign-in. If nobody has used it for a while, the first visit takes about 20–25 seconds while the server wakes up: it scales to zero when idle.

Drive the arm yourself from a laptop or a phone. The simulation runs on a server
and streams live video to the page; keyboard, touch or gamepad input goes back.

**Taking turns.** One person drives at a time. Anyone else who opens the link watches the same live view and joins a line, and the status shows their place ("Watching · #2 in line"). While someone is waiting, the driver's turn lasts 3 minutes, with a countdown next to the status, then control passes to the next in line and the previous driver goes to the back. With nobody waiting, you can drive as long as you like. If your connection drops, your tab keeps its seat for 5 seconds while it reconnects.

<img src="assets/remote_keyboard.gif" width="430" alt="The browser page: live view of the arm with a heads-up display; the arm picks up the red cube and sets it down on the green goal, and a banner reads Placed on the goal"> <img src="assets/remote_touch.gif" width="430" alt="The same task on a phone in landscape: a touch stick on the left, up, down and grip buttons on the right, the live view in the middle">

*A full pick-and-place through the page: keyboard only (left, real time) and a phone's touch pad (right, 1.5× speed). A scripted player ([`browser_player.js`](scripts/browser_player.js)) drives it like a person would, from only what the page receives.*

| Where | Command |
|---|---|
| The live demo (Azure, public) | open https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/ |
| This computer | `python scripts/serve_remote.py --task place`, then open http://127.0.0.1:8000 |
| A phone on the same Wi-Fi | `TELEOP_TOKEN=<secret> python scripts/serve_remote.py --task place --host 0.0.0.0`, then open the printed link |
| Azure Container Apps (your own HTTPS link) | after `az login`: `ACR_NAME=<unique-name> deploy/deploy_aca.sh deploy` ([runbook](deploy/RUNBOOK.md): tunnels, Docker, Azure, operations) |

On Windows, run it in WSL2: PyBullet has no Windows wheels ([runbook](deploy/RUNBOOK.md#1-on-your-computer-plan-2a)). From WSL, reach a phone through a tunnel, since WSL's own address is private to the computer.

| Action | Keyboard | Touch | Gamepad |
|---|---|---|---|
| Move (forward = into the screen) | <kbd>W</kbd> <kbd>A</kbd> <kbd>S</kbd> <kbd>D</kbd> or arrows | drag the stick | left stick or D-pad |
| Up / down | <kbd>E</kbd> / <kbd>Q</kbd> | ▲ / ▼ | RT / LT |
| Open / close the gripper | <kbd>Space</kbd> | Grip | A |
| Speed: fine, normal, fast (7, 24, 72 cm/s) | <kbd>1</kbd> <kbd>2</kbd> <kbd>3</kbd> | Speed | LB / RB |
| New episode / pause / help | <kbd>N</kbd> / <kbd>P</kbd> / <kbd>H</kbd> | buttons | Back / Start |

The display shows the gripper state, whether the cube is lifted, its distance to the goal, and the height of whatever the arm holds. The height turns green with "let go" once releasing would count as setting the cube down.

```text
 Browser (laptop or phone)                         Server
┌──────────────────────────┐   WebSocket   ┌──────────────────────────────────────────────┐
│ canvas: live JPEG video  │◄── frames ────│ FastAPI + uvicorn, asyncio                    │
│ display: gripper, height,│◄── state ─────│  token, Origin check, rate limit, size cap    │
│ goal, delay, fps         │               │  rooms: one driver, spectators, turn limits   │
│ keyboard, touch, gamepad │── controls ──►│  bridge thread ◄─► worker queues              │
│ → control names          │── frame acks ►│                   ▲ ▼                         │
└──────────────────────────┘               │ simulation process, one per room, 24 Hz       │
                                           │  input + dead-man → TeleopSession → env.step  │
                                           │  → render (EGL) → JPEG → newest frame only    │
                                           └──────────────────────────────────────────────┘
```

| Measured | |
|---|---|
| Live on Azure (Central India), from a laptop | ping 26 ms, key press to frame 136 ms, 13 fps |
| Live on Azure, from a phone on mobile data | works |
| Session length on Azure | 330 s without a drop (11 fps): no cut-off for open connections |
| Waking up after scale to zero | 23 s to the first frame; 0.2 s when it is already running |
| Key press to frame, same machine | 85–100 ms median, 12 fps |
| Over a 1.6 Mbit/s link with 150 ms round trip | about 300 ms, 12 fps |
| Over a 0.4 Mbit/s link with 300 ms round trip | about 710 ms, 6 fps, and it stays there |
| Video | 480 × 360 JPEG, about 10 KB per frame, roughly 1 Mbit/s per viewer |
| Server cost | one simulation needs about one CPU core: rendering takes 45 ms per frame with the EGL renderer, 80 ms with TinyRenderer |

How it stays responsive and safe:

- **Control names, not actions.** The page sends "forward" or "up"; one tested Python function turns them into robot motion, the same for keyboard, touch and gamepad. Directions follow the camera, which faces the robot so the arm never hides the cube.
- **Let go and it stops.** The page resends what is held every 100 ms; if nothing arrives for 300 ms (a dropped connection, a hidden tab) the arm stops and the gripper keeps its grip. The page reconnects by itself, and a dropped driver keeps the seat for 5 seconds, so a network switch doesn't hand control to the next in line.
- **Newest frame only, end to end.** The simulation keeps only its latest frame, the server sends at most three a viewer hasn't acknowledged, and the page decodes only the newest. On a slow link the frame rate drops instead of the delay growing; without the acknowledgements, the 0.4 Mbit/s link's delay grew past 20 seconds within a minute.
- **Each simulation in its own process.** PyBullet's renderer would freeze the web server's event loop; a process keeps it responsive, contains crashes (the page reconnects to a new one), and frames shrink automatically when a slow CPU can't render them in time.
- **Locked down by default.** The server listens on localhost only; on a network it requires a token, and it refuses connections arriving through a tunnel without one. Cross-site pages can't connect, each client is rate-limited, and the protocol carries control names only, with no path to files or the shell.

## How it works

Each episode follows the same path, and every stage reports why it failed (`not_detected`, `grasp_failed`, `dropped_in_transit`, `released_too_high`, `toppled`, `missed_goal`, and so on):

```mermaid
flowchart LR
    A["Find<br/>camera locates the cube"] --> B["Pick<br/>learned SAC policy:<br/>reach, grasp, lift"] --> C["Carry<br/>≤ 1 cm per step,<br/>grasp checked"] --> D["Place<br/>lower; release with the<br/>cube 5 mm above the floor"] --> E["Retreat<br/>straight up,<br/>then home"] --> F["Check<br/>camera confirms<br/>where it landed"]
```

The pick runs as a closed loop at 24 Hz, with the camera and the arm's own sensors feeding the policy:

```mermaid
flowchart LR
    PER["Perception<br/>RGB-D camera, OpenCV<br/>3D localisation"] --> EST["State estimation<br/>vision + proprioception"]
    EST --> DEC["Robot learning<br/>SAC policy"]
    DEC --> CTRL["Control<br/>inverse kinematics"]
    CTRL --> ROB["Franka Panda<br/>PyBullet, 240 Hz"]
    ROB -. "camera images" .-> PER
    ROB -. "joint encoders,<br/>gripper width" .-> EST
```

The classical baseline runs the same path with a scripted pick: it takes one photo before the arm moves, while nothing hides the cube, then runs pre-grasp → grasp → lift, so it needs no state estimator.

### 1. Perception: computer vision

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/perception_dark.png">
  <img src="assets/perception.png" width="100%" alt="Three zoomed views of one camera frame. Left: the camera image with the detected top face outlined, the centroid and the orientation axis, and the estimate (0.618, 0.120, 0.040) m with 1.8 mm error. Middle: the segmentation, with the top face in blue and the side faces, rejected by the depth gate, in gray. Right: the height map from depth, with the cube 4 cm above the floor.">
</picture>

*One RGB-D frame through the real detector, zoomed on the cube. Generated by `scripts/plot_perception.py`.*

- **Camera:** an overhead RGB-D camera (320×240, 40° field of view) with explicit pinhole intrinsics `K` and extrinsics `T_world_cam`. The module consumes only `(rgb, depth, K, T_world_cam)`, the same interface a RealSense or ZED driver provides, so it transfers to hardware unchanged.
- **Segmentation:** HSV thresholding with two hue ranges (red wraps around 0), a morphological opening, and the largest contour above an area threshold. The green goal marker is ignored by construction (tested).
- **Perspective-bias correction:** the camera sees the cube's side faces as well as its top, which drags the centroid off-centre. Keeping only pixels within 1 cm of the nearest surface cut the mean error from 3.3 mm to 1.8 mm, and the max from 6.1 mm to 2.8 mm.
- **3D localisation and orientation:** the centroid and median depth are deprojected through `K⁻¹` and transformed to the world frame. Yaw comes from the minimum-area rectangle, measured in the world frame so no camera-mounting convention is hard-coded.

### 2. State estimation: vision + proprioception

Once the arm moves into view, the overhead camera alone is unreliable: the gripper partly hides the cube, and a grasped cube is invisible. `ObjectStateEstimator` combines the camera with signals any real arm has:

- **Occlusion gating:** a detection is trusted only if its blob covers at least 80% of the largest unoccluded blob seen.
- **Grasp-aware tracking:** once the fingers settle on the cube (width between face-to-face and the face diagonal, still for two frames), the estimate follows the hand through forward kinematics. Released, the cube is assumed to rest on the floor where it was let go.

### 3. Pick: reinforcement learning

| Aspect | Detail |
|---|---|
| **Algorithm** | Soft Actor-Critic (Stable-Baselines3), MLP 256×256, γ = 0.95 |
| **Observation (10)** | End-effector position · gripper width · object position · object − end-effector |
| **Action (4)** | Δx, Δy, Δz (up to 3 cm per step) · gripper open/close |
| **Reward** | −1 per step · −distance to the object · +0.25 while both fingers touch it · +10 × lift height (capped at 5 cm) · +10 on success |
| **Episode** | Success = held and lifted ≥ 5 cm, the pick condition of the success rule; time limit 100 steps (about 4 s at 24 Hz) |

The policy trains on simulator state, since rendering and processing a camera frame makes each step about 30 times slower (roughly 50 ms instead of 1.5 ms). It is then evaluated on camera estimates, which measures the perception gap instead of hiding it. A scripted expert solves the same environment through the same action interface (tested), which separates "is the task solvable?" from "did the agent learn?"

### 4. Carry and place

Once the cube is lifted, the arm carries it at lift height to above the goal, lowers it to 12 cm and then until the cube's bottom is 5 mm above the floor, opens, retreats straight up so the fingers do not drag the cube, and returns home, out of the camera's view. One photo then checks where the cube landed: the robot verifies its own result.

- **Slip-free carry:** the commanded hand target advances at most 1 cm per control tick (`move_linear`), instead of jumping straight to the final IK target at full arm force, and the grasp is checked at every tick.
- **Centred grasp:** both fingers are geared to the same opening, as on the real Franka Hand. With independent finger motors, the held cube drifted up to 2 cm between the fingers during the carry (engineering challenge 6).
- **Control from real-robot signals:** the carry uses the camera detection, joint encoders, the commanded grasp and finger contact (which a real gripper senses from its width or force). Everything else read from the simulator only scores the result.
- **Or learned:** the [learned place](#the-learned-place) does the same job as a policy, with small Cartesian steps like the pick: no planned path, no fixed release height. It is less precise (11–13 mm mean placement error) but fully learned.

### 5. Control: inverse kinematics

PyBullet's damped-least-squares inverse kinematics, with a null-space bias that lets the wrist reach the commanded yaw, drives the end-effector to Cartesian targets: small steps from the policy during the pick, straight-line moves of at most 1 cm per tick during the carry, and a joint-space move back home.

### 6. Success rule

One implementation ([`task.py`](src/pickplace/task.py)) scores every controller. Each condition closes a shortcut a controller, or a learning agent, could otherwise take:

| Condition | Default | Without it, a controller could |
|---|---|---|
| Lifted first | ≥ 5 cm while held | push or slide the cube to the goal |
| Released low | cube bottom ≤ 2 cm above the floor when the fingers let go | throw or drop it |
| Released | no finger contact for 3 control steps | hold it at the goal |
| At rest and upright | speed < 1 cm/s, tilt < 15° from the nearest face | leave it rolling or tipped over |
| On target | within 3 cm of the goal | put it anywhere |
| Moved | ≥ 10 cm from the pick spot | put it back where it was |
| In the workspace | inside the 25 × 40 cm spawn region (camera view, arm reach) | knock it out of view |

Goals are random per episode, at least 13 cm (10 cm + 3 cm tolerance) from the pick spot and 3 cm inside the spawn region, so landing anywhere within tolerance satisfies the last two rows by construction (tested). The goal is drawn right after the cube's position from the same seeded generator, so every controller gets the same pick and place spots for a seed. `place.goal_mode: any` drops the goal tolerance and keeps only the 10 cm rule.

## Engineering challenges

What broke during development, how each issue was diagnosed, and the measured effect of the fix. Every fix is covered by a test.

| # | Problem | Root cause | Fix | Result |
|---|---|---|---|---|
| 1 | Evaluation reward rose, but success stayed at 0% | **Reward hacking.** Holding the cube just below the success height earned grasp and lift bonuses every step, worth ~15 discounted, more than the one-time +10 success bonus. | A step penalty larger than the best per-step shaping reward, enforced by config validation | 0% → 100% validation success by 25k steps |
| 2 | 100% success with ground truth, **21%** with the camera | The estimate stayed on the floor while the cube was lifted, and partly hidden detections (42 of 330 px) were accepted | Camera + proprioception state estimator | 21% → 98% on development seeds |
| 3 | Estimate dragged 6 cm away during a failed grasp | **False attachment.** A corner pinch counted as a grasp. | Hold band from cube geometry, plus a finger-settle check | 98% → 100% on development seeds |
| 4 | Same seed, different outcome | **Non-deterministic resets.** Bullet keeps solver and contact caches across resets; `saveState`/`restoreState` did not clear them (verified). Trajectories diverged by up to 6 cm. | Rebuild the physics world each episode (60 ms) | Bit-identical rollouts per seed |
| 5 | Wrist reached only ~55% of the commanded rotation | The IK null-space rest pose pinned the wrist joint, and convergence checked position only | Bias the rest pose by the target yaw; check orientation too | Yaw error < 3° |
| 6 | Every cube landed ~18 mm off target, always on the gripper's closing axis | **Uncoupled fingers.** The URDF drives the two fingers with independent motors; holding the cube, both saturate at equal force, so nothing keeps the pair centred and the cube drifted up to 2 cm while carried. Re-aiming the hand from finger kinematics helped (to ~7 mm) but a second correction near the floor dragged the cube (12 mm). | Couple the fingers with a gear constraint, as on the real Franka Hand. The pick-stage benchmarks keep the original model, so their numbers are unaffected | 18 mm → 3 mm mean placement error, 100% on development seeds |
| 7 | End-to-end policy for the whole task: 0% validation success after 60k steps, no sign of progress | **Too weak a learning signal.** Progress was paid as potential differences γΦ(s′) − Φ(s). That is policy-invariant and unfarmable, but two states' values then differ only by their difference in Φ, about 50× less than with a per-step cost at γ = 0.98; the pick policy's per-step costs had learned in 25k steps. | Same staged Φ, paid every step as −step_penalty − (Φ_max − Φ): never positive, so still unfarmable; fail penalty re-derived so dropping the cube never beats trying | Occasional lifts from scratch by 40k steps (potential shaping: nothing by 60k); placement still unsolved, so the place step is scripted ([details](#end-to-end-rl-not-solved-yet)) |
| 8 | Learned place on camera input: 80% on development seeds, against 98% on simulator state | **Stale grasp offset.** Once grasped, the estimator moved the cube with the hand at the offset seen at first contact, but the coupled gripper slides the cube onto its centre line as the fingers close, so that offset went stale: the held-cube estimate was off by 5–22 mm while carrying, and the policy aimed the wrong spot | For a self-centring gripper, hold the cube on the hand's centre line (horizontal offset 0, vertical offset from contact kept); enabled only where the fingers are coupled, so the pick-stage results are unchanged | Estimate error at the hand-over mostly 1–2 mm; 16/20 → 19/20 on development seeds; 90% on the test seeds, on par with simulator state (89%) |
| 9 | Learned place: 8–10% of test episodes let go just outside the 3 cm goal tolerance (16% with edge goals) | **All-or-nothing success bonus.** +25 for any placement within 3 cm, so nothing pulled placements toward the goal centre: they spread up to the tolerance, and a tail crossed it | A precision bonus at success, up to +25, scaled from the goal centre to the tolerance (paid once, so not farmable); checkpoint chosen on 50 validation episodes instead of 20; 200k steps | Misses 42 → 4 in 400 test episodes; fully learned success from the camera 90% → 98%, mean placement error 15.6 → 12.8 mm |

Complexity was added only where measurements justified it. One estimator rule never fired in 100 development episodes, so it was removed.

## End-to-end RL: not solved yet

A single policy for the whole task was trained in `PickPlace-v0` ([`env_place.py`](src/pickplace/env_place.py)), scored by the same success rule. It has not learned to place from scratch. Splitting the task into two learned skills worked instead: run 4 is the [learned place](#the-learned-place).

| Aspect | Detail |
|---|---|
| **Environment** | Same scene, camera, estimator and 4-D action as the pick |
| **Observation (17)** | The pick observation (10) · goal position (3) · goal − object (3) · a "lifted yet" flag (1), because success depends on history the current state does not show |
| **Reward** | A staged potential Φ ≥ 0 rises through reach → grasp → lift, then carry → lower near the goal; every step pays −0.1 − (Φ_max − Φ) · +25 on success · −60, and the episode ends, if the cube is dropped from above 2 cm, topples or leaves the workspace |
| **Curriculum** | Half the training episodes start with the cube already in hand (the scripted pick as the reset): a quarter above the pick spot, a quarter just above the goal, so the release and its reward are met early. Evaluation always starts from scratch |
| **Discount** | γ = 0.98: the task takes ~30–80 steps, and γ = 0.95 looks only about 20 ahead |

Every step costs at least 0.1, so hovering at the goal never pays, and once the cube is lifted Φ ignores the grasp and the lift height, so lifting again and again or putting the cube down and picking it up again earns nothing. Each of these is a unit test, as are pushing (never lifted, never a success) and throwing (a terminal failure). Before the lift, the reward matches the pick policy's reward up to a constant. Config validation checks one more trap: the fail penalty must exceed the discounted cost of never succeeding from a lifted state, or dropping the cube to end the episode early would beat trying.

| Run | Reward | Curriculum (training only) | Steps | Validation success | What the policy learned |
|---|---|---|---|---|---|
| 1 | Potential differences γΦ(s′) − Φ(s) | 50% start in hand | 60k (stopped) | 0% | Nothing measurable: returns flat |
| 2 | Dense: −0.1 − (Φ_max − Φ) per step | 50% start in hand | 75k (stopped) | 0% | Reaches the cube and occasionally lifts it from scratch; a cube already in hand is carried to within 4 cm of the goal but never lowered |
| 3 | Dense, lowering zone 5 → 15 cm | 25% in hand + 25% just above the goal (reverse curriculum) | 120k (stopped) | 0% | Nothing measurable from scratch: returns flat. About 2% of training episodes that start just above the goal succeed, but none from a pick |
| 4 (place skill) | Dense; only drops from above 5 cm end the episode | All in hand: half above the pick spot (hand at 7–22 cm), half just above the goal | 150k | 100% from the hand-over (validation) | The place step: chained after the learned pick, 89% on the test seeds (90% from the camera) |
| 5 (place skill, deployed) | As run 4, plus a precision bonus at success (engineering challenge 9) | As run 4 | 200k | 100% from the hand-over (50 validation episodes) | Chained after the learned pick: 95% on the test seeds, 98% from the camera |

Run 2 confirmed the diagnosis of run 1 (engineering challenge 7): the dense cost learned reaching and occasional lifting, which potential shaping never did. The remaining gap appears to be the release: letting go above 2 cm is a terminal failure (−60), and the policy seems to learn to keep the gripper closed before it learns to lower first and then open (run 3's early in-hand successes, which came from random warm-up actions, disappeared once training took over). Run 3 was stopped at 120k steps because its validation curve was flat at 0% with no trend. Run 4 tested both fixes at once, a learned place skill started from a grasped cube and a softer penalty for releases between 2 and 5 cm, and it learned the place step within 110k steps; run 5 added the precision bonus. For a single end-to-end policy, likely next steps: Hindsight Experience Replay with a goal-conditioned observation, or a curriculum that hands over from these two skills.

## Skills demonstrated

| Area | In this project |
|---|---|
| **Computer vision** | RGB-D perception · HSV segmentation and contour analysis (OpenCV) · pinhole camera model with explicit intrinsics and extrinsics · depth-based 3D deprojection · perspective-bias correction · orientation estimation |
| **State estimation** | Fusing vision with proprioception (forward kinematics, gripper width) · occlusion handling · grasp detection from finger geometry |
| **Robot learning** | Gymnasium environment design · reward shaping and diagnosing reward hacking · potential-based shaping and curriculum learning · SAC with Stable-Baselines3 · validation-based checkpoint selection · held-out and out-of-distribution evaluation |
| **Robotics** | Franka Panda in PyBullet · damped-least-squares inverse kinematics with null-space control · Cartesian control · top-down grasp planning · slip-free carry and placement |
| **ML engineering** | Seed-deterministic simulation · experiment protocol with data splits · pytest · GitHub Actions with model regression gates · typed, validated YAML config |

## Key design decisions

| Decision | Why |
|---|---|
| **Learned pick; scripted or learned place** | Picking from a camera estimate is where learning pays off: the policy learns grasping behaviour from rewards and tolerates estimation error. The carry and place move a held cube to a known point, which a planned motion does precisely (4.4 mm, 100%) and verifiably; the learned place does it without a planned path (12.8 mm, 98%). Two skills, each trained from where the other leaves off, learned what one end-to-end policy did not ([details](#end-to-end-rl-not-solved-yet)). |
| **Hardware-agnostic perception interface** | Consuming only `(rgb, depth, K, T_world_cam)` keeps the vision code unchanged on a real sensor. |
| **Cartesian action space through IK** | A 4-D action is far more sample-efficient than 9-D joint control, which is what makes CPU-only training practical. |
| **Train on state, evaluate on perception** | Fast training, plus an honest measurement of the perception gap. |
| **Reward computed from true state** | The reward is a training signal, not an input, so it should not inherit perception noise. |
| **Fresh physics world every episode** | Results depend only on the seed, never on episode order. |
| **One success rule, shared by every controller** | `task.py` scores the baseline, the learned controller and the end-to-end experiment identically, and has no simulator inside, so every failure case has its own unit test. |
| **Validated configuration** | Unknown or missing keys, and reward settings that allow hovering or make failing pay, fail at load time. |

## Quickstart

Requires Python 3.10+. No GPU needed.

```bash
git clone https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey.git
cd My-AI-Engineering-Journey/projects/vision-rl-pickplace
python -m venv .venv && source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu   # CPU build
pip install -r requirements.txt
```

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
pytest -q                                                                             # 231 tests, ~45 s
```

Without `--task place`, the scripts run the pick stage on its own (grasp and lift), which is how the pick policy is trained and benchmarked. Useful flags: `--gui` on `run_baseline.py` opens the PyBullet viewer; `--video out.gif` or `--video out.mp4` on `evaluate.py` records the episodes; `--min-success 0.9` makes `evaluate.py` fail below a success rate.

**Verified from a clean install (November 2026)**, for the pick stage, on a 4-core CPU with Python 3.13, PyTorch 2.15 (CPU), Stable-Baselines3 2.9.2, Gymnasium 1.4.0 and PyBullet 3.2.7 built from source:

- the 47 tests at the time all passed;
- every pick-stage success rate reproduced exactly, including which seed fails;
- retraining from scratch took 21 minutes, matched the validation curve at every point, and produced a policy bit-identical to the committed `models/sac_picklift.zip`;
- perception error varies slightly with the PyBullet build: five seed sets of 100 placements gave 1.6–1.7 mm mean and under 3 mm max error.

## Testing and CI

- **231 tests:** config validation, camera geometry, perception accuracy, the state estimator, inverse kinematics, the baseline pipeline, both Gymnasium environments, determinism, video and figures. For the place step and the success rule: one test per placement outcome on hand-built states, goal sampling, solvability through the action API from every training start, the drop-height rule, and one test per reward hack (hovering at the goal, pushing, throwing, re-lifting, putting down and picking up again).
- **Browser remote control:** key-to-action mapping and camera-relative directions, the message protocol (invalid, oversized and stale messages), the dead-man switch, the simulation process (frame rate, frame-size budget, crash reporting), and the server through FastAPI's test client: tokens, roles and turn rotation, rate limits, the Origin and tunnel checks, flow control, idle shutdown, crash recovery, and a session with the real simulation. In a real browser (Chromium): the scripted player completes pick-and-place with the keyboard and with a phone's touch pad, plus checks for releasing keys on a tab switch, two browsers and a killed simulation.
- **GitHub Actions** on Python 3.10 and 3.12, for every change to this project: the full test suite, a baseline smoke run, **pick-and-place gates** for the baseline and the learned pick + scripted place (at least 90% on 10 episodes each) and for the fully learned controller (at least 90%), and **regression gates on the committed pick policy** (at least 90% success with ground truth and 80% with the camera), so a change that breaks the trained model fails CI. A second job checks the Azure deploy files (the Bicep templates compile, the script parses), builds the server's Docker image, waits for its healthcheck and drives the arm through it over a WebSocket (`scripts/remote_smoke.py`).

## Project structure

```text
vision-rl-pickplace/
├── config/default.yaml        Simulation, camera, perception, grasp, place and RL settings
├── src/pickplace/
│   ├── camera.py              RGB-D camera with explicit intrinsics/extrinsics
│   ├── perception.py          Segmentation, 3D deprojection, yaw, state estimator
│   ├── kinematics.py          Inverse kinematics, Cartesian control, slip-free straight-line moves
│   ├── pipeline.py            Pick and pick-and-place pipelines: Vision → IK → grasp → carry → place → camera check
│   ├── task.py                Goal sampler and success rule (pure, shared by every controller)
│   ├── env.py                 Gymnasium environment for the pick (PickLift-v0)
│   ├── env_place.py           Gymnasium environment for the whole task (PickPlace-v0)
│   ├── rewards.py             Reward math for the whole task (pure; also used by config validation)
│   ├── sim.py                 PyBullet scene with deterministic resets
│   ├── teleop.py              Human control: control names → actions, operator camera, sessions
│   ├── remote/                Browser remote control: protocol, input with dead-man switch,
│   │                          simulation process, rooms and limits, FastAPI server, JSON logs
│   ├── config.py              Typed, validated configuration
│   ├── video.py               GIF / MP4 writer
│   └── utils.py               Geometry helpers
├── scripts/
│   ├── detect_object.py       Perception demo and accuracy check
│   ├── run_baseline.py        Classical pipeline benchmark
│   ├── train_rl.py            SAC training (PPO also supported); --task lift | place
│   ├── evaluate.py            Evaluation, video recording, CI gate
│   ├── plot_training.py       Training-curve chart and CSV
│   ├── plot_perception.py     Perception figure
│   ├── serve_remote.py        Browser remote control server
│   ├── bench_stream.py        Render / encode cost per frame, per renderer and size
│   ├── slow_link.py           A slow network link for latency tests
│   ├── remote_smoke.py        End-to-end check of a running server
│   ├── browser_player.js      Scripted player: pick-and-place through the real page
│   └── viz_theme.py           Shared figure colours
├── models/
│   ├── sac_picklift.zip       Trained pick policy (best validation checkpoint)
│   └── sac_place_skill.zip    Trained place policy (best validation checkpoint)
├── web/                       The browser page: index.html, app.js, style.css (no build step)
├── deploy/                    Dockerfile, Azure Container Apps deploy script and Bicep, runbook
├── tests/                     231 tests
└── assets/                    Demo GIFs, perception figure, training curve
```

## Limitations and roadmap

**Known limitations**

- **Single, uniquely coloured object under fixed lighting.** HSV segmentation is the weakest link for real-world use.
- **Hidden displacement.** If the hand knocks the cube while the arm fully hides it, the estimate cannot recover until the cube is visible again. This caused the pick stage's camera-mode test failure (seed 30056).
- **Rare policy stall.** In the pick stage's ground-truth test failure (seed 30023), the policy held a tilted cube but hovered instead of lifting it.
- **No wrist rotation in the policy.** Rotated cubes are still picked because the 8 cm gripper opening exceeds the cube's 5.7 cm diagonal, but a cube held across its diagonal can topple on release (2 of 100 test episodes at ±45°); elongated objects would need a yaw action.
- **The learned place is less precise than the scripted one.** 11–13 mm mean placement error against 4.4 mm, and 2–5% of test episodes fail: it occasionally holds the cube at the goal without letting go, topples it, or lets go just off the goal, and it cannot correct a released cube. A single end-to-end policy has not learned the task ([details](#end-to-end-rl-not-solved-yet)).
- **Placement is checked only once the arm is out of view.** The camera check runs with the arm back home; a cube that bounces or tips while the hand hides it is the same hidden-displacement case as above.
- **A learned place step lets go with the arm still above the cube.** With camera input, the cube's estimate then relies on the "released cubes rest where they were let go" assumption until the arm moves away. A wrist camera (roadmap item 3) would remove this blind spot.
- **The goal is a point, not a region,** and there is a single object; placing next to or on top of other objects is not modelled.
- **Simulation only.** No domain randomisation yet, so sim-to-real transfer is untested. Determinism holds per PyBullet build.

**Roadmap**

1. Domain randomisation (friction, mass, lighting, camera pose) as the first step toward hardware.
2. Learned detection or instance segmentation, then point-cloud grasp poses for cluttered scenes.
3. A wrist camera or second viewpoint, to recover from hidden displacement.
4. Visual RL from pixels (an image encoder with augmentation, e.g. DrQ) to learn perception end to end.
5. Close the learned place's remaining precision gap to the scripted place (finer moves near the goal), then one end-to-end policy for the whole task, for example with Hindsight Experience Replay, which needs a dictionary observation and a reward that can be recomputed for any goal; the "was lifted" condition does not fit that format cleanly.

## Topics covered in this project

This project applies topics explained in [My AI Engineering Journey](../../README.md). Each topic page has an **"In our project"** section with the details.

| # | Topic | Used | How it is used here |
|---|---|---|---|
| 11 | [VLA](../../docs/11-vla.md#vision-rl-pick-and-place) | Partly | Vision and action are built: camera → learned policy → arm. There is no language part: the task is fixed in code, not given as an instruction |
| 13 | [ROS](../../docs/13-ros.md#vision-rl-pick-and-place) | Not yet | Runs as one Python program in simulation; each part maps to a ROS 2 node, the planned step toward a real robot |
| 21 | [Reinforcement Learning](../../docs/21-reinforcement-learning.md#vision-rl-pick-and-place) | Yes | The core of the pick: a SAC policy learns to reach, grasp and lift the cube by trial and error, guided by rewards and penalties |

## Built with

[PyBullet](https://pybullet.org) physics and its Franka Panda model · [OpenCV](https://opencv.org) · [Gymnasium](https://gymnasium.farama.org) · [Stable-Baselines3](https://stable-baselines3.readthedocs.io) with [PyTorch](https://pytorch.org) · [matplotlib](https://matplotlib.org) · [FastAPI](https://fastapi.tiangolo.com) and [uvicorn](https://www.uvicorn.org) · [Docker](https://www.docker.com) · [Azure Container Apps](https://learn.microsoft.com/azure/container-apps/)

## Resources

| Resource | Purpose |
|---|---|
| [Trained pick policy](models/sac_picklift.zip) | The deployed SAC pick checkpoint (best validation score, at 40,000 steps) |
| [Trained place policy](models/sac_place_skill.zip) | The deployed SAC place checkpoint (best validation score, at 180,000 steps) |
| [Training curve data](assets/training_curve.csv) · [place](assets/training_curve_place.csv) | The validation results behind the training charts |
| [Configuration](config/default.yaml) | Every setting: camera, workspace, success rule, rewards and training |
| [CI workflow](../../.github/workflows/vision-rl-pickplace.yml) | Tests, regression gates and the server image check, run on every change |
| [Remote control runbook](deploy/RUNBOOK.md) | Run, share through a tunnel, deploy to Azure Container Apps, roll back, rotate the token, read the logs |
| [VLA](../../docs/11-vla.md) · [ROS](../../docs/13-ros.md) · [Reinforcement Learning](../../docs/21-reinforcement-learning.md) · [Image](../../docs/04-image.md) · [Image Resolution](../../docs/05-image-resolution.md) | Related concepts, explained in this repository |

## Author and contact

**Rishi Sasanala**, sole author · [rishisasanala@gmail.com](mailto:rishisasanala@gmail.com) · part of [My AI Engineering Journey](../../README.md)
