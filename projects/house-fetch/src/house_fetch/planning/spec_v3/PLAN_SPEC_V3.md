# Robot Planner: Plan Specification V3 (house fetch)

**Status:** APPROVED, revision 2 (26 Dec 2026), by Rishi, who owns both sides. Tag: `spec-v3.0`.
**Specification version:** 3
**Changes nothing in v1 or v2.1.** Those contracts and their live services stay exactly as they are.

## 1. Scope

The robot starts at home in the hall of a 2BHK house. One command names one block and one room. The robot drives to that
room, finds and picks the block, drives back to the hall and places it on the drop table.

The planner turns the sentence into a six-step plan, or refuses with an error code. It never sees maps, coordinates,
routes, surfaces, grasps or cameras. Those belong to the robot.

## 2. Vocabulary

| Kind | Names |
|---|---|
| Rooms to fetch from | `KITCHEN`, `BEDROOM_1`, `BEDROOM_2` |
| Home | `HALL` |
| Place location | `DROP_TABLE` (in the hall) |
| Objects | `RED_BLOCK`, `BLUE_BLOCK`, `GREEN_BLOCK`, and `ANY_BLOCK` when no colour is named |

`ANY_BLOCK` means "the block in that room". Each room holds at most one block; the robot reports the colour it found.

## 3. Request

```json
{"spec_version": "3",
 "instruction": "bring the red block from the kitchen",
 "scene": {"robot_at": "HALL", "holding": null, "free_drop_slots": 3, "delivered": [],
           "rooms": [{"name": "KITCHEN", "reachable": true}, {"name": "BEDROOM_1", "reachable": true},
                     {"name": "BEDROOM_2", "reachable": true}]}}
```

- `instruction`: 1 to 200 characters, not only spaces.
- `holding`: the block in the gripper, or null. `delivered`: blocks already on the drop table.
- `free_drop_slots`: 0 to 3. `rooms`: all three rooms, once each, in the order shown.
- The robot does **not** say which block is in which room, because it has not looked yet.

Schema: `request_schema_v3.json`.

## 4. Reading the instruction

**The planner never guesses. A sentence that is not clearly a request to fetch one block from one room is refused.** A refusal costs
a second try; a wrong plan sends the robot off.

Case, hyphens, underscores, punctuation and curly or straight apostrophes do not matter. Letters of another alphabet and emoji count as
unknown words; they are never dropped silently.

### 4.1 Objects

| Words | Reads as |
|---|---|
| red / blue / green + block or cube, also "the red one", "redblock", "the block that is red" | that block |
| block, cube, item or object, with no colour | `ANY_BLOCK` |
| it, when no other thing is named in the sentence | `ANY_BLOCK` |

Plain descriptions may stand before the block and change nothing: small, big, wooden, coloured, dark, other, next and the like. Any other word
there ("the crimson block") is refused: it may be a colour the planner does not know.

### 4.2 Rooms

| Words | Reads as |
|---|---|
| kitchen | `KITCHEN` |
| bedroom 1, bedroom one, bedroom1, bedroom no/number 1, first / 1st / master / main bedroom | `BEDROOM_1` |
| bedroom 2, bedroom two, bedroom2, bedroom no/number 2, second / 2nd bedroom | `BEDROOM_2` |
| hall, living room, home, drop table | `HALL` (never a room to fetch from) |

### 4.3 What counts as a fetch

One of these must hold, and none of row 10 below:

- **A verb asks for the block:** bring, fetch, get, collect, grab, take, pick, carry, deliver, retrieve, find, need, want; give, pass or hand
  with "me"; come or return with it; "can I have", "I'd like"; put, place, drop, move, send or transfer with "from" or with the hall as the goal.
- **No verb at all:** only the block, the room and small words ("the red block from the kitchen, please"), or the same with the verb last
  ("kitchen red block bring").

### 4.4 Refusals, in check order

| # | Situation | Code |
|---|---|---|
| 1 | The request breaks the schema, or the instruction is only spaces | `INVALID_REQUEST` |
| 2 | "not", any word ending in "n't", "no", "never", "except", "without", "instead" or the like is used ("bedroom no 1" is fine) | `INVALID_REQUEST` |
| 3 | More than one block or room by number or plural (blocks, all, both, everything, two, "bedroom 1 and 2") | `INVALID_REQUEST` |
| 4 | Another colour or another object (yellow block, crimson block, ball, cup, tea, "the red block and the hammer") | `UNSUPPORTED_OBJECT` |
| 5 | Two different colours | `INVALID_REQUEST` |
| 6 | No supported object named ("go to the kitchen", "dance"); a colour that belongs to something else ("the red kitchen") is `INVALID_REQUEST` | `UNSUPPORTED_OBJECT` |
| 7 | A room that is not on the list (bathroom, balcony, bedroom 3, bedroom three) | `INVALID_LOCATION` |
| 8 | "from the hall" | `PLAN_NOT_POSSIBLE` |
| 9 | A destination other than the hall ("take it to bedroom 1", "put it on the sofa", "leave it in the kitchen") | `PLAN_NOT_POSSIBLE` |
| 10 | Not a fetch: a question ("is the red block in the kitchen?"), a statement, a cancellation, another action (clean, paint, throw), or a time or condition (tomorrow, later, after, if) | `INVALID_REQUEST` |
| 11 | "bedroom" without saying which | `INVALID_REQUEST` |
| 12 | Two rooms to fetch from | `INVALID_REQUEST` |
| 13 | No room named | `INVALID_REQUEST` |
| 14 | Not at home, already holding a block, no free drop slot, block already delivered, or room not reachable | `PLAN_NOT_POSSIBLE` |

