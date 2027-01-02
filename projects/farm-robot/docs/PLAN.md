# Farm robot: the plan

A simulated robot that photographs and scores every plant of a breeding field, and sends the results to Farmora · version 1.1 · 1 January 2027, shortened for this public repository

> **Shortened.** Farmora is our web app for farms. How it works inside, and its tasks F0 to F8, are in the full plan: `docs/farm-robot/` in the internal repository `Twin-digital-app`. The numbers of sections and tasks are the same in both.
>
> **Found on 2 January 2027**, when the plan was compared with the code. These points count before the text below, together with [what the design review changed](design.md):
>
> | # | Found | What we do |
> |---|---|---|
> | 1 | House Fetch's `Stop` refuses four of the eight failure labels (section 7.2): `photo`, `identity`, `arm`, `upload` | the farm robot gets its own stop with its own labels, which House Fetch's runner still understands |
> | 2 | This repository is public, so its tests can't use Farmora (section 13) | on GitHub the small G3 talks to a stand-in. The real gates run with a local Farmora |
> | 3 | The farm robot imports House Fetch's code. A change there could break it unnoticed | its workflow also runs when House Fetch's code changes |
> | 4 | "Score the unscored plants" needs to know which plants have a score, already in R7 | Farmora's map tells it from task F1 on, not only from F3 |
> | 5 | House Fetch's `Where` keeps one marker for each number. Here the numbers repeat | `FieldWhere` also replaces that list, not only `look()` |
> | 6 | The stop after 3 m without a marker is not in `limited()`. House Fetch's own 6 m are in `tick()` | the farm robot gets its own check, and slows down before it |
> | 7 | House Fetch's table of allowed contacts would need 196 MB for a field with 14,000 shapes, in every process | `FieldWorld` only looks at what can be touched |
> | 8 | House Fetch's floor markers are 15 cm wide, here 12 cm | measure how exactly they are read, in R2, before G1 |
> | 9 | Odd rows are on the robot's left, even rows on its right | the photos (R3) need the arm positions for both sides |

| Item | Summary |
|---|---|
| **Goal** | Type "score rows 1 to 5 of the okra F2". The robot drives through the field, photographs every plant, and the scores arrive in Farmora's demo farm |
| **Tasks** | R0 to R14 (robot), F0 to F8 (Farmora), M1 to M3 (driving by hand), J1 to J4 (together) |
| **Cost** | Nothing until J4. Then Azure. Everything only after Rishi's OK |

## 1. How to use this plan

- Read sections 2 to 8 once. Then do the tasks in the order of section 8.
- Every task has steps and a "Done when". Start the next task only when "Done when" is true.

| Word | Meaning |
|---|---|
| **Population** | one group of plants in Farmora, for example okra F2 with 20 rows of 50 plants |
| **F2, F3 ... F7** | generations. The best plants of F2 are the parents of F3, and so on |
| **Lane** | the free strip between two rows, where the robot drives |
| **Observation** | one photo with suggested scores for one plant, as Farmora stores it |
| **Mission** | one job for the robot, from start to return |
| **Demo farm** | a farm in Farmora that holds only simulated data |
| **Gate** | a test that must pass with 0 failures |
| **Seed** | a number that fixes all random choices, so that a run can be repeated |
| **Safe stop** | the robot stops, holds still and says why |

## 2. Goal: what you should see at the end

| You do | The robot does | Farmora shows |
|---|---|---|
| type "score rows 1 to 5 of the okra F2" | drives rows 1 to 5, photographs each plant, drives home | the plan first; after your OK, progress, then 250 observations to review |
| type "score the unscored plants" | visits only plants without a score | only those plants |
| type "collect from the selected plants" | brings the tray to each selected plant and waits there | the harvest route, ticked off plant by plant |
| type "mark the selected plants in row 3" | puts a marker on the ground beside each one | which plants are marked |
| type "water row 3" | nothing | "The robot can score plants, collect from selected plants and mark selected plants." |
| press Take the controls | stops, then follows your keys | "You are driving" |
| open the 3D view | | the robot at its real place, and plants changing colour as they are done |

**A mission counts as right only if all of this is true:**

- every plant that was asked for has exactly one observation, and it belongs to **that** plant
- no other plant got one
- the robot touched no stem, stake or label
- it is home again, with the arm folded
- what it could not do is listed plant by plant, with the reason

**Not part of this plan:** a physical robot, real soil, picking, cutting and bagging by the arm, putting labels on packets, watering and spraying, plants taller than 1.2 m, other crops than okra, and sensors (IoT).

## 3. Decisions

### 3.1 Decided

| # | Decision | Value |
|---|---|---|
| C1 | Order | simulation first. No hardware before it is stable and useful |
| C2 | Simulated scores | count only in a separate demo farm. Real farms stay blocked |
| C3 | Crop | okra F2: first 100 plants (5 rows of 20), then 1,000 (20 rows of 50) |
| C4 | Spacing | 90 cm between rows, 60 cm between plants. It is a setting, not a fixed number |
| C5 | Robot and simulator | Stanford TidyBot in MuJoCo, on a normal computer, without a paid graphics card |
| C6 | Real photos | Rishi provides them. Nothing in Stages 1 to 4 waits for them |
| C7 | Quality | zero failures, as in the other projects |

### 3.2 To confirm in J1

| # | Proposal | Why |
|---|---|---|
| P1 | Plan Spec v4 as it is in `spec_v4/` | the older specs know only blocks, stations and rooms |
| P2 | Rules read the sentences first, then the trained model | it worked that way in House Fetch, and the robot side never has to wait |
| P3 | Leaves are soft, stems and stakes are not | in a real field leaves always brush the robot. Touching a stem, stake or label is a failure; touching leaves is only counted |
| P4 | When collecting, a person picks and the robot carries | so says the lead's plan: no full picking on day one |
| P5 | The robot's code is a new folder, `projects/farm-robot`, in `My-AI-Engineering-Journey` | it uses House Fetch's code from there. **That repository is public:** no real photos, no breeding data and no keys go into it |

