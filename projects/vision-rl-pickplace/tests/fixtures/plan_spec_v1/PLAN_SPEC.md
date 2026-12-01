# Plan spec v1 (`spec_version: "1"`)

The one agreement between the planner (the "brain", Robot Planner repo) and the
simulation (the "body", `vision-rl-pickplace`). The planner never moves the arm and
the simulation never reads English; they only talk through the plan defined here.

**Ownership.** This file, `plan_schema.json` and `plan_cases.jsonl` are written in the
planner repo (`spec/`) and copied, unchanged, into the sim repo
(`tests/fixtures/plan_spec_v1/`). A change needs **both** people to approve and bumps
`spec_version`. Both test suites run the same fixtures.

## The plan language

| Action  | Argument            | Example             |
|---------|---------------------|---------------------|
| `FIND`  | `object`            | `FIND RED_BLOCK`    |
| `PICK`  | `object` (as FIND)  | `PICK RED_BLOCK`    |
| `PLACE` | `location`          | `PLACE GREEN_ZONE`  |
| `END`   | none                | `END`               |

* Names in v1: object `RED_BLOCK`; locations `GREEN_ZONE`, `BLUE_ZONE`, `PURPLE_ZONE`.
* Zone colours never match block colours, so the camera never mistakes a zone for a block.
* A valid v1 plan is exactly `FIND o, PICK o, PLACE l, END`.
* Instructions the robot cannot do ("make me tea") return an `unsupported` error,
  never a guessed plan.

## HTTP API

```
POST /plan
{"spec_version": "1", "instruction": "place the block in the green space",
 "objects": ["RED_BLOCK"], "locations": ["GREEN_ZONE", "BLUE_ZONE", "PURPLE_ZONE"]}

200 OK
{"spec_version": "1",
 "steps": [{"action":"FIND","object":"RED_BLOCK"}, {"action":"PICK","object":"RED_BLOCK"},
           {"action":"PLACE","location":"GREEN_ZONE"}, {"action":"END"}],
 "confidence": 0.97, "model": "planner-500m@v1", "latency_ms": 840}

422
{"error": "unsupported" | "cannot_plan" | "bad_request", "message": "..."}

GET /healthz  ->  {"ok": true, "model": "planner-500m@v1", "loaded": true}
```

* `instruction`: 1 to 200 characters. Longer or empty: `bad_request`.
* `objects` / `locations`: the names that exist in the scene right now. The planner may
  only answer with names from these lists (restricted decoding).
* `unsupported`: the instruction asks for something the robot cannot do at all.
* `cannot_plan`: the instruction is understood but names something that is not in the
  scene (a blue block, a red zone).
* The sim waits **5 s** for an answer, then falls back to its own rule-based planner.

## Shared test cases: `plan_cases.jsonl`

One JSON object per line:

```
{"id": "...", "tier": "easy|wording|hard|unsupported|cannot_plan|bad_request",
 "fake": true|false,
 "request": {...POST /plan body...},
 "expect": {"steps": [...]}  or  {"error": "<code>"}}
```

`fake: true` marks the cases the sim's rule-based fake planner must also pass;
`fake: false` cases (`hard` tier) are for the real model only. Messages are not compared,
only `steps` or the error code.
