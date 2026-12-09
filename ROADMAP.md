# Roadmap

[Home](README.md)

Status as of December 2026. Project limits are listed in each write-up: [Vision-RL Pick-and-Place](projects/vision-rl-pickplace/README.md#limits-and-next-steps) and [Yodha](projects/telugu-voice-assistant/README.md#limits-and-next-steps); Yodha's detailed plan is in its [implementation repository](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson#roadmap).

## Done

| Area | Work |
|---|---|
| **Yodha** | Telugu voice assistant v10.1, in production on Azure: Telugu-first retrieval over the vehicle manuals (currently switched off in the live deployment), three-model LLM fallback, token streaming with sentence-by-sentence speech, sign-in and rate limiting, tests before every deployment |
| **Telugu language model** | A 25M-parameter GPT-style model trained from scratch on 50,000 Telugu sentences, plus a conversational fine-tune |
| **GPU scaling study** | The same model trained at sizes from 984 parameters to 3.07 billion, to find how large a model a Jetson Orin Nano and an A100 can train |
| **Vision-RL Pick-and-Place** | Simulation prototype: camera perception, state estimation, a learned SAC pick and a planned carry and place: 100% pick-and-place success from the camera on 100 held-out tests (99% for the learned pick alone); with a learned place as well, 98% fully learned; 641 tests in CI |
| **Live robot demo** | The simulation runs on Azure and anyone can drive the arm from a browser: a full-width 3D view drawn in the browser (a video stream as fallback), keyboard and touch controls, and **Watch the AI**, where the learned policies pick and place the cube from the camera, live ([remote control](projects/vision-rl-pickplace/docs/remote-control.md)) |
| **Language instructions** | Type *"put the red block in the blue zone"*: a separate trained 551M-parameter Transformer planner turns it into a checked `FIND → PICK → PLACE → END` plan and the arm carries it out; a rule planner answers if it is down; 199 of 200 instructions end in the right zone ([instructions](projects/vision-rl-pickplace/docs/instructions.md))
| **Engineering notes** | All 34 topics in the [notes](docs/README.md), each with a Mermaid flow diagram and a section linking it to the code of both projects; every diagram is rendered in CI |

## In progress

| Area | Work |
|---|---|
| **Edge compression for Yodha** | A Telugu LoRA fine-tune of a pretrained 3B model, then ternary quantisation-aware training, so the assistant can run offline ([code](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson/tree/main/compression)) |

## Planned

### Projects

| Project | Next steps |
|---|---|
| **Yodha** | A retrieval evaluation set, with the knowledge base defined as infrastructure-as-code · replace the hosted LLM with the compressed Telugu model · run offline on a Jetson Orin Nano |
| **Vision-RL Pick-and-Place** | Domain randomisation (friction, mass, lighting, camera pose) · learned detection for cluttered scenes · a wrist camera · visual RL from pixels · an end-to-end learned pick-and-place policy (goal-conditioned, Hindsight Experience Replay) · ROS 2 nodes, then a real arm ([toward a real arm](#toward-a-real-arm)) |

### Toward a real arm

From reader feedback (December 2026): keep the split between the checked plan and the learned skills on hardware, and know *why* each run fails, because a real camera and real contact will fail in ways the simulation does not.

**What the simulation says now.** The one miss in the [200 instructions](projects/vision-rl-pickplace/docs/instructions.md#measured) was a grasp, not the plan or the camera: the learned pick's first grasp pushed the block against the hand and its retry missed. Those runs used the rule planner, so they measure the arm, not the trained planner. The 2 misses in the fully learned 98% were in the place step; over 400 episodes the learned place's 17 misses were 6 not released, 5 toppled, 4 missed the goal and 2 left the workspace ([results](projects/vision-rl-pickplace/docs/results.md#pick-and-place)).

| Step | Work |
|---|---|
| **1. Keep the split** | The plan stays a checked `FIND → PICK → PLACE → END` contract; on a real arm the skills behind it change, the contract and its checks do not |
| **2. One failure label per run** | Every run ends with one cause: `plan` (wrong or refused plan), `perception` (block not found, or estimate off by more than the grasp can absorb), `grasp` (missed, slipped, pushed the block), `place` (not released, toppled, missed the zone). Recorded in `evaluate_instructions.py`, `evaluate.py` and the live page's episode log, so sim and hardware numbers break down the same way |
| **3. Re-measure the 200 with the trained planner** | `evaluate_instructions.py --planner-url`, so the `plan` row measures the 551M model, not the rules |
| **4. Stress the simulation first** | Randomise lighting, block colour and texture, camera pose, image noise and latency (`perception`); friction, block mass and size, finger pad compliance (`grasp`, `place`). Report the 98% and 100% under each, by failure label |
| **5. Grasp recovery** | Detect a pushed or slipped block (gripper width, the camera after lifting) and re-locate it before the retry, rather than retrying blind |
| **6. On the arm** | The same held-out protocol and failure labels on the real setup, starting with fixed lighting, then varied lighting and surfaces; compare each label with the simulation to see where the gap is |

### Learning topics

| Area | Topics |
|---|---|
| **Audio** | How sound becomes numbers · Speech to text and text to speech |
| **Computer basics** | Digital logic design (DLD) · Operating system and kernel · High-level vs low-level languages · Embedded systems |
| **Programming** | Python · C and C++ · Java |
| **AI** | Open models (DeepSeek, Llama, Qwen) · Tools and skills for LLMs · AI agents and automation · RPA (Robotic Process Automation) |