### 3.3 Corrections to what was said earlier

| Earlier | Correct |
|---|---|
| TidyBot needs 57 cm | The base is 48 cm wide, also with the arm folded. 57 cm counts only for an arm that holds a block. To turn it needs 76 cm, so it turns only at the row ends |
| Next come rows of 75 cm | Only for young plants. With leaves 18 cm to each side, a 75 cm row leaves 39 cm, and the robot needs 48 |

## 4. How it works

```
 FARMORA (web app)          PLANNER (Rekha)                ROBOT (Rishi)
 ---------------------      --------------------------     ------------------------------
 1 you type a sentence -->  2 reads it, answers with
                              four steps, or refuses
 3 shows the plan,     <--
   you press Start
 4 keeps the mission   ------------------------------->   5 asks Farmora for work,
                                                            checks the plan again
 7 stores each         <-------------------------------   6 drives, photographs, scores,
   observation                                              sends one observation per plant
 8 you review them,
   then ranking, selection, next generation, trials
```

- **The robot calls Farmora,** never the other way round. So it works from your laptop, from Azure, and later from a field. One exception: online, Farmora sends an empty call to wake the robot and to keep it awake (J4).
- **The planner never sees** maps, photos or positions. **The robot never reads English.**
- **Nobody trusts anybody blindly:** the robot checks each plan again before it moves, and Farmora checks each observation.

### What is used again, and what is new

| From | Used again, without changing it | New |
|---|---|---|
| **House Fetch** | the robot with its speed limits (`robot.py`), arm (`arm.py`), cameras (`camera.py`), position from wheels and floor markers (`where.py`), safe stops (`failures.py`), test runner (`runner.py`) | the field, lanes, plant photos, labels, scores, missions |
| **Farmora** | robot tokens, plant map, observations, review page, harvest route, next generation, trials | demo farm, missions, live robot view, trial plots for robots |
| **Planner** | web service pattern, training, release checks | Plan Spec v4 |

House Fetch's `kit.py`, `nav.py`, `motion.py`, `pick.py`, `data/recorder.py` and `web/` are made for a house and blocks. Use them as a pattern, not as an import.

## 5. The field and the measured numbers

### 5.1 One lane, seen from behind the robot

The settings are in `config/field_okra_f2.yaml`:

| Setting | Start value |
|---|---|
| rows, plants per row | 5 × 20, later 20 × 50 |
| row spacing, plant spacing | 90 cm, 60 cm |
| leaves reach to each side | 18 cm |
| plant height | 70 to 120 cm |
| free ground at the row ends | 1.5 m |
| pods per plant | 1 to 9 |
| photo | two pictures of 1280 × 960 |
| label: size, height, distance from the stem | 5 cm, 62 cm, 20 cm towards the lane. It hangs above the robot's base, which is 49 cm high |
| floor markers | 12 cm, every 1.2 m in the middle of each lane |

### 5.2 What was tested for this plan

These tests ran on 1 January 2027 in a trial field. The drives in the first row used **House Fetch's own robot code, imported and not changed**.

| Test | Result | What it means |
|---|---|---|
| Two rows with a turn between them, two photos at every plant, wheels that slip 2% (10 drives, 400 plants) | no stem touched, never more than 5 mm nearer to a stem than planned. Labels: 396 right at the first try, 4 not read, **0 wrong**. 4.5 s per plant | the basic idea works. A second try at the label is needed |
| Read the plant label in the photo, 1,000-plant field | 349 of 350 at the first try, the last one at the third, **0 wrong** | the robot always knows which plant it is at |
| Plant height from the depth picture | at most 0.4 cm off, 350 plants | height can really be measured in simulation |
| Farmora's printed label (2.7 cm, with a web link) | **0 of 28 readable** from the lane | a larger label with only the plant code is needed (R1) |
| Label close to the stem | 82 of 126 readable: leaves hide it | the label stands out 20 cm towards the lane: 126 of 126 |
| Reading every label in the whole picture | 5 to 9 of 42 times the **neighbour's** label was read | read only where the label is expected (R4) |
| 30 m lane, position only from wheels and markers, 300 drives each | markers every 1.2 m: at most 9 mm sideways. Every 3 m: 36 mm. Every 6 m: 105 mm | markers every 1.2 m |
| The same lane with markers that are covered | every second one: at most 24 mm. One in four, at random: up to 74 mm. With a safe stop after 3 m without a marker: at most 36 mm, and 76 of 300 drives stopped | the stop after 3 m is needed (R2). House Fetch stops only after 6 m |
| Two photos of 1280 × 960 for one plant | 0.2 s computer time in the small field, 0.6 s in the large one. Both together 75 kB. 24 of 24 labels read | the photo size is fine |
| 1,000 labels as 1,000 pictures | MuJoCo stops: at most 1,000 materials | put them on 4 shared sheets (R1) |
| Speed of the physics | 78 times real time with 100 plants, 13 times with 1,000 | test on the small field, and only a few times on the large one |
| Arm: marker on the ground beside the plant | reachable straight down, 30 cm beside the robot's middle | TAG is possible (R10) |
| Tray of 15 × 34 cm on the back half of the base | the arm reaches all 21 places that were tried, without touching the robot. One picture from 80 cm height shows the whole tray | R9 and R10 can share this tray |
| **The whole chain once,** with 5 typed sentences: planner service, driving robot, photos, Farmora, review | 2 missions carried out: 21 of 21 observations at the right plant, height at most 0.4 cm off, the robot home again with its arm folded. 3 sentences refused with the right code, and nothing moved | the plan works from end to end. R7 and F3 build it properly |

