# Robot Planner — Plan Specification V2

**Status:** APPROVED v2.1 — approved by both collaborators on 18 Dec 2026 (commit 3765253)
**Specification version:** 2
**Supported object:** RED_BLOCK
**Confidence threshold:** 0.90

## 1. Scope

This specification defines an independent planning contract for V2.

The planner converts a structured request and a supplied scene into
a validated four-step manipulation plan.

When `destination_station` is sent, it is authoritative. When it is
not sent, the planner reads the destination from the instruction,
using only the exact phrases in section 4.1, and refuses anything else.

## 2. Station vocabulary

| Station | Physical description |
|---|---|
| STATION_A | Front-left |
| STATION_B | Back-left |
| STATION_C | Back-right |
| STATION_D | Front-right |

The simulator owns physical coordinates and robot-specific reachability data.

## 3. Supported object

The only supported planning object type is RED_BLOCK.

Every object instance in the scene has:
- `id`: unique instance identifier
- `type`: object type
- `current_station`: station containing the object

The request may include `object_id` to select a particular instance.
If multiple RED_BLOCK instances exist and no valid unique selection is made,
the planner must reject the request.

## 4. Request contract

A request contains:

- `spec_version`: required; must be "2"
- `instruction`: required, non-empty human-readable description
- `destination_station`: optional, non-empty structured destination
- `object_id`: optional object-instance selector
- `scene`: required current objects and station state

When present, the `destination_station` field is authoritative for
planning and the instruction is not read. It must identify one of the
four defined stations.

When `destination_station` is absent, the planner reads the
destination (and an optional "from" station) from `instruction`, as
defined in section 4.1.

### 4.1 Reading the instruction (v2.1)

Upper or lower case does not matter, except in the list rule below.
Hyphens count as spaces. A station may be named in five ways:

| Way | Words | Example | Reads as |
|---|---|---|---|
| Letter | A-D after to, into, onto, at, in, on, toward(s), from, off or the, or as the first word | "move the block to c" | STATION_C |
| Station + letter | station a ... station d | "put it at station b" | STATION_B |
| Station name | STATION_A ... STATION_D | "move to STATION_D" | STATION_D |
| Corner | front/back/rear + left/right | "take it to the back right" | STATION_C |
| Colour + place word | green (A), blue (B), purple or violet (C), yellow (D), followed by station, zone, area, spot, pad, corner, side or place | "put the block in the yellow zone" | STATION_D |

Corners are seen from the robot facing the front: A front-left,
B back-left, C back-right, D front-right.

"from X" or "off X" names the station the block should be taken from.
If the block is not at X, the answer is PLAN_NOT_POSSIBLE.

Refusals (the reader never guesses):

| Situation | Error code |
|---|---|
| Empty instruction, or longer than 1000 characters | INVALID_REQUEST |
| No destination named | INVALID_REQUEST |
| Two different destinations ("to A and B", "B or D", "C then A": and/or/then before a single capital letter) | INVALID_REQUEST |
| More than one "from" station | INVALID_REQUEST |
| A station that does not exist (station e, STATION_X) | INVALID_STATION |
| Any object other than the red block (ball, cup, blue block, ...) | UNSUPPORTED_OBJECT |
| "from X" but the block is not at X | PLAN_NOT_POSSIBLE |
| The block is already at the destination | PLAN_NOT_POSSIBLE |

Lower-case words are not a second destination: "move the block and a
cube to C" reads as C, and "move it to C and a bit left" reads as C.

Check order: request schema, then the instruction, then the scene and
the selected object, then "from X", then the move checks.

The source station is derived from the selected object's
`current_station`.

The planner must never guess a source or destination.
An unknown destination station must be rejected with INVALID_STATION.

## 5. Scene contract

The scene contains:
- `objects`: object instances and their current stations
- `stations`: all four station records

Each station has:
- `name`: station identifier
- `reachable`: whether the robot can reach it
- `occupant_ids`: IDs of objects occupying it

Occupancy is represented by `occupant_ids`.
An empty array means the station is empty.

Scene consistency rules:
1. Every object ID must be unique.
2. Every object current_station must be a known station.
3. Every occupant ID must refer to an object in the scene.
4. An object's current_station must agree with the station listing
   that object's ID in occupant_ids.
5. A station must not list the same occupant more than once.
6. All four station records must be present exactly once.

Contradictory or malformed scene data must not produce a plan.

## 6. Required plan structure

A successful plan has exactly four steps, in this order:

1. FIND RED_BLOCK
2. PICK RED_BLOCK
3. PLACE destination_station
4. END

FIND and PICK include the selected `object_id` so the simulator can
identify the exact object instance. The four-action sequence remains fixed.

## 7. Planning validation

A plan is possible only when:
- The selected object in the scene must have type RED_BLOCK.
- Exactly one object is selected, using object_id when necessary.
- The source station is valid and reachable.
- The destination station is valid, reachable, and empty.
- Source and destination are different.
- The scene is internally consistent.
- The planner confidence is at least 0.90.

## 8. Confidence rule

- Confidence >= 0.90: eligible for acceptance.
- Confidence < 0.90: reject with PLAN_NOT_POSSIBLE.

A confidence score alone does not override scene validation.

### Current implementation status (non-normative)

The deterministic planner currently assigns a fixed confidence of 0.95.
The response validator rejects a response below 0.90 by raising a
validation exception. It does not currently convert that condition into
a standard PLAN_NOT_POSSIBLE error response.

The runtime behavior must be aligned with the normative confidence rule
before full implementation conformance is claimed.

## 9. Error codes

Only these four error codes are defined:

| Error code | Meaning |
|---|---|
| INVALID_REQUEST | Malformed request, missing required data, or invalid scene structure |
| UNSUPPORTED_OBJECT | Requested object type is not RED_BLOCK |
| INVALID_STATION | A station reference is not one of the four defined stations |
| PLAN_NOT_POSSIBLE | The request is valid but cannot safely be planned |

No additional error code may be introduced without joint specification approval.

## 10. Safety and responsibility

The planner validates the scene information supplied to it.
The simulator is responsible for providing accurate physical state,
occupancy, and reachability information.

The planner must not invent coordinates, assume reachability, choose
ambiguous objects, or produce a plan for an occupied destination.

## 11. Approval

This document and its schemas are drafts until reviewed and approved
by both collaborators. The same approved files must be used by the
planner and simulation workstreams.

## Changelog

- v2.1 (18 Dec 2026): `destination_station` is optional; when it is absent the planner reads the destination from the instruction (section 4.1). Approved by Rekha (planner) and Rishi (robot) on commit 3765253.
