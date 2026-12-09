# Instructions: from words to the arm

[← Project README](../README.md) · [Results](results.md) · [How it works](how-it-works.md) · [Remote control](remote-control.md) · [Runbook](../deploy/RUNBOOK.md)

Type *"place the block in the green zone"* in the live page and watch the arm do it: the page shows the plan, then each step as the arm carries it out, with checks, clear error messages and a fallback when the planner is down.

<img src="../assets/instruction_demo.gif" width="720" alt="Animation of the page: the instruction put the red block in the blue zone is typed into the box and sent; a plan appears (Find the red block, Pick up the red block, Place it in the blue zone, Done) with a label saying the fallback planner was used; each step shows a spinner while the arm works and a tick when it is done; the red block ends inside the blue square on the floor">

*A real episode, re-rendered frame by frame from a logged browser session ([`browser_player.js --instruct`](../scripts/browser_player.js), [`render_replay.js --from-instruction --page`](../scripts/render_replay.js)). The arm moves at half speed, as in "Watch the AI".*

**On this page:** [A brain and a body](#a-brain-and-a-body) · [The plan language](#the-plan-language) · [What happens when you type](#what-happens-when-you-type) · [How a plan runs](#how-a-plan-runs) · [What the page shows](#what-the-page-shows) · [Run it](#run-it) · [Measured](#measured) · [Limits](#limits)

## A brain and a body

| | The planner (the "brain", a separate service) | This project (the "body") |
|---|---|---|
| Job | Understands language, decides *what* to do | Knows the world and *does* it |
| Input | "place the block in the green space" | A list of steps |
| Output | `FIND RED_BLOCK → PICK RED_BLOCK → PLACE GREEN_ZONE → END` | The arm moving the block |
| Knows about | words and the step vocabulary | where things are, how to grasp, whether a step worked |

The planner never moves the arm and the body never reads English. **They only talk through one agreed message: the plan** ([spec v1](../tests/fixtures/plan_spec_v1/PLAN_SPEC.md)). No code is shared between the two repositories; the only link is one setting, `PLANNER_URL`. Live, the planner is a trained [551M-parameter Transformer](https://github.com/SEVT-Logistics-Private-Limited/Robot_Planner_v2-500M-Parameter-Version) that runs as its own internal service next to the simulation. When no planner is attached or it does not answer, a built-in rule planner ([`fake_planner.py`](../src/pickplace/planning/fake_planner.py)) answers with the same API, so the body never waits for the brain.

## The plan language

| Action | Argument | Example |
|---|---|---|
| `FIND` | object | `FIND RED_BLOCK` |
| `PICK` | object (the one just found) | `PICK RED_BLOCK` |
| `PLACE` | location | `PLACE GREEN_ZONE` |
| `END` | none | `END` |

Names in v1: the object `RED_BLOCK` and the locations `GREEN_ZONE`, `BLUE_ZONE`, `PURPLE_ZONE`: three flat coloured squares on the floor (`scene.zones` in the [config](../config/default.yaml)), each 10 cm wide inside the region the place skill was trained on (the skill is accurate to about 3 cm), not overlapping, and never red, so the camera cannot mistake one for the block (checked when the config loads). The robot and the block pass through them: they are painted on the floor.

An instruction the robot cannot do ("make me tea") is an `unsupported` error, never a guessed plan. One that names something that is not in the scene ("the blue block", "the red zone") is `cannot_plan`.

The contract is three files, written by the planner's repository and copied unchanged into [`tests/fixtures/plan_spec_v1/`](../tests/fixtures/plan_spec_v1): `PLAN_SPEC.md`, `plan_schema.json`, `plan_cases.jsonl` (35 requests with their expected plans or errors) and `plan_response_cases.jsonl` (11 planner answers, valid or not), which both test suites run. Revision 2 answers the planner side's review: a plan is exactly FIND, PICK, PLACE, END (the schema enforces the order), names come from the v1 vocabulary, malformed requests are `bad_request`, and confidence is defined. A change needs both people's approval; once v1 is approved, a change bumps `spec_version`. [`planning/spec.py`](../src/pickplace/planning/spec.py) mirrors the schema in pydantic, and a test checks that the two accept and reject the same documents.

## What happens when you type

```
 Browser                 Server (web process)               Planner service (the brain)
   │ {"type":"instruct",        │                                       │
   │  "text":"place the block   │  POST /plan                           │
   │   in the green zone"}      │  {"instruction": "...",               │
   │ ─────────────────────────▶ │   "objects": ["RED_BLOCK"],           │
   │                            │   "locations": ["GREEN_ZONE", ...]}   │
   │                            │ ────────────────────────────────────▶ │  restricted to valid names
   │                            │  {"steps": [FIND, PICK, PLACE, END]}  │
   │                            │ ◀──────────────────────────────────── │  (5 s, then the fallback)
   │   {"type":"plan", ...}     │ (1) VALIDATE  real names, sensible order?
   │ ◀───────────────────────── │ (2) GROUND    block -> camera; zone -> its centre
   │                            │        │ ("plan", steps, zone)
   │                            │        ▼
   │                            │  Simulation process (worker): (3) EXECUTE
   │   {"type":"step", ...}     │     FIND   the camera sees the block
   │ ◀───────────────────────── │     PICK   learned pick policy until "lifted"
   │   {"type":"plan_done"}     │     PLACE  learned place skill, goal = the zone's centre,
   │                            │            until the block rests inside the zone
```

1. **Validate** ([`validate.py`](../src/pickplace/planning/validate.py)): every name must exist in this scene and the order must make sense: names that are not in the scene, `PICK` without a `FIND` first, `PLACE` before `PICK`, no `END` or steps after it, too many steps. A model's output is never trusted blindly; each rule has a plain-words message and a unit test. If the planner's plan fails the checks and the built-in rules can plan the same words, their plan runs instead and the page says so.
2. **Ground** ([`ground.py`](../src/pickplace/planning/ground.py)): a location becomes its zone's centre; an object becomes where the camera puts it now (`perception.py`); both must be reachable. `planning.grounding: truth` takes the block's position from the simulator instead, to tell "the planner was wrong" from "the camera was wrong" when debugging.
3. **Execute** ([`executor.py`](../src/pickplace/planning/executor.py)): each step is a skill that already exists. The place skill already takes a goal position: in "Watch the AI" it is a random spot, here it is the zone's centre.
4. **Report**: each step's result goes to the browser as it happens.

The planner is asked from the web server with `httpx.AsyncClient`, so a slow planner never freezes anyone's video. The server answers an `instruct` only from the person driving, at most one every 3 seconds, 200 characters at most.

## How a plan runs

The executor is a state machine that runs **inside the simulation loop, one control step at a time**, the way the "Watch the AI" autopilot does, so it never blocks. A new instruction starts a fresh scene (the block somewhere new, at least 13 cm from the zone, as the place skill was trained), driven by the same two learned policies as "Watch the AI".

| Step | Skill used | Success check | Time limit |
|---|---|---|---|
| `FIND` | the detector | the block is seen in 3 frames in a row | 2 s |
| `PICK` | learned pick policy | grasped and lifted at least 5 cm | 150 control steps |
| `PLACE` | learned place skill, **goal = the zone's centre** | block's centre **inside the zone**, let go, resting, upright | 200 control steps |
| `END` | none | the plan is done | |

- **Failures:** a failed step is retried **once**, then the plan stops and says which step failed and why ("I couldn't put the red block in the purple zone: it toppled over."). The checks are the success rule of the place task with the zone as the target ([`task.py`](../src/pickplace/task.py)).
- **Looking again.** A first grasp that misses often knocks the block away while the arm hides it, so the camera's estimate is stale. A retry that has to pick therefore first backs the hand out of the way until the block is seen again, then picks. On the same 100 cube positions, 2 plans failed at PICK without it and 1 with it.
- **Grasp recovery** (`planning.executor.grasp_recovery`, a release switch, on in the live demo). The 1 left was a grasp that pushed the block about 3.5 cm while the hand hid it: the camera's estimate stayed at the old spot, and the pick policy grasped at air (fingers closed to 2 mm, on nothing) until its 150 steps ran out; the retry looked again, but its grasp pushed the block again. With recovery on, fingers that close on nothing (under a quarter of the block's size apart, read from the gripper as a real arm reports it) start the same "look again" at once, with a fresh time budget and without using up the step's retry, at most `max_recoveries` (3) times per step.
- **Backing out of the view.** At the start of an instruction the arm hides the block in about 1 start in 4. `FIND` then moves the hand back towards the robot's base until the block is seen again (1–6 control steps in every one of the 10 such starts out of 40 measured). Without it, `FIND` failed on 28% of 120 plans.
- **Letting go properly.** The learned place skill sometimes opens the gripper but leaves the open hand resting against the block (it leans on a fingertip and still counts as held), then waits until time runs out. After 6 control steps of that, the hand rises until the block is free and the success check runs as usual.
- **Taking over:** any key press or touch cancels the plan and hands the controls to the person, as it does for the AI. So does the reset key, and a new instruction replaces a running one.
- **Events:** each step reports `running`, `done` or `failed`.

## What the page shows

The page gets an **instruction box** with example buttons and a **plan panel**: each step with a live icon (waiting, spinning, ✓ or ✗) and, for the place step, the zone's colour. While the planner is slow to answer, a note says *"Planner waking up…"* (a cold start of a scaled-to-zero container); when the built-in rules answered, a small *"fallback planner used"* label says so, with the reason on hover. A failed or cancelled plan says why, in words. On a phone the box sits between the view and the controls. Typing in the box never drives the arm: the keys that control it everywhere else are ignored while it has focus (the browser player checks that no control or event is sent while it types). Anyone who joins while a plan runs is caught up on it.

## Run it

```bash
python scripts/fake_planner_server.py                     # the planner API on port 8100 (the rules, as a service)
PLANNER_URL=http://localhost:8100 python scripts/serve_remote.py --task place    # open http://127.0.0.1:8000
```

Without `PLANNER_URL` the built-in rules answer inside the server. With a real planner: a Colab notebook's tunnel (`PLANNER_URL=https://<random>.trycloudflare.com`), a service on a laptop (`http://localhost:8100`), or in Azure the planner app's internal address; see the [runbook](../deploy/RUNBOOK.md#5-instructions-plan-b).

```bash
python scripts/run_plan_fixtures.py --url $PLANNER_URL --markdown mismatches.md   # the 35 shared cases, end to end; mismatches ready to file as an issue
python scripts/run_plan_fixtures.py --url $PLANNER_URL --cases tests/fixtures/plan_heldout_v1/plan_cases.jsonl   # the 300 held-out cases
python scripts/evaluate_instructions.py --planner-url $PLANNER_URL --n 200 --plan-only   # the planner alone on 200 instructions, in seconds
python scripts/remote_smoke.py --url ws://127.0.0.1:8000/ws --instruct "place the block in the green zone"
node scripts/browser_player.js http://127.0.0.1:8000/ keyboard --instruct "place the block in the green zone"
python scripts/evaluate_instructions.py --workers 4                              # the 100-instruction evaluation below
```

## Measured

[`scripts/evaluate_instructions.py`](../scripts/evaluate_instructions.py): 100 instructions (balanced over the three zones; 8 verbs, 4 ways to say "the block", 9 ways to say "in the zone", 5 politeness prefixes, "violet" for purple: most are not in the shared fixtures) × a random cube position each. Every instruction goes through the whole path of the live page: planner, checks, grounding, the executor, the learned skills and the camera, headless. It succeeds when the plan ends and the block's centre is inside the zone the instruction asked for (the simulator's own check).

| | Cube positions A (seed 40000) | Cube positions B (seed 50000) |
|---|---|---|
| **Block ends in the correct zone** | **99%** (99/100) | **100%** (100/100) |
| Failed: `plan` (wrong zone, wrong refusal, or the plan's checks) | 0 | 0 |
| Failed: `perception` (the camera never found the block, or lost it) | 0 | 0 |
| Failed: `grasp` (the pick did not lift the block, after its retry) | 1 | 0 |
| Failed: `place` (the block not left in the zone, after its retry) | 0 | 0 |
| Robot time, first step to end (median / p95) | 1.17 s / 1.46 s | 1.17 s / 1.50 s |
| Instruction to finished in the live page, at half speed (median / p95) | 2.3 s / 2.9 s | 2.3 s / 3.0 s |
| Refusals as expected (the 8 `unsupported` and `cannot_plan` fixtures) | 8/8 | 8/8 |

Every failure gets one of four stage labels, `plan`, `perception`, `grasp` or `place` ([`pickplace/failures.py`](../src/pickplace/failures.py)), here, in `evaluate.py` and in the live page's `episode_end` log, so results from the simulation and later from a real arm break down the same way ([quality bar](../../../ROADMAP.md#quality-bar-zero-failures)).

These runs use **the built-in rule planner**, so the `plan` row measures the rules, not a trained model: all 200 plans came from the fallback, and a real planner's accuracy is measured with the same script (`--planner-url`). The trained 551M planner answers all 35 shared cases correctly, and in the live page its plans run the same way (the [runbook](../deploy/RUNBOOK.md#3-azure-container-apps-plan-2b) has the live checks). What the table does show is the body: given a right plan, the arm puts the block in the zone 199 times in 200. The one failure (#88 of set A, `grasp`) is the learned pick policy missing a block that its own first grasp had pushed against the hand.

**With grasp recovery on** (`--grasp-recovery`), every instruction ends in the right zone:

| Grasp recovery on | Set A (seed 40000) | Set B (seed 50000) | 300 new instructions (seed 60000) |
|---|---|---|---|
| **Block ends in the correct zone** | **100%** (100/100) | **100%** (100/100) | **100%** (300/300) |
| Failures by stage: plan / perception / grasp / place | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 |
| Instruction to finished in the live page, half speed (median / p95) | 2.3 s / 3.0 s | 2.3 s / 3.0 s | |

500 in a row with no failure: by the [quality bar](../../../ROADMAP.md#quality-bar-zero-failures)'s rule of three, a failure rate under 0.6% (95% confidence). With recovery off, the 300 new instructions also all succeed, so they hold no case like #88: they show that recovery costs nothing elsewhere, and #88 shows what it fixes. CI runs set A with recovery on and fails on any miss. Recovery is off in the live demo until a deployment switches it on.

### Measuring the trained planner

The 35 shared cases bound a planner's error rate only below 9% (0 failures in 35, rule of three). Two larger checks measure it against the [quality bar](../../../ROADMAP.md#quality-bar-zero-failures):

- **300 held-out cases** ([`tests/fixtures/plan_heldout_v1/plan_cases.jsonl`](../tests/fixtures/plan_heldout_v1/plan_cases.jsonl), built by [`scripts/make_planner_heldout.py`](../scripts/make_planner_heldout.py) from a fixed seed and frozen; a test fails if the file and the script disagree). Same format as the shared cases: 140 plans in new wordings (16 verbs, 8 ways to say the block, 12 ways to say the zone, prefixes, suffixes, two-step phrasing, capitals), 30 with the colour synonyms the spec already uses (violet, emerald, lilac), 30 with a subset of the zones, 50 `cannot_plan` (a zone left out of the scene, a zone colour that does not exist, a block of another colour), 50 `unsupported`. No case repeats a shared case or a generated instruction word for word. The planner's training data is not visible from here, so overlap in wording is not ruled out. `run_plan_fixtures.py --cases` runs them and breaks the results down by tier; `--out` writes every answer.
- **The 200 instructions through the planner**: `evaluate_instructions.py --planner-url ... --plan-only` checks each plan (passes the checks, names the zone asked for) without the robot; without `--plan-only` the robot runs as well. With `--planner-url`, a plan-only answer from the fallback rules counts as a `plan` failure, because the planner being measured did not answer.

Checked here against the rules served over HTTP (`scripts/fake_planner_server.py`), which proves the tools, not a model:

| Rules as a service | Result |
|---|---|
| 300 held-out cases | 277/300: wording 140/140, subset 30/30, cannot_plan 50/50, unsupported 50/50, synonym 7/30 (the rules know violet, not emerald or lilac) |
| 200 instructions, plans only | 200/200, every plan from the service |
| 200 instructions, robot too, grasp recovery on | 199/200: #139 failed at `perception` (the camera fix of [engineering challenge 13](engineering-challenges.md)); with `--occlusion-check expected_blob`, 200/200 (re-run with the built-in rules, which give the same plans) |

**The trained 551M planner** (`planner-551m@v1`, the weights the live page uses), measured on 9 December 2026 in Colab, served by its own API on the CPU, as in Azure (Azure's planner app is internal-only, so it is not reachable from here or from CI):

| Trained planner | Result |
|---|---|
| 35 shared cases | **35/35** |
| 300 held-out cases | **300/300**: wording 140/140, synonym 30/30, subset 30/30, cannot_plan 50/50, unsupported 50/50 |
| 200 instructions, plans only | **200/200** |
| Answer time on Colab's CPU (median / slowest) | 1.3-1.5 s / 4.3 s (Azure's 4 vCPU: median 497 ms on the 35, [runbook](../deploy/RUNBOOK.md#3-azure-container-apps-plan-2b)) |

500 new cases in a row with no mistake: by the [quality bar](../../../ROADMAP.md#quality-bar-zero-failures)'s rule of three, an error rate under 0.6% (95% confidence), on wordings it was not tuned on (its training data is not visible here, so overlap in wording is not ruled out). To measure a new planner version, run the commands at the top of this section against it; any miss is filed on the planner's repository with `--markdown`.


Other measurements:

- Every zone × 20 random cube positions, with the real learned skills: 60/60 (in the test suite).
- In a real browser (Chromium, laptop and phone sizes): the typed instruction, the plan, each step running then done and the block inside the zone, 3–6 s from pressing Go to the plan's end on a software-rendered CPU (the arm itself works for 1.5 s of robot time, shown at half speed).
- Perception is as accurate with the zones on the floor: identical detection error with and without them, including blocks sitting on a zone (tested).
- "Watch the AI" is as good with the zones on the floor: the fully learned controller from the camera placed 94 of the 100 development episodes (seeds 20000–20099) with them drawn and 94 without, the same six episodes failing in both (the 94 matches the TinyRenderer figure in [remote control](remote-control.md#watch-the-ai)).

## Limits

- **One block, one place:** a plan is `FIND, PICK, PLACE, END` for one block and one zone. Several coloured blocks (the detector only finds red), multi-step instructions ("put the red block in green and the yellow block in blue") and stacking (`PLACE ON_<object>`, which needs a new or scripted "place on top" skill) are the next version of the spec.
- **The planner is a separate project.** This repository ships the plan format, a rule-based stand-in and everything that runs a plan; the language model ([551M-parameter Transformer](https://github.com/SEVT-Logistics-Private-Limited/Robot_Planner_v2-500M-Parameter-Version)) is built in its own repository against the same spec and attached through `PLANNER_URL`.
- **The learned skills are not perfect:** the pick policy misses about 1% of the time and the fully learned place 2–5%, as in the [results](results.md); a retry recovers most of them, and grasp recovery the pick's misses measured so far.
- **A fresh scene for every instruction:** an instruction does not continue from where the arm was.
- **Live on Azure since 7 December 2026:** the planner is a second, internal-only container app and `PLANNER_URL` points the teleop app at it; the steps and the choice between an always-on planner and scale-to-zero are in the [runbook](../deploy/RUNBOOK.md#5-instructions-plan-b).

## Code map

| Where | What |
|---|---|
| [`planning/spec.py`](../src/pickplace/planning/spec.py) | the plan spec v1 as pydantic models |
| [`planning/client.py`](../src/pickplace/planning/client.py) | async client: 5 s timeout, falls back to the rules |
| [`planning/fake_planner.py`](../src/pickplace/planning/fake_planner.py), [`fake_server.py`](../src/pickplace/planning/fake_server.py) | the rules, as a library and as a service on port 8100 |
| [`planning/validate.py`](../src/pickplace/planning/validate.py), [`ground.py`](../src/pickplace/planning/ground.py) | the checks; names to places |
| [`planning/executor.py`](../src/pickplace/planning/executor.py) | the step state machine |
| [`planning/headless.py`](../src/pickplace/planning/headless.py) | run a plan without a browser (tests, evaluation) |
| [`zones.py`](../src/pickplace/zones.py), `Scene` in [`sim.py`](../src/pickplace/sim.py), [`env_place.py`](../src/pickplace/env_place.py) | the zones: geometry, drawing, `reset(options={"target_zone": ...})` |
| [`teleop.py`](../src/pickplace/teleop.py) | `TeleopSession.start_plan`: a plan as a zone episode |
| [`remote/server.py`](../src/pickplace/remote/server.py), [`protocol.py`](../src/pickplace/remote/protocol.py), [`worker.py`](../src/pickplace/remote/worker.py) | `instruct` → planner → `plan` / `step` / `plan_done` / `plan_error` |
| [`web/plan.js`](../web/plan.js), `index.html`, `style.css` | the instruction box and the plan panel |