> **Not tested yet:** counting pods, the harvest round, putting markers down, driving by hand, 1,000 plants in one go, a server that stops in the middle of a mission, and everything on Azure. The lane tests with 300 drives used simulated marker readings, a little worse than those measured in House Fetch.

### 5.3 How long things take

| | Robot time | Computer time, one core |
|---|---|---|
| one plant, two photos | about 4.5 s | about 1 s (small field) |
| 100 plants | about 8 min | about 2 min |
| 1,000 plants | about 75 min | about 1.5 h, worked out from 100 plants in the large field (5.2 s per plant) |
| gate with 3,000 plants | | about 50 min |

## 6. The agreement between the two sides: Plan Spec v4

Both sides share one folder, `spec_v4/`, and one web call. It comes with this plan. Nobody changes it alone.

### 6.1 What the planner gets

```
POST /plan
{"spec_version": "4",
 "instruction": "score rows 1 to 5 of the okra F2",
 "scene": {
   "robot": {"at": "HOME", "busy": false, "can": ["SURVEY", "COLLECT", "TAG"]},
   "current_population": 12,
   "populations": [{"id": 12, "name": "Okra F2 demo", "crop": "OKRA", "generation": "F2",
                    "rows": 20, "plants_per_row": 50, "selected": 40, "unscored": 600}]}}
```

- `instruction`: 1 to 200 characters. `populations`: 0 to 20, the ones that are open on this farm.
- `current_population`: the one open on the screen, or `null`.
- `can`: what this robot is able to do today. In Stage 1 it is only `SURVEY`.

### 6.2 What the planner answers

```
200  {"spec_version": "4", "confidence": 0.95, "steps": [
        {"action": "GO_TO", "location": "FIELD"},
        {"action": "SURVEY", "population": 12, "which": "ALL", "rows": [1, 5], "plants": null},
        {"action": "GO_TO", "location": "HOME"},
        {"action": "END"}]}

422  {"spec_version": "4",
      "error": {"code": "PLAN_NOT_POSSIBLE", "message": "Okra F2 demo has rows 1 to 20."}}
```

A plan always has these four steps. Only the second one changes.

| Field | Values |
|---|---|
| `action` | `SURVEY`: photograph and score. `COLLECT`: bring the tray to plants ready for harvest. `TAG`: put a marker on the ground beside the plant |
| `which` | `ALL`, `UNSCORED` (no score yet) or `SELECTED`. `COLLECT` and `TAG` are always `SELECTED` |
| `rows` | first and last row, always written out |
| `plants` | first and last plant inside **one** row, or `null` for the whole row |

### 6.3 The reader never sees a number

A model can misread "row 15" as "row 50". So the sentence is prepared by plain code first (`prepare()` in `farm_rules_v4.py`):

| Typed | What the reader sees | Kept by the code |
|---|---|---|
| score rows one to five of the okra F2 | `score rows N1 to N2 of the POP` | 1, 5, population 12 |
| take a photo of plant 10 in row 3 | `take a photo of plant N1 in row N2` | 10, 3 |
| check POP12-R3-P10 | `check row N1 plant N2` | 3, 10, population 12 |

The reader then names **one of 53 answers**, and `build()` puts the numbers back and makes the plan.

| Part | Choices |
|---|---|
| 5 tasks | `SURVEY_ALL`, `SURVEY_UNSCORED`, `SURVEY_SELECTED`, `COLLECT_SELECTED`, `TAG_SELECTED` |
| 10 places | `ALL`, `ROW`, `ROWS` (1 to 5), `TWO_ROWS` (4 and 5), `FIRST_ROWS`, `LAST_ROWS`, `ROW_PLANT`, `PLANT_ROW`, `ROW_PLANTS`, `PLANTS_ROW` |
| 3 refusals | `INVALID_REQUEST`, `UNSUPPORTED_TASK`, `UNKNOWN_TARGET` |

5 × 10 + 3 = 53. Every number must have a job: "score all 40 plants" is refused, because 40 has none.

### 6.4 When a sentence is refused

The first row that fits gives the code. Whatever the code, nothing moves.

| # | Situation | Code | Example |
|---|---|---|---|
| 1 | Broken request, or only spaces | `INVALID_REQUEST` | |
| 2 | Two populations in one sentence | `INVALID_REQUEST` | score the okra and the tomatoes |
| 3 | A crop, generation or number that is not open here | `UNKNOWN_TARGET` | score the F6 |
| 4 | More than one population fits, and none of them is open on the screen | `AMBIGUOUS_TARGET` | score the okra |
| 5 | Not a clear request: a "don't", a question, a time, two jobs, a cut-off sentence, or a word without a job | `INVALID_REQUEST` | don't score row 3; score row 3 tomorrow |
| 6 | A task the robot doesn't have | `UNSUPPORTED_TASK` | water row 3; pick the pods |
| 7 | A place that is not a plot | `UNKNOWN_TARGET` | score the plants in the greenhouse |
| 8 | No population named, and it is not clear which one | `AMBIGUOUS_TARGET` | score row 2 |
| 9 | Outside the plot; robot busy; robot can't do it; nothing selected; everything scored | `PLAN_NOT_POSSIBLE` | score row 21 |

A reading that is less than 90% sure is never followed.

### 6.5 Calls and limits

- `GET /healthz` answers `{"status": "ok", "spec_version": "4", "planner_version": "...", "reader": "rules"}` (or `"model"`).
- The caller waits 5 seconds in total. Then it says "The planner is not answering", and nothing moves.
- A body over 64 KiB or broken JSON is `422 INVALID_REQUEST`.
- Online, the call carries the secret header `X-Planner-Key` (see J4).

### 6.6 The files

**The agreement.** `SHA256SUMS` holds the fingerprints of these 8 files. A change needs both sides and new fingerprints.