"If you can", "when you can" and "as soon as possible" are manners, not conditions.

`reference_planner_v3.py` is the executable form of this section. If the two disagree, stop and fix the spec.

## 5. Plan

Always exactly six steps in this order:

```json
{"spec_version": "3", "confidence": 0.95,
 "steps": [{"action": "GO_TO", "location": "KITCHEN"}, {"action": "FIND", "object": "RED_BLOCK"},
           {"action": "PICK", "object": "RED_BLOCK"}, {"action": "GO_TO", "location": "HALL"},
           {"action": "PLACE", "location": "DROP_TABLE"}, {"action": "END"}]}
```

Two rules are checked in code by both sides because the schema cannot express them:

- **rule:** FIND and PICK name the same object.
- **scene:** the plan is allowed by the scene (row 14 of 4.4).

Schema: `plan_schema_v3.json`.

## 6. Errors

```json
{"spec_version": "3", "error": {"code": "INVALID_LOCATION", "message": "..."}}
```

Only four codes exist: `INVALID_REQUEST`, `UNSUPPORTED_OBJECT`, `INVALID_LOCATION`, `PLAN_NOT_POSSIBLE`.
Messages are for people and are not compared in tests. Schema: `error_response_schema_v3.json`.

## 7. HTTP

| Call | Answer |
|---|---|
| `POST /plan` | 200 with a plan, or 422 with an error body. Malformed JSON is also 422 `INVALID_REQUEST` |
| `GET /healthz` | 200 `{"status": "ok", "spec_version": "3", "planner_version": "...", "reader": "rules" or "model"}` |

- A body over 64 KiB, or one that is not valid JSON, is 422 `INVALID_REQUEST`. The content-type header is not checked.
- The robot waits 5 seconds in total, then uses its own copy of the reference planner and records `fallback`. In a gate, a
  fallback counts as a failure.
- The planner closes idle connections no sooner than 30 seconds, and the robot's pool closes them after 2 (ABCD failure F12).

## 8. Confidence

A plan needs confidence of at least 0.90. Below that the planner answers `PLAN_NOT_POSSIBLE`. This applies to the 12 readings only: a refusal is
returned as it is, whatever its probability. The rule reader reports a fixed 0.95. The model reader reports the probability of the chosen answer among all 16 legal answers.

## 9. Facts only the robot can know

These are labelled safe stops on the robot, not planner errors: no block in the room, a different colour than asked, a blocked
route, a missed grasp, a dropped block.
When the block is missing or has another colour, the robot drives home and says what it saw. That is a correct result, not a failure.

## 10. Shared files

| File | Purpose |
|---|---|
| `PLAN_SPEC_V3.md` | this document |
| `request_schema_v3.json`, `plan_schema_v3.json`, `error_response_schema_v3.json` | JSON Schemas |
| `plan_cases_v3.jsonl` | 100 shared cases: request and expected answer. **Never used for training** |
| `plan_response_cases_v3.jsonl` | 14 planner answers, marked valid or rejected by `schema`, `rule` or `scene` |
| `reference_planner_v3.py` | reference rule planner |
| `check_spec_v3.py` | self-check; must print `errors: 0` |
| `SHA256SUMS` | fingerprints; `sha256sum -c SHA256SUMS` must pass in both repositories |

The planner repository owns these files. The robot repository holds a byte-for-byte copy. Any change is a pull request approved
by Rishi, followed by new checksums.

## 11. Planned revision v3.1 (Stage 3 extension, not part of v3.0)

When no room is named, v3.1 may answer with `SEARCH` over the rooms in a fixed order. Until v3.1 is approved, "no room named" is
refused.

## 12. Approval

| Item | Rishi |
|---|---|
| Vocabulary, including the three block colours (section 2) | approved |
| Request and scene (section 3) | approved |
| Reading rules, what counts as a fetch, and refusal order (section 4) | approved |
| Plan, errors, HTTP and confidence (sections 5 to 8) | approved |
| Shared cases: 100 and 14 | approved |
| Date and commit | 26 Dec 2026, the commit tagged `spec-v3.0` |

## 13. Changes

| Revision | Change |
|---|---|
| 2, 26 Dec 2026 | Sentences must clearly ask for a fetch (4.3, row 10). Negation with a curly apostrophe is understood. Colours and unknown descriptions are never dropped. "The red one", "2nd bedroom", "bedroom2" and similar wording is read. "Bedroom three" is an unknown room (H1). An unknown destination is refused. 37 shared cases added; the first 63 are unchanged. One approver |
| 1, 22 Dec 2026 | First draft |
