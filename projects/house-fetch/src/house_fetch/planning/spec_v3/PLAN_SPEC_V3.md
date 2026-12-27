# Robot Planner: Plan Specification V3 (house fetch)

**Status:** APPROVED, revision 3 (27 Dec 2026), by Rishi, who owns both sides. Tag: `planner-v3.0.0`. Revision 2 has the tag `spec-v3.0`.
Revision 3 changes section 4 (how sentences are read) and nothing else: the same requests, plans, errors and shared cases.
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

**Every word must have a job.** The whole sentence is read, before and after the request. A word the planner cannot place is a reason to
refuse; it is never skipped.

Case, hyphens, underscores, accents and curly or straight apostrophes do not matter. Punctuation matters in two places only: a question mark in
a sentence without a verb ("the red block in the kitchen?" is a question), and a comma or another mark before the request (4.3). Letters of another
alphabet and signs (🚫, ❌) count as unknown words; they are never dropped silently. An arrow reads as "to", and a friendly emoji (🙏, 👍) changes
nothing.

### 4.1 Objects

| Words | Reads as |
|---|---|
| red / blue / green + block or cube, also "the red one", "redblock", "the block that is red" | that block |
| block, cube, item or object, with no colour | `ANY_BLOCK` |
| it, when no other thing is named in the sentence | `ANY_BLOCK` |

Plain descriptions may stand before the block and change nothing: small, big, wooden, coloured, dark, other, next and the like. Any other word
there ("the crimson block") is refused: it may be a colour the planner does not know.

A thing that only says where the block stands ("next to the lamp") is not another object: see 4.5.

### 4.2 Rooms

| Words | Reads as |
|---|---|
| kitchen | `KITCHEN` |
| bedroom 1, bedroom one, bedroom1, bedroom no/number 1, first / 1st / master / main bedroom | `BEDROOM_1` |
| bedroom 2, bedroom two, bedroom2, bedroom no/number 2, second / 2nd bedroom | `BEDROOM_2` |
| hall, living room, home, drop table | `HALL` (never a room to fetch from) |

### 4.3 What counts as a fetch

One of these must hold, and none of row 10 below:

- **A verb asks for the block:**

| Verb | Is a fetch |
|---|---|
| bring, fetch, get, obtain, collect, grab, grasp, catch, take, pick, carry, deliver, retrieve, find, search or look for, locate, seek, need, want | always |
| give, pass, hand, serve | with "me", "us", "here" or the hall |
| come, return | with "with it" |
| put, place, drop, set, move, shift, transport, transfer, send | when the block comes "from the kitchen" (the room itself, not "from the counter"), or with the hall as the goal |
| leave, keep, lay, sit, release | only with the hall or the drop table as the goal, by that name |

- **No verb at all:** only the block, the room and small words ("the red block from the kitchen, please"), or the same with the verb last
  ("kitchen red block bring").

These change nothing, before or after the request:

- **a polite form:** "can you", "could I have", "I'd like", "I want you to", "you should", "let's", "would you mind", "your task is to", "do me a favour and",
  "the red block needs to be brought"
- **manners:** please, hello robot, good morning, thank you, quickly, carefully, "if you can", "if you have time", "when you can", "as soon as possible"
- **a name or a remark about the person, before the request:** "Michael, bring me ...", "I am hungry, bring me ...", "help me find ..."
- **the way it is written:** capitals, extra spaces, accents, quotation marks, friendly emoji

**A name or a remark must be cut off from the request**, by a comma or another mark ("Michael - bring me ..."), by "please" or by "can you". Without
that the sentence may mean something else, and it is refused: "I helped my flatmate bring me the red block" and "I am gonna get the red block" are
statements, and "dnt bring ..." or "nahi bring ..." may be a "don't". Two things need no mark: a common first name ("Michael bring me ...") and a remark
as short as "I am hungry" or "I am in the hall".

### 4.4 Refusals, in check order