| File | What it is |
|---|---|
| `PLAN_SPEC_V4.md` | this section as a file |
| `request_schema_v4.json`, `plan_schema_v4.json`, `error_response_schema_v4.json` | the exact form of every message |
| `farm_rules_v4.py` | `prepare()`, `build()` and `check_scene()`. Both sides run it unchanged |
| `plan_cases_v4.jsonl` | 70 shared cases. **Never used for training** |
| `plan_response_cases_v4.jsonl` | 14 answers the robot must accept or reject |
| `check_spec_v4.py` | the self-check |

**Programs to build on.** They may change without a new agreement.

| File | What it is |
|---|---|
| `starter_reader_v4.py`, `check_reader_v4.py` | a first rule reader, and its test |
| `api_v4.py`, `check_service_v4.py` | the web service, and its test over HTTP |

**Checked on 1 January 2027:** the self-check has 0 errors, the starter reader gets 70 of 70 shared cases right in the program and over HTTP, and 20,000 generated number sentences gave the right rows and plants. The whole chain was tried once with 5 typed sentences, from the planner service over the simulated robot to Farmora: 2 were carried out and 3 refused, all 5 right.


## 7. Rules for both sides

### 7.1 Zero failures

1. Every step checks its own result before the next one starts.
2. A step may try again a fixed number of times. Then it stops safely and says why.
3. A gate is a test that must pass with **0 failures**, each run with a new seed.
4. One failure stops the gate. Find the cause, fix it, add a test for it, and start again from 0 with new seeds.
5. Report what was measured: the command, the commit, the seeds and the counts. Never round up.

| Runs in a row with 0 failures | What it shows (95% confidence) |
|---|---|
| 300 | the failure rate is below 1% |
| 3,000 | the failure rate is below 0.1% |

**One exception:** image analysis of real photos. No model reads every real photo right, so it is measured against people, and a person always confirms its result.

### 7.2 When something fails

1. Stop the gate. Write down the label, the seed and the sentence or plant.
2. Repeat it with the same seed.
3. Write the cause in `docs/failures.md`: what happened, why, and the fix.
4. Fix the cause. Don't hide it behind more retries.
5. Add a test that fails without the fix.
6. Run the whole gate again from 0, with new seeds.

Labels: `plan`, `navigation`, `photo`, `identity`, `arm`, `carry`, `upload`, `limit`.

### 7.3 Working rules

- One branch and one pull request per task, with the test result in its description.
- **Merge only after Rishi's OK.**
- After every finished step, bring `HANDOFF.md` of that repository up to date, in the same pull request. It is the page that everybody reads first.
- The live robots (Vision-RL, ABCD, House Fetch) and the planners v1, v2.1 and v3 are never changed.
- Tokens and passwords live only in Azure, Colab or `.env`. Never in code, chat or a pull request.
- Nothing that costs money starts without Rishi's OK. He runs every Azure command and the training of the large model himself.
- Never train on the shared cases (70 of v4, 100 of v3) or on the sentences of people (717 of v3, and the new ones). Never improve anything with the sentences of J2 and J3.
- A wish to change the agreement is a pull request on `spec_v4/`. Both sides update together.


## 8. Who does what, and in which order

| Step | Robot side (Rishi) | Planner side (Rekha) | Together |
|---|---|---|---|
| 1 | | | **J1** approve Plan Spec v4 |
| 2 | R0 to R7, F0 to F2: one small plot, started with a button. The first 10 to 20 photos | K0 to K5: the rule reader, release `planner-v4.0.0` | |
| 3 | R8, F3, F4, M1 to M3: full field, typed commands, live 3D view, driving by hand | K6 to K9: train the model. Rishi runs the large training | **J2** joint test with the rule reader |
| 4 | F5, R9, R10: choose the best, harvest round, markers | K10: release `planner-v4.1.0` | **J3** joint test with the model |
| 5 | R11, R12, F6, F7: next generation and trials. F8: connect the image analysis | V1 to V7: image analysis. V1 and V2 can start as soon as the first photos are there | |
| 6 | R13: final test, then online. R14: what the real robot must be able to do | planner online | **J4** everything online |

- The two sides can work at the same time. They need each other in J1 to J4, for the photos (V2, V3), and for the image analysis in Farmora (V7 and F8).
- **No dates are given.** For comparison: House Fetch went from plan (22 December) to online (29 December 2026) with Claude Code. This project is larger, and work done by hand takes longer.


## 9. Stage 1: one small plot, started with a button

### R0. Set up the project

1. Read this plan and the folder `spec_v4/`.
2. `HANDOFF.md` says that the farm robot comes first.
3. The repository's own rule for a large new design: run `/egm:egm-brainstorm` before any code. Answer its questions from section 3.
4. Create `projects/farm-robot/` like `projects/house-fetch/`: `README.md`, `ROADMAP.md`, `CLAUDE.md`, `CONTEXT.md`, `docs/`, `config/`, `src/farm_robot/`, `tests/`, `scripts/`. `web/` comes with M2, `deploy/` with J4.
5. This plan is in `docs/PLAN.md` already. Start `docs/failures.md` with an empty table: number, label, cause, fix, test.
6. Python 3.12. In `pyproject.toml` take the same versions as House Fetch. Add House Fetch with `pip install -e ../house-fetch`. The `-e` is needed: without it the robot's 3D files are not found.
7. Without a screen, for example in the cloud, the camera needs `sudo apt-get install -y libegl1 libgl1-mesa-dri libegl-mesa0` and the setting `MUJOCO_GL=egl`.
8. Copy `spec_v4/` to `src/farm_robot/planning/spec_v4/`, byte for byte. Add the line `projects/farm-robot/src/farm_robot/planning/spec_v4/* -text` to a new file `.gitattributes` at the top. Otherwise Windows changes the line ends, and the checksums no longer fit.
9. Add `.github/workflows/farm-robot.yml` like `house-fetch.yml`: checksums, self-check, `pytest`, `ruff`, and the guard. The guard is a copy of House Fetch's `scripts/check_live_untouched.sh` with `projects/house-fetch` added to its list.
10. Add a row for the project to the main README, the root ROADMAP and the repository map.

