# Roadmap

[Home](README.md)

Status as of 2 January 2027. Project limits are listed in each write-up: [Vision-RL Pick-and-Place](projects/vision-rl-pickplace/README.md#limits-and-next-steps), [Pick & Place ABCD](projects/pickplace-abcd/README.md), [House Fetch](projects/house-fetch/README.md) and [Yodha](projects/telugu-voice-assistant/README.md#limits-and-next-steps); Yodha's detailed plan is in its [implementation repository](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson#roadmap).

## Quality bar: zero failures

Every project from now on, in simulation and on hardware, aims for **100%: not a single failure left unexplained or unfixed.** Since no test can prove "never fails", the bar is these five rules:

1. **Zero failures on the release test set.** One failure blocks the release until it has a root cause, a fix and a regression test that reproduces it. "Rare" or "flaky" is not a root cause.
2. **Enough trials to back the claim.** Zero failures in *n* runs bounds the true failure rate below 3/*n* (95% confidence). To claim under 1%, run 300 in a row with no failure; under 0.1%, 3,000. 199/200 is not a pass, and neither is 100/100 alone for a hardware claim.
3. **No silent failures.** Every run ends as *success*, *recovered* (a check caught a problem and a retry fixed it) or *safe stop* (the system stops and says why). A wrong result reported as success must never happen. Safe stops count against the 100% and are fixed like failures.
4. **Check every step, then recover.** Each step verifies its own result before the next one starts: plan checked, block seen, block in hand, block in zone. On a failed check the step re-observes and retries, then stops safely. A learned skill that cannot reach 100% ships behind a verified fallback. Learned pick + scripted place is 300/300 in every condition; the fully learned controller reaches 300/300 only behind its place supervisor (`rl.place_recovery`), which re-picks and re-places a missed cube.
5. **Every failure gets a label and a test.** Labels are `plan`, `perception`, `grasp`, `place` (robot), or the equivalent stage for Yodha (speech-to-text, retrieval, answer, speech). Each fixed failure becomes a test in CI, so it cannot come back.

**Where we stand against it:**

| Result | Meets the bar? | To close it |
|---|---|---|
| Learned pick + scripted place, camera: 100/100 | Yes: 300/300 in a row in every condition (camera, ground truth, rotated, edge goals), with the release switches on | Done: `scripts/verify_release.py` |
| Fully learned, camera: 98/100 | Yes with the supervised place on: 300/300 in every condition (camera, ground truth, rotated, edge goals), test and development seeds; 290–292/300 without it | Done: `rl.place_recovery` (on by default since the enhancements): the skill opens only low, then the arm rises straight up, checks the cube at rest and places it again if it missed |
| Instructions: 199/200 | Yes with grasp recovery on: 500/500 (sets A and B, 300 new) | Done: `executor.grasp_recovery` (on by default since the enhancements) |
| Rotated cube ±45°: 98% (2 toppled) | Yes with wrist alignment on: 300/300 from the camera | Done: `rl.align_wrist` (on by default since the enhancements) |
| Trained planner: 35/35 shared cases | Yes: 300/300 held-out cases and 200/200 instructions, 535 in a row with no mistake (under 0.6%) | Done: `run_plan_fixtures.py --cases`, measured in Colab on the live weights |

**Final verification after the fixes.** Each fix is measured on what it changes, but later fixes can move earlier results. Once the last open fix is merged, the whole matrix runs again with the final code and the release switches on, 300 in a row per condition: pick, the scripted baseline, learned pick + scripted place and fully learned, from the camera and from ground truth, flat, rotated and edge goals, plus the instructions. One command does it: `python scripts/verify_release.py` in the [pick-and-place project](projects/vision-rl-pickplace/). Any miss goes back to rule 1; only a clean run marks the steps done.

**Hardware adds one rule:** no collision, no dropped object, no motion outside the workspace, ever. These are safety limits enforced in code: joint and workspace limits, a speed cap and an emergency stop. They are not success rates.

## Done

| Area | Work |
|---|---|
| **Yodha** | Telugu voice assistant v10.1, in production on Azure: Telugu-first retrieval over the vehicle manuals (currently switched off in the live deployment), three-model LLM fallback, token streaming with sentence-by-sentence speech, sign-in and rate limiting, tests before every deployment |
| **Telugu language model** | A 25M-parameter GPT-style model trained from scratch on 50,000 Telugu sentences, plus a conversational fine-tune |
| **GPU scaling study** | The same model trained at sizes from 984 parameters to 3.07 billion, to find how large a model a Jetson Orin Nano and an A100 can train |
| **Vision-RL Pick-and-Place** | Simulation prototype: camera perception, state estimation, a learned SAC pick and a planned carry and place, plus a fully learned controller. After the [enhancements](projects/vision-rl-pickplace/README.md#enhancements-before-and-after), all 12 test conditions pass 300/300 on fresh test seeds (3,600/3,600, 0 failures); the first release had 98% fully learned and 199/200 instructions. 775 tests in CI, plus regression gates; live, with a simulation for each visitor (up to 10 at once) |
| **Live robot demo** | The simulation runs on Azure and anyone can drive the arm from a browser: a full-width 3D view drawn in the browser (a video stream as fallback), keyboard and touch controls, and **Watch the AI**, where the learned policies pick and place the cube from the camera, live ([remote control](projects/vision-rl-pickplace/docs/remote-control.md)) |
| **Language instructions** | Type *"put the red block in the blue zone"*: a separate trained 551M-parameter Transformer planner turns it into a checked `FIND → PICK → PLACE → END` plan and the arm carries it out; a rule planner answers if it is down; 300 of 300 instructions end in the right zone after the enhancements (199 of 200 in the first release) ([instructions](projects/vision-rl-pickplace/docs/instructions.md)) |
| **Engineering notes** | All 34 topics in the [notes](docs/README.md), each with a Mermaid flow diagram, a runnable Python example and a section linking it to the code of the projects; CI runs every example and renders every diagram |
| **Pick & Place ABCD** | The robot at four stations, moving a block between any two of them from a typed sentence. Every gate passed with 0 failures: full chain 7,200/7,200 (12 station pairs × 300, flat and rotated), release run 3,000/3,000 in a row, the planner service on held-out sentences 1,200/1,200 moves and 144/144 refusals, web demo 300/300, driving by hand 300/300. Live on Azure (v9, a robot for each visitor; the shorter turn wherever the arm can), typed commands or driving by hand on a laptop, phone or gamepad. 0 open failures and every test passing (692/692 in CI; the real-browser check 54/54; 10 visitors at once, a robot each, 330/330 commands and 330/330 hand-drives, 33/33 and 33/33 on the live link): the 25 problems found during development are all fixed, each with a regression test ([results](projects/pickplace-abcd/docs/results.md), [failures](projects/pickplace-abcd/docs/failures.md)) |
| **Physical AI, Stage 2** | Simulator-independent data foundations in PyBullet: a LeRobot-format recorder (300/300 bit-identical), a safety-filtered takeover switch (300/300) and a small expert dataset (144/144) ([direction](projects/pickplace-abcd/docs/physical_ai_direction.md)) |

## In progress

| Area | Work |
|---|---|
| **Farm Robot** | House Fetch's robot drives through a simulated okra field, photographs and scores every plant that a typed sentence asks for, and sends the results to Farmora, our web app for farms. The field is built, and the robot drives through it without a failure; next it takes the photos ([status](projects/farm-robot/ROADMAP.md)) |
| **House Fetch** | A robot on wheels fetches blocks through a two-bedroom house, from typed sentences or driven by hand. Finished in simulation: the newest version passed all its release tests, 24,523/24,523 with 0 failures, among them the joint test with our own planner, a 551M-parameter model trained in five rounds on Google Colab ([results](projects/house-fetch/docs/results.md)). [Online](https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/) since 29 December 2026, with the trained planner since 30 December and in its newest version since 31 December ([status](projects/house-fetch/ROADMAP.md)) |
| **Physical AI, Stage 1** | The lead's direction (16 December 2026): a staged move to a learned (VLA) robot stack and a mobile-manipulation use case in Isaac Lab. The Stage 1 [decision record](projects/pickplace-abcd/docs/stage1_decision_record.md) (goal, robot, compute, budget) is proposed and waits for the lead's sign-off; nothing paid starts before it |
| **Edge compression for Yodha** | A Telugu LoRA fine-tune of a pretrained 3B model, then ternary quantisation-aware training, so the assistant can run offline ([code](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson/tree/main/compression)) |

## Planned

### Projects

| Project | Next steps |
|---|---|
| **Yodha** | A retrieval evaluation set, with the knowledge base defined as infrastructure-as-code · replace the hosted LLM with the compressed Telugu model · run offline on a Jetson Orin Nano |
| **Physical AI (Stages 3–6)** | After the Stage 1 sign-off: Isaac Lab bring-up on ABCD with a 12 × 300 parity gate (needs an RTX machine) · a mobile use case with a scripted expert · a learned policy (SmolVLA, Diffusion Policy or ACT) measured against the expert · a digital twin and a real-robot pilot (needs Exco approval) ([staged plan](projects/pickplace-abcd/docs/physical_ai_direction.md#staged-plan-each-stage-gated-money-only-after-the-previous-gate)) |
| **Vision-RL Pick-and-Place** | Domain randomisation (friction, mass, lighting, camera pose) · learned detection for cluttered scenes · a wrist camera · visual RL from pixels · an end-to-end learned pick-and-place policy (goal-conditioned, Hindsight Experience Replay) · ROS 2 nodes, then a real arm ([toward a real arm](#toward-a-real-arm)) |

### Toward a real arm

From reader feedback (December 2026): keep the split between the checked plan and the learned skills on hardware, and know *why* each run fails, because a real camera and real contact will fail in ways the simulation does not.

**What the simulation said before the enhancements.** The one miss in the [200 instructions](projects/vision-rl-pickplace/docs/instructions.md#measured) was a grasp, not the plan or the camera: the learned pick's first grasp pushed the block against the hand and its retry missed. Those runs used the rule planner, so they measure the arm, not the trained planner. The 2 misses in the fully learned 98% were in the place step; over 400 episodes the learned place's 17 misses were 6 not released, 5 toppled, 4 missed the goal and 2 left the workspace ([results](projects/vision-rl-pickplace/docs/results.md#pick-and-place)). Each of these was root-caused and fixed: every condition is now 300/300 ([before and after](projects/vision-rl-pickplace/README.md#enhancements-before-and-after)).

| Step | Work | Status |
|---|---|---|
| **1. Keep the split** | The plan stays a checked `FIND → PICK → PLACE → END` contract; on a real arm the skills behind it change, the contract and its checks do not | In place, in both robot projects |
| **2. One failure label per run** | Every run ends with one cause: `plan` (wrong or refused plan), `perception` (block not found, or estimate off by more than the grasp can absorb), `grasp` (missed, slipped, pushed the block), `place` (not released, toppled, missed the zone). Recorded in `evaluate_instructions.py`, `evaluate.py` and the live page's episode log, so sim and hardware numbers break down the same way | Done |
| **3. Re-measure the 200 with the trained planner** | `evaluate_instructions.py --planner-url`, so the `plan` row measures the 551M model, not the rules | Plans done: 200/200 from the trained planner ([measured](projects/vision-rl-pickplace/docs/instructions.md#measuring-the-trained-planner)); the robot runs used the rule planner |
| **4. Stress the simulation first** | Randomise lighting, block colour and texture, camera pose, image noise and latency (`perception`); friction, block mass and size, finger pad compliance (`grasp`, `place`). Report the results under each, by failure label | Planned |
| **5. Grasp recovery** | Detect a pushed or slipped block (gripper width, the camera after lifting) and re-locate it before the retry, rather than retrying blind | Done: `rl.pick_recovery` and `executor.grasp_recovery` |
| **6. On the arm** | The same held-out protocol and failure labels on the real setup, starting with fixed lighting, then varied lighting and surfaces; compare each label with the simulation to see where the gap is | Planned; see Physical AI, Stage 6 |

Each stage is a gate under the [quality bar](#quality-bar-zero-failures). Every simulation stress condition reaches 300 runs in a row with no failure before hardware starts. On the arm, each condition (fixed lighting, then varied lighting, then varied surfaces) reaches 300 in a row before the next one starts.

### Learning topics

| Area | Topics |
|---|---|
| **Audio** | How sound becomes numbers · Speech to text and text to speech |
| **Computer basics** | Digital logic design (DLD) · Operating system and kernel · High-level vs low-level languages · Embedded systems |
| **Programming** | Python · C and C++ · Java |
| **AI** | Open models (DeepSeek, Llama, Qwen) · Tools and skills for LLMs · AI agents and automation · RPA (Robotic Process Automation) |