| # | Situation | Code | Example |
|---|---|---|---|
| 1 | The request breaks the schema, or the instruction is only spaces | `INVALID_REQUEST` | |
| 2 | "not", any word ending in "n't", "no", "never", "except", "without", "instead" or the like is used ("bedroom no 1" is fine) | `INVALID_REQUEST` | "don't bring the red block from the kitchen" |
| 3 | More than one block or room by number or plural (blocks, all, both, everything, two, twice, "bedroom 1 and 2") | `INVALID_REQUEST` | "bring the blocks from the kitchen", "bring the red block from bedroom 1 and 2" |
| 4 | Another colour or another object (yellow block, crimson block, ball, cup, tea), also one that belongs to another job | `UNSUPPORTED_OBJECT` | "bring the yellow block from the kitchen", "bring the red block and the hammer from the kitchen", "water the plants and bring me the red block from the kitchen", "I need a hammer, bring me the red block from the kitchen" |
| 5 | Two different colours, or a second block, also one that only describes the first | `INVALID_REQUEST` | "bring the red and blue block from the kitchen", "bring the block next to the red one from the kitchen" |
| 6 | No supported object named; a colour that belongs to something else ("the red kitchen") is `INVALID_REQUEST` | `UNSUPPORTED_OBJECT` | "go to the kitchen", "dance" |
| 7 | A room that is not on the list (bathroom, balcony, bedroom 3, bedroom three) | `INVALID_LOCATION` | "bring the red block from the balcony" |
| 8 | "from the hall" | `PLAN_NOT_POSSIBLE` | "bring the red block from the hall" |
| 9 | A destination other than the hall (4.5), or another person | `PLAN_NOT_POSSIBLE` | "take the red block from the kitchen to bedroom 1", "bring the red block from the kitchen and put it on the sofa", "give the red block from the kitchen to Taylor" |
| 10 | Not a fetch: a question, a statement, a cancellation, another action (clean, paint, turn on), a person who fetches it, a time or condition (tomorrow, later, after, if), a sentence that breaks off or has a gap, or a word the planner does not know | `INVALID_REQUEST` | "is the red block in the kitchen?", "turn on the red block in the kitchen", "I will get the red block from the kitchen", "bring the red block from the kitchen tomorrow", "bring the red block from the kitchen to the", "bring the red block and the from the kitchen", "bring the red block from the kitchen blorf", "dnt bring the red block from the kitchen", "I helped my flatmate bring me the red block from the kitchen" |
| 11 | "bedroom" without saying which | `INVALID_REQUEST` | "bring the red block from the bedroom" |
| 12 | Two rooms to fetch from | `INVALID_REQUEST` | "bring the red block from the kitchen or bedroom 1" |
| 13 | No room named, or only a room that the block is near | `INVALID_REQUEST` | "bring the red block", "bring the red block near the kitchen" |
| 14 | Not at home, already holding a block, no free drop slot, block already delivered, or room not reachable | `PLAN_NOT_POSSIBLE` | |

Whatever the code, the robot stays where it is. When a sentence has several faults, the first row that applies gives the code.

### 4.5 Where the block stands and where it is to go

| In the sentence | Reads as | Example |
|---|---|---|
| "me", "us", "here", "to where I am", the hall, the living room, home, the (drop) table | the goal the robot has | "bring the red block from the kitchen to me" |
| in, on, at, from, near, next to, under, between, closest to ... any thing in the room; "the second shelf from the top", "on the left as you enter", "to your left" | where the block stands: changes nothing | "get the red block on the second shelf from the top in the kitchen" |
| "go to", "walk into", "head for" a room, also "down the hallway to" or "through bedroom 1 to" it | the way to the block | "go down the hallway to the kitchen and bring me the red block" |
| near, next to, behind, on the way to one of our rooms | near it, not in it: the block's own room must be named too, and with bring, take or carry it may be a destination | "find the red block near bedroom 1 in the kitchen" |
| to, into, onto, towards anything else; "there", "outside", "take it back"; any place after put, leave, keep, hang or store, and after "bring it", "take it", "I want it" | a destination: row 9 | "bring the red block from the kitchen and leave it there" |
| "to the left of", "closer to", "under" or "next to" something, after the room, with bring, take, carry or move | where it stands, or where it is to go? Refused as a destination: row 9 | "take the red block from the kitchen under the sofa" |
| a way that ends in a place that is none of our rooms | two rooms: row 12 | "go to the kitchen, then go to the tool shed and bring me the red block" |

`reference_planner_v3.py` is the executable form of this section. If the two disagree, stop and fix the spec. `tests_v3/` reads every example above.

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

| Item | Revision 2, Rishi | Revision 3, Rishi |
|---|---|---|
| Vocabulary, including the three block colours (section 2) | approved | no change |
| Request and scene (section 3) | approved | no change |
| Reading rules, what counts as a fetch, and refusal order (section 4) | approved | approved |
| Plan, errors, HTTP and confidence (sections 5 to 8) | approved | no change |
| Shared cases: 100 and 14 | approved | no change |
| Date and commit | 26 Dec 2026, the commit tagged `spec-v3.0` | 27 Dec 2026, the commit tagged `planner-v3.0.0` |

## 13. Changes

| Revision | Change |
|---|---|
| 3, 27 Dec 2026 | Section 4 only, from 717 sentences that people really typed or said to home robots. **Now read:** where the block stands ("on the second shelf from the top"), the way there ("down the hallway to"), more verbs and polite forms, a remark before the request. **Now refused:** any word without a job, anywhere in the sentence; an unknown word or sign that may be a misspelled "don't" ("dnt bring ..."); a statement about the person or somebody else ("I helped my flatmate bring me ..."); a sentence that is cut off or has a gap; a place that may be a destination; "move", "put" and "place" from a shelf or counter without a goal in the hall. 4.4 has examples, 4.5 is new. All 100 shared cases keep their answers |
| 2, 26 Dec 2026 | Sentences must clearly ask for a fetch (4.3, row 10). Negation with a curly apostrophe is understood. Colours and unknown descriptions are never dropped. "The red one", "2nd bedroom", "bedroom2" and similar wording is read. "Bedroom three" is an unknown room (H1). An unknown destination is refused. 37 shared cases added; the first 63 are unchanged. One approver |
| 1, 22 Dec 2026 | First draft |