**Done when:** the workflow is green, `check_spec_v4.py` prints `errors: 0`, and a test drives House Fetch's robot one metre from the new project.

### R1. Build the field

Files: `config/field_okra_f2.yaml`, `field.py`, `genetics.py`, `world.py`.

1. `field.py` reads the YAML **or** the map from Farmora. Both give the same object.
2. **Turn the map in one place only.** In Farmora, row 2 lies to the **right** of row 1. In MuJoCo, positive y is to the left. So `x = x_m` and `y = -y_m`. A test checks that row 2 is on the right.
3. Every plant: a hard stem (2 cm thick), 8 soft leaves, 1 to 9 pods, a stake with a label. Only stem and stake can be touched.
4. The label shows **only the plant's code** ("POP12-R3-P10") as a QR code, 5 cm wide, facing the lane from which the plant is photographed.
5. Put all labels on shared sheets: one picture and one mesh for 250 labels. One picture for each label breaks at 1,000.
6. Floor markers every 1.2 m in every lane, from 60 cm before the first plant to beyond the last. There are only 50 different numbers, so they repeat. The robot takes the one nearest to where it expects it.
7. `genetics.py` gives every plant its true scores. The code below was tried: choosing the best 40 of 1,000 plants raised the average of their children from 5.0 to 5.8.
8. The plant shows its true scores, so that a camera can measure them: height = 70 cm + 6.25 cm for every point of `vigour` above 1, number of pods = `pods_per_plant`. A low `yvmv_resistance` makes the leaves yellower. That is for the eyes of the person who reviews; the robot doesn't read it.
9. `world.py`: a class `FieldWorld` that inherits from House Fetch's `World` and has its own `__init__` and `reset()` (the old ones build a house and put blocks into rooms). It needs `house.markers`, `house.marker_size`, `house.block_size` and an empty `house.block_types`.
10. For photos of 1280 × 960 set `offwidth` and `offheight` of the MuJoCo model to this size. The normal limit is 640 × 480.
11. `scripts/verify_field.py` checks: number of plants, distances, free lane, every label readable, nothing overlapping.

```
import numpy as np

LOCI = 12     # genes per trait, each with 0, 1 or 2 good copies
TRAITS = ("vigour", "pods_per_plant", "yvmv_resistance")


def genes(field_seed, code, parent=None):
    """F2: every gene is a random draw. Later: the plant is a selfed child of its parent."""
    rng = np.random.default_rng([field_seed, *code.encode()])
    if parent is None:
        return rng.binomial(2, 0.5, (len(TRAITS), LOCI))
    # one copy from each of its own two sets
    return rng.binomial(1, parent / 2) + rng.binomial(1, parent / 2)


def true_scores(field_seed, code, g):
    """1 to 9 for each trait: mostly the genes, partly the spot it grows on."""
    rng = np.random.default_rng([field_seed, 7, *code.encode()])
    value = 1 + 8 * g.sum(1) / (2 * LOCI) + rng.normal(0, 0.7, len(TRAITS))
    return dict(zip(TRAITS, np.clip(np.rint(value), 1, 9).astype(int).tolist()))
```

**Done when:** `verify_field.py` passes for 5 × 20 and for 20 × 50, and the same seed gives the same field twice.

### R2. Drive the lanes

Files: `lanes.py`, `drive.py`.

