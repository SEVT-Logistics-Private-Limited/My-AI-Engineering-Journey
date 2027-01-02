# Plan Spec v4: farm robot

**Status:** DRAFT, 1 January 2027. Approved by: ____________ and ____________ on ____________ (task J1)

Both sides share one folder, `spec_v4/`, and one web call. Nobody changes it alone.

## 1. What the planner gets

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

## 2. What the planner answers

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

## 3. The reader never sees a number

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

## 4. When a sentence is refused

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

## 5. Calls and limits

- `GET /healthz` answers `{"status": "ok", "spec_version": "4", "planner_version": "...", "reader": "rules"}` (or `"model"`).
- The caller waits 5 seconds in total. Then it says "The planner is not answering", and nothing moves.
- A body over 64 KiB or broken JSON is `422 INVALID_REQUEST`.
- Online, the call carries the secret header `X-Planner-Key` (task J4 of the plans).

## 6. The files

**The agreement.** `SHA256SUMS` holds the fingerprints of these 8 files. A change needs both sides and new fingerprints.

| File | What it is |
|---|---|
| `PLAN_SPEC_V4.md` | this document |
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

## 7. Open questions for J1

- Does "pick from the selected plants" mean collect? Today it is refused.
- Does "harvest row 3" mean: collect from the selected plants in row 3? Today it is refused.

## 8. Changes

| Revision | Change |
|---|---|
| 1, 1 January 2027 | first draft |
