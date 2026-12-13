# Robot Planner — Plan Specification V2

**Status:** DRAFT — Pending approval by both collaborators
**Specification version:** 2
**Supported object:** RED_BLOCK
**Confidence threshold:** 0.90

## 1. Scope

This specification defines an independent planning contract for V2.

The planner converts a structured request and a supplied scene into
a validated four-step manipulation plan.

The natural-language instruction provides human-readable context.
Structured request fields are authoritative for deterministic planning.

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
- `destination_station`: required, non-empty structured destination
- `object_id`: optional object-instance selector
- `scene`: required current objects and station state

The `destination_station` field is authoritative for planning.
It must identify one of the four defined stations.

The `instruction` field is descriptive context only. The planner must
not extract or infer the destination from the instruction.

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
- The requested object type is RED_BLOCK.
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
