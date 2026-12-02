# Plan spec v1 (`spec_version: "1"`), revision 2

> **Status: revision 2, proposed by the simulation side; it answers the planner side's technical
> review ("Technical Review and Proposed Agreement, Robot Planner Plan Spec v1") and needs both
> approvals.** v1 is not approved yet, so the version string stays `"1"`; after approval, any change
> bumps `spec_version`. Changes from revision 1 are listed at the end.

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

* **The v1 vocabulary**, all the names this version knows: object `RED_BLOCK`; locations `GREEN_ZONE`,
  `BLUE_ZONE`, `PURPLE_ZONE`. The schema allows no other names. A request's `objects`/`locations`
  lists say which of these exist **in the scene right now**; they restrict what a plan may name
  but never extend the vocabulary (a name outside it is a `bad_request`). A new object or location
  type needs a new spec version.
* Zone colours never match block colours, so the camera never mistakes a zone for a block.
* A valid v1 plan is **exactly four steps, in this order**: `FIND o, PICK o, PLACE l, END`. The schema
  enforces the count and the order (`prefixItems`); two rules are application-level, checked by both
  the planner before it answers and the simulation before it acts: `FIND` and `PICK` name the same
  object, and every name is in the request's own lists. A plan that breaks any of these is never
  sent to, or run by, the simulation.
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

* `instruction`: 1 to 200 characters.
* `bad_request` (HTTP 422, the error body below, never the web framework's own validation reply)
  for: malformed JSON, a missing or extra field, `spec_version` other than `"1"`, an empty or longer
  than 200-character instruction, empty or repeated name lists, and names outside the v1 vocabulary.
* `confidence`: the planner's estimate, in [0, 1], that this is the plan the instruction meant. Each
  planner documents how it computes it; it must not be a constant chosen at random. The rule-based
  planner answers only on an exact, deterministic rule match (anything else is refused), so it
  reports `1.0`. The planner side documents its model's measure (for example, the probability of
  the chosen plan under restricted decoding). The simulation shows the confidence but never acts
  on it.
* `objects` / `locations`: the names that exist in the scene right now. The planner may
  only answer with names from these lists (restricted decoding).
* `unsupported`: the instruction asks for something the robot cannot do at all.
* `cannot_plan`: the instruction is understood but names something that is not in the
  scene (a blue block, a red zone).
* The sim waits **5 s** for an answer, then falls back to its own rule-based planner.

## The schema: `plan_schema.json`

Validate each document against its **entry point** (listed under `x-entry-points`), not the file's root:

| Document | Entry point |
|---|---|
| `POST /plan` body | `plan_schema.json#/$defs/request` |
| 200 body | `plan_schema.json#/$defs/response` |
| 422 body | `plan_schema.json#/$defs/error` |
| `GET /healthz` body | `plan_schema.json#/$defs/health` |

## Shared test cases: `plan_cases.jsonl`

One JSON object per line:

```
{"id": "...", "tier": "easy|wording|hard|unsupported|cannot_plan|bad_request",
 "fake": true|false,
 "request": {...POST /plan body...}   (or "request_raw": "<bytes to send as is>", for malformed JSON)
 "expect": {"steps": [...]}  or  {"error": "<code>"}}
```

35 cases: easy 9, wording 8, hard 2, single and subset location lists 2, unsupported 4, cannot_plan 4,
bad_request 6 (empty, too long, wrong `spec_version`, missing field, malformed JSON, a name outside v1).

## Model-output cases: `plan_response_cases.jsonl`

Planner answers and whether a plan may be built from them, for both sides' post-generation checks:

```
{"id": "...", "request": {...}, "response": {...a 200 body...}, "valid": true|false,
 "rejected_by": null | "schema" | "scene"}
```

`schema`: the response entry point rejects it (wrong order, extra or missing steps, unknown action, a
name outside v1, an argument on END). `scene`: it is schema-valid but names something not in the
request's lists (a destination that is unavailable in this scene).

`fake: true` marks the cases the sim's rule-based fake planner must also pass;
`fake: false` cases (`hard` tier) are for the real model only. Messages are not compared,
only `steps` or the error code.

## Changes in revision 2

Answers to the planner side's review, section 12:

1. **Zone layout:** the current triangular layout (option A) is kept for v1: `GREEN_ZONE` (0.47, -0.12),
   `BLUE_ZONE` (0.47, 0.12), `PURPLE_ZONE` (0.58, 0.00), 10 cm squares. The simulation owns the mapping
   from names to positions; the planner only ever names them.
2. **Hard-2** is now *"move the object onto the emerald pad"* (expected `GREEN_ZONE`); "yeet" (throwing)
   conflicts with the action language.
3. **Exactly four steps** with sequence validation: the schema's `steps` is `prefixItems`
   FIND, PICK, PLACE, END (`minItems` = `maxItems` = 4); same-object and in-scene names are the two
   application-level rules above.
4. **Bad-request tests** added: wrong `spec_version`, a missing field, malformed JSON (`request_raw`), a
   name outside v1; plus a single-location scene and the model-output cases file (an unavailable
   destination, wrong sequences).
5. **Names** are restricted to the v1 vocabulary in the schema (`enum`), separate from the scene lists.
6. **Schema entry points** documented (`x-entry-points`); `$defs` alone was not a validation target.
7. **Confidence** defined (above); the rule-based planner's constant 0.9 became a documented 1.0.
8. **Both sides use these same files**, unchanged, for all testing.