1. Lane r lies beside row r, half a row spacing away, on the side of row r + 1, as in Farmora's own simulation. So the last row also needs 90 cm of free ground beside it.
2. The route: odd rows forwards, even rows back. At the end of a row: fold the arm, drive 1.0 m past the last plant, move sideways into the next lane, turn there. **Never turn between plants.**
3. For a mission with a few plants: enter at the nearer end of each row, and skip rows without work.
4. `FieldRobot` inherits from House Fetch's `Robot` and replaces only `limited()`. In the lane it may drive 0.3 m/s with the arm in the photo position. Everywhere else the old limits hold.
5. `FieldWhere` inherits from `Where` and replaces `look()`: among the markers with the same number, the one nearest to the expected place counts. More than 50 cm away: not believed.
6. Steer to the middle of the lane. Stop within 4 mm and 0.4° beside the plant.
7. Before it enters a lane, the robot needs a marker not more than 0.9 m ago, and must be sure of its place to 3 cm. Otherwise it drives back to the last marker and looks again, at most twice. Then it stops safely, label `navigation`.
8. **No marker for 3 m inside a lane: safe stop,** label `navigation`. House Fetch's own limit of 6 m is too long here: between plants the robot has only 3 cm to the leaves on each side.
9. Something in the lane that is not on the map (the base camera's depth picture shows it): brake, wait 5 s, look again, then stop safely, label `navigation`.

**Done when:** gate G1 passes (section 13).

### R3. Take the photos

File: `look.py`.

1. Two arm positions per plant. Both reach over the base, so nothing sticks out into the leaves:

| Photo | Camera height | Looks | Shows the plant from |
|---|---|---|---|
| low | 95 cm | 30° down | 24 to 86 cm, with the label |
| high | 1.04 m | straight | 80 cm to 1.27 m |

2. The photos overlap by 6 cm. Below 24 cm the robot's own base hides the plant. That is fine for okra, but write it into the report.
3. `FieldCamera` inherits from House Fetch's `Camera` and gets a larger scene: `MjvScene(model, maxgeom=30000)`. The old one draws at most 300 shapes, and a field of 1,000 plants has 14,000. The rest would simply be missing in the picture.
4. Take both photos at every stop. Go low-high at one plant and high-low at the next, so the arm moves only once per plant. The move is 18° and takes about 0.3 s.
5. Wait 0.2 s after every arm move before the photo.
6. Check each photo: not black, plant in the middle third, stem visible, label inside. If not, correct the position and take it again, at most twice.
7. For Farmora, join both photos into one JPEG, low on the left, high on the right, each 1280 × 960. Farmora takes **one** photo per observation, up to 8 MB.
8. A plant taller than the high photo is reported as "too tall". It is not scored.
9. **Light:** repeat the test with three kinds of light: noon, low sun from the side, cloudy. Your lead asks for controlled lighting on the real robot. This test shows if a lamp is needed (R14).

**Done when:** on 1,000 random plants every photo passes its own check, the height measured from the depth picture is at most 2 cm off, and no score changes by more than 1 point between the three kinds of light.

### R4. Know which plant it is

File: `labels.py`. **The worst mistake in this project is a right score on the wrong plant.**

1. Work out where the label must be in the low photo, from the robot's own position.
2. Cut out only that part (label size plus 3 cm on each side), enlarge it 2, 3 and 4 times, and read it with OpenCV's `QRCodeDetector`.
3. Compare the code with the plant the robot wanted:

| Read | What the robot does |
|---|---|
| the right code | goes on |
| nothing | moves 5 cm, tries again, at most twice. Then it **skips** the plant, label `identity`, and lists it |
| another code | stops. Reads the markers again and corrects its position. If the next label is wrong too: safe stop |

4. Never guess a plant from its position alone.

**Done when:** gate G2 passes.

### R5. Measure and score

File: `score.py`. In simulation the scores come from three sources, and each one is named in the observation.

| Trait in Farmora | How it gets a value | Real or made up |
|---|---|---|
| `vigour` | plant height from the depth picture, turned into 1 to 9 | really measured |
| `pods_per_plant` | pods counted in both photos by colour and shape | really measured. Not tried yet: if it is right within 1 pod in less than 95% of the plants, use the true number plus noise and say so |
| `yvmv_resistance` | the plant's true score, plus random noise | **made up**, until the image analysis works on real photos |

1. Only whole numbers from 1 to 9, and only traits from Farmora's okra template. Farmora refuses everything else.
2. Each value gets its own confidence: 0.95 for a clear measurement, lower when leaves hide the plant. Under 0.5 the value is left out. Farmora stores **one** `confidence` for the whole observation, so send the lowest of them.
3. Farmora needs at least one score in each observation. If nothing could be measured, send nothing and list the plant as skipped, label `photo`.
4. Also send height and pods as measurements. Every value must be above 0, so a plant without pods sends no number of pods.
5. Keep the true values in a file of their own. They are for the tests only. The robot never reads them, except for the made-up trait.

**Done when:** the measured traits are at most 1 point away from the truth for 95% of 1,000 plants, and the report says for each trait if it is measured or made up.

### F0 to F2, in Farmora

The demo farm, which holds only simulated data, the robot type "Field robot", and the review of many observations at once. Steps: full plan.

### R6. Talk to Farmora, and lose nothing

Files: `farmora.py`, `outbox.py`. **Work only with the Farmora on your own computer.** The live site comes in J4.

1. Make a demo farm, its okra F2 population (5 rows of 20, 90 and 60 cm), and a robot of the type "Field robot", **Simulated** ticked. Put its token into `.env` as `FARMORA_TOKEN`, and the address as `FARMORA_URL`. Git ignores `.env` there already. Check it all the same: the repository is public.
2. The robot asks for the field, sends one observation for each plant, says where it is, and later reads the harvest round. The calls: full plan.
3. **Outbox:** every observation is first written to the disk, then sent. Only after Farmora's answer 200 or 201 is it marked as sent. After a crash the robot sends the rest.
4. Fix `captured_at` when the photo is taken, and send the same time at every retry. Farmora then recognises the repeat and answers `duplicate: true`. So nothing arrives twice. Take the computer's real clock, also when the simulation runs faster: Farmora refuses a time that is more than 5 minutes in the future.
5. **Limit:** Farmora takes a limited number of calls from each robot. On answer 429 wait as long as the header `Retry-After` says.
6. What to do with each answer:

| Answer | Meaning | The robot |
|---|---|---|
| 200, 201 | stored | goes on |
| 400, 404 | mistake in the program or the plant code | stops the mission, label `upload` |
| 401, 403, 409 | token wrong, robot in maintenance, population closed | stops the mission, label `upload` |
| 429, 5xx, no answer | too many calls, or a problem on the way | keeps driving, tries again later. With more than 50 unsent plants it waits at the row end |

**Done when:** a test stops the server at 20 random moments and the robot program at 20 more, and every observation is in Farmora exactly once.

### R7. Put it together: one survey

Files: `executor.py`, `scripts/run_mission.py`.

1. Input is a plan from Plan Spec v4: from a file (`--plan`), or from a sentence (`--say`) that the robot's own copy of the rules reads. With `--planner <address>` the planner service reads it (J2). Check every plan with the schema, `follows_rules()` and `check_scene()`.
2. Make the list of plants: rows and plants from the plan, then the filter (`ALL`, `UNSCORED`, `SELECTED`). If the list is empty: say "nothing to do", and don't move.
3. Fold the arm, drive to the field, work through the lanes, drive home.
4. Per plant: stop, photos, label, scores, outbox. A plant that can't be done is skipped and listed. Three skipped in a row: safe stop, because then something else is wrong.
5. At the end compare the list with what Farmora has, and show: done, skipped with reasons, minutes.
6. Cancel: finish the plant, fold the arm, drive home.
7. Record every command that is sent to the motors, and the start state, as House Fetch's `data/recorder.py` does. So a run can be replayed exactly.

**Done when:** gate G3 passes.

## 10. Stage 2: the full field, typed commands, live view

### R8. 1,000 plants

1. Run 20 × 50 once, and write down: robot time, computer time, memory, size of the photos.
2. If the pictures get slower than 0.5 s, draw only the plants within 3 m of the robot.
3. Battery: a simple model, full for 2 hours of work. Under 20% the robot finishes the row, drives home, and goes on later with the plants that are left. Set it to 1 hour once, to see the break.
4. Go on after a break: the same mission starts again at the first plant without an observation.
5. Try larger plants: leaves 25 cm to each side. They will touch the robot. Count it and write it down. This is information for the real robot, not a gate.
6. Try 75 cm rows with young plants (leaves up to 10 cm to each side). In rows of 60 cm, another spacing on your lead's list, a robot of 48 cm can't drive at all. Both results go into R14.

**Done when:** three complete surveys of 1,000 plants, each with a new seed, all plants done or listed, none wrong.

### F3 and F4, in Farmora

Missions and the text field, and the robot live in the 3D field. Steps: full plan. What the robot needs from them: its open mission, also one that is already running, so that it goes on after a crash; a call for its progress at every row end and at least every 30 s, whose answer says if somebody cancelled; and a call for the end, with label, reason and the list of skipped plants. It reports its place every 4 s.

### M1 to M3. Drive it by hand

| Task | Steps | Done when |
|---|---|---|
| **M1** Controls | W A S D drive, Q E turn, Tab changes to the arm, P takes a photo of the nearest plant, Space stops. No key for 0.3 s: the robot stops. All limits hold for people, too | no key sequence makes it touch a stem |
| **M2** Page | new folder `web/`, `http://localhost:8000`: 3D field, camera picture, keys, touch, gamepad. House Fetch's `web/` is the pattern. This page stays on your laptop | it works on a laptop, a phone and with a gamepad in a real browser |
| **M3** Take over | after a safe stop a person drives on and presses **Done**. The mission goes on with the next plant. Photos taken by hand go through the same label check | gate G6 passes |

In a lane the robot can't turn. Q and E then do nothing, and the page says why.

## 11. Stage 3: harvest round and markers

### F5, in Farmora

A person chooses the 10 to 40 best plants with one confirmation, and Farmora stores which plants are marked. Steps: full plan.

### R9. COLLECT: bring the tray

1. In Farmora: select plants (F5), open the harvest route, choose the field robot, plan the route. From now on `can` in the scene also holds `COLLECT`.
2. The robot takes the route from Farmora and drives only to the tasks in the rows of its plan. The order is already the walking order. The tray, 15 × 34 cm, stands on the back half of the base.
3. It stops beside the plant and checks the label. The page shows "Pick plant POP12-R3-P10 and put packet ... into the tray".
4. In simulation a small program plays the person: it waits 2 to 20 s, then puts a packet into the tray, or says "nothing ripe".
5. The robot sees that the packet is in the tray with the wrist camera, and reads its label. Another packet: it says so, and waits.
6. Report `picked` with the packet and weight, or `failed` with the reason. **A person confirms the harvest in Farmora,** as today.
7. With packets in the tray it drives at most 0.2 m/s, and looks at the tray at every stop. A packet that is missing: safe stop, label `carry`.
8. Nobody answers for 2 minutes: skip the plant and go on.

**Done when:** gate G4 passes.

### R10. TAG: mark selected plants

1. The plants are selected in Farmora (F5). From now on `can` in the scene also holds `TAG`.
2. Up to 12 markers (4 cm blocks with a letter) stand in the tray behind the arm.
3. At the plant: check the label, take a marker, put it on the ground 30 cm beside the robot's middle, straight down. Photo from above as proof. Report it to Farmora (F5, step 3).
4. The hand may touch leaves here, slowly (5 cm/s). Never the stem.
5. Checks: marker in the hand, marker on the ground, upright, within 5 cm. One more try, then safe stop, label `arm`.
6. Before you start, check the reach again with the whole field around the robot. Until now it was only tested with the robot alone.

**Done when:** gate G5 passes.

## 12. Stage 4: next generation and trials

### R11 and F6. From F2 to F3

1. Survey the F2, accept in the demo farm, and let a person select the best 40. Farmora makes the F3: one row for every parent, every plant linked to its parent.
2. Farmora's map says each plant's parent (F6). The simulated F3 plants get their genes from their parents (`genetics.py`).
3. Save the genes of every field in a file, by plant code. The F4 needs the genes of the F3, and nobody can work them out again without them.
4. Survey the F3, and compare: average of the F2, of the chosen parents, of the F3.
5. Repeat up to F6, and show one chart: average true score and average robot score per generation.
6. The same with **scores by chance** instead of the robot's scores. If the robot's scores are worth something, its line rises and the other stays flat.

**Done when:** in 10 runs with new seeds the F3 is better than the F2 each time, every F3 plant has the right parent, and the chart is in Farmora.

### R12 and F7. Trials

1. F7 gives Farmora the places of the trial plots, each with 2 rows of 10 plants. Steps: full plan.
2. The robot drives the plots as it drives the rows. The label shows the plot code. It photographs 5 plants in every plot and sends the average.
3. Lines from R11 and hybrids go into one trial: 8 entries, 2 locations, 3 repetitions.
4. The robot can't see yield and ripening days. A script makes them up from the true genes and enters them as a person would.
5. Compare the ranking in Farmora with the true ranking.

**Done when:** 48 plots are surveyed, each result is at the right plot, and Farmora ranks the lines.

## 13. Gates

Practise with seeds 10000 to 49999. Gates use seeds from 200000 on, each only once.

| Gate | What | Runs, 0 failures | Time on one core |
|---|---|---|---|
| **G1** lanes | two rows and a turn: (a) all markers there, (b) every second one covered, (c) one in four covered at random. (a) and (b) must arrive. (c) may also end in a safe stop. None may touch a stem, stake or label | 300 each | (a) about 7 h with photos. Much less without |
| **G2** photo and label | right plant, usable photos | 3,000 plants | about 50 min |
| | label missing, covered by a leaf, or exchanged with the neighbour's | 300, all noticed | about 5 min |
| **G3** survey with Farmora | 300 missions of 1 to 40 plants: every observation once, at the right plant | 300 | about 2 h |
| **G4** harvest round | 300 rounds of 5 plants, with slow, absent and wrong "people" | 300 | measure first |
| **G5** markers | 300 markers put down | 300 | measure first |
| **G6** by hand | 300 sessions: careful, wandering and wild drivers, then a typed mission; and a real browser on 3 devices | 300 | measure first |
| **Final** | mixed short missions of all kinds, 1 to 20 plants. Each starts as a typed sentence and goes through Farmora, planner and robot | 3,000 | about 9 h. With 8 cores a little over 1 h |

- Every gate runs on the small field. The full field is tested in R8 (3 times) and once more before going online.
- G3 and the final test use a local Farmora with its own test database. Because of its limit for each robot, register 10 robots and run them side by side.
- A small version of every gate (3 runs) runs in the workflow at every change.
- House Fetch's `runner.py` writes the commit into every result, but looks for unsaved changes only in its own folder. Give it a `commit()` that looks in `projects/farm-robot`.

### R13. Final test

1. Freeze the code that will go online, and give the commit a tag.
2. You try it on your laptop first, as a visitor would. Changes come **before** the final test, because every change after it means starting again.
3. Run all gates once more with new seeds, then the 3,000 mixed missions, then one survey of 1,000 plants.
4. Write the numbers into `docs/results.md`, and into the README what is simulated and what is made up.

**Done when:** everything has passed on this one commit.

### R14. What the real robot must be able to do

Your lead wants to choose the hardware only after the simulation. So the last result of the simulation is one page, `docs/hardware.md`, with measured numbers:

| Question | From |
|---|---|
| How wide may the base be, for 90 and 75 cm rows, with young and with full plants? | R8 |
| How high must the camera reach, and at which angles? Is a lamp needed? | R3 |
| How far must the arm reach, and where may leaves be in the way? | R9, R10 |
| How exactly must it know its place, and what replaces the floor markers in soil? | G1, R8 |
| How long does one plant take, how long does the battery last, how much does it carry? | R8, R9 |
| What did the simulation **not** show? Mud, wind, slopes, dust on the lens, real leaves | section 18 |

**Done when:** your lead has the page, and can decide about hardware.

## 14. Joint tasks

### J1. Approve the agreement

1. Both read section 6 and run `python check_spec_v4.py`. It must print `errors: 0`.
2. Go through the 70 shared cases together. Disagree with one? Change the spec, not the program.
3. Confirm the proposals in section 3.2 of both plans, P1 to P8, and the open wordings of Rekha's task K2.
4. Write name and date into `PLAN_SPEC_V4.md`. Make new fingerprints, because this file is one of the 8 (the command is in `spec_v4/README.md`). Then set the tag `spec-v4.0`, and copy the folder into both repositories.

### J2. Joint test with the rule reader

1. Write the test first, after the pattern of House Fetch: `planning/sentences.py` makes the sentences, `scripts/planner_gate.py` runs them.
2. Check out Rekha's tag, and start her service on the computer where the robot runs. Nothing has to be online for J2 and J3.
3. The robot asks the running service, not its own copy.
4. 70 shared cases over HTTP: all right.
5. 1,200 new sentences that should work, 24 for each of the 50 answers: the right plants were surveyed, collected or marked, and no others.
6. 144 that should be refused, 18 for each of the rows 2 to 9 in section 6.4: the right code, and nothing moved.
7. The seed of the sentences is the release commit. So nobody can know them before. Leave out the shared cases and every sentence that was used while building.
8. No answer within 5 s counts as a failure.

**Collecting and marking** are only learnt in Stage 3. So in J2 these sentences are checked as plans, without driving. In J3 the robot carries them out, too.

### J3. The same with the trained model

New sentences, and everything from 0. The model file (1.1 GB) comes from Hugging Face, with the token that can only read, and needs about 3.5 GB of memory. Start the simulator with low priority: side by side on one computer the model was sometimes too slow in House Fetch. House Fetch failed here at first with 2 of 1,444: the model read right, but was not sure enough. So the safety net (the rules read what the model is not sure of) is there from the start.

### J4. Put it online

1. New Azure app `farm-robot`, with `deploy/` after the pattern of House Fetch. **Its image needs two folders,** `projects/house-fetch` and `projects/farm-robot`, because the robot's code and 3D files are in the first one. Never more than one copy of the app. Only `/healthz` is public.
2. It sleeps when there is no mission. Farmora wakes it when a mission starts and keeps it awake as long as one is open.
3. Order, keys and the tests online: full plan. Budget alert first. Rishi runs every Azure command himself.

**Done when:** all of this works online, and the results are in `docs/results.md`.

## 15 to 17

Real photos and their analysis (F8), data from outside, and the comparison with the lead's plan: full plan. **No real photos in this repository: it is public.**

## 18. Risks

| Risk | What we do |
|---|---|
| Good results in simulation are taken for good results in the field | every page and report says "simulated". Simulation proves driving, order, data flow and labels. It proves nothing about real disease |
| Real okra is wider than 18 cm to each side, or rows are 60 cm | spacing and leaves are settings. R8 measures what happens. A real field may need a narrower or higher cart |
| Floor markers don't survive in real soil | in the field use the plant labels or GPS with correction. The code for the position is a part of its own, so it can be replaced |
| TidyBot is made for indoor floors | fine for the simulation. The real base is a later decision |
| Simulated data reaches a real farm | Farmora refuses it (F1), and tests for it |
| The simulated field is too easy: the robot measures what the drawing shows | every report says which scores are measured and which are made up (R5). Real photos are judged only by Rekha's V6 |
