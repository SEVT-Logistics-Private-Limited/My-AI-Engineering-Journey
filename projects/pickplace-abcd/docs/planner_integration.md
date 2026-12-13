# Planner integration (Plan Spec v2)

How the robot (this project) talks to the planner service (the planner side, `Robot_Brain_project/spec_v2`), what it
checks, and how to test a planner against the robot. The contract is the planner side's **Plan Spec v2 (DRAFT)**,
vendored byte for byte in [`src/pickplace_abcd/planning/spec_v2/`](../src/pickplace_abcd/planning/spec_v2/README.md)
(source commit `3e0af66`).

## The exchange

| Step | Robot | Planner |
|---|---|---|
| 1 | Reads the typed instruction with its rule reading (`planning/rules.py`): the destination, and "from X" if said. Refuses what it cannot read (no motion) | |
| 2 | Looks with all four cameras, 3 times; the block must be at exactly one station | |
| 3 | `POST /plan` with a v2 request (below), checked against the request schema before it is sent | Validates, plans or refuses |
| 4 | Checks the answer: a plan must follow the plan schema **and** answer this request (PLACE = the requested destination, FIND/PICK = the requested object); a refusal must follow the error schema | 200 + plan, or 400/422 + v2 error |
| 5 | Runs FIND, PICK, PLACE, END on the arm; or stops before any motion on a refusal | |

What the robot sends, for "move the block to station C" with the block at A:

```json
{
  "spec_version": "2",
  "instruction": "move the block to station C",
  "destination_station": "STATION_C",
  "object_id": "RED_BLOCK_01",
  "scene": {
    "objects": [{"id": "RED_BLOCK_01", "type": "RED_BLOCK", "current_station": "STATION_A"}],
    "stations": [
      {"name": "STATION_A", "reachable": true, "occupant_ids": ["RED_BLOCK_01"]},
      {"name": "STATION_B", "reachable": true, "occupant_ids": []},
      {"name": "STATION_C", "reachable": true, "occupant_ids": []},
      {"name": "STATION_D", "reachable": true, "occupant_ids": []}
    ]
  }
}
```

The robot's scene always has its one block (id `RED_BLOCK_01`, where the cameras see it) and all four stations
reachable (the joint-limit audit). Multi-object, unreachable and occupied scenes do not come from this robot; the
shared cases still test them.

## Client behaviour (`planning/client.py`)

| Planner answer | Robot |
|---|---|
| HTTP 200, a plan that passes both checks | Runs it |
| HTTP 400 / 422, a valid v2 error body | Stops before any motion, reports the code (stage `plan`) |
| No answer within **5 s** in total, connection error, another status, a body outside the schema, a plan for another destination or object, a plan below 0.90 | The rule planner answers instead; the record says `fallback` and why |
| `GET /healthz` | Healthy only for `{"status": "ok", "spec_version": "2"}` |

Bodies over 64 KiB are not read. In the gates a fallback counts as a failure: every plan must come from the planner.

## Testing a planner against the robot

Serve the planner, then run the Phase 7 gate against it (the shared cases over HTTP, the stop-before-motion test,
and commands through the executor):

```bash
python scripts/executor_gate.py --seeds 35000-38599 --scale 0.05 --planner-url http://127.0.0.1:8000
```

`python scripts/run_task.py --to C --planner-url http://127.0.0.1:8000` runs single commands. `planning/server.py`
is the robot side's rule planner behind the same endpoints, for comparison.

### Measured: the planner side's own server, end to end

The planner side's `api_v2` at commit `3e0af66`, served with `uvicorn api_v2:app --port 8000` from inside
`spec_v2/`, on the same machine as the robot. Tuning seeds; this is a smoke test, not a gate:

```bash
python scripts/executor_gate.py --seeds 39000-42599 --scale 0.02 --workers 1 --planner-url http://127.0.0.1:8000
```

| Test | Result |
|---|---|
| Health | `{"status": "ok", "spec_version": "2"}`: healthy |
| Contract: 60 shared cases over HTTP | 60/60 (every category full); answer 1.61 ms mean, 6.3 ms max |
| Stops: error answers stop the robot before motion | 34/34; max joint/pose change 2.37e-07 |
| Matrix: 12 pairs x 6 commands through the executor | 72/72; every plan from the planner (no fallback); block at b only and seen at b only 72/72 |
| Place error / swing slip | 4.37 mm mean, 15.27 mm max / 1.55 mm max |
| Plan time inside a command | 2.96 ms mean, 7.26 ms max; 2.31 s per command |

The full Phase 9 gate (1,200 commands end to end, on gate seeds) runs once the planner is deployed and the spec is
approved.

## Notes on the draft for the planner side

Checked on the planner side's commit `3e0af66`: its tests pass (22/22), and its planner answers all 60 shared
cases with the expected plan or error code (the 25 error fixtures carry placeholder messages, so codes are
compared, not messages). Points to settle before approval:

1. **Who reads the instruction.** The request requires `destination_station` and the planner does not read
   `instruction`. The robot fills the field from its own rule reading of exact phrases, so a trained planner's
   language understanding is not used, and Phase 9's test (held-out wordings x 12 pairs) would test the robot's
   rules. Suggested: make `destination_station` optional; when it is absent, the planner reads the instruction.
2. **Health body.** v1 answered `{"ok": true, "model": ..., "loaded": true}`; v2 answers `{"status": "ok",
   "spec_version": "2"}`. A model-backed service should also say when its model is loaded (a cold start can take
   about 13 s), e.g. add `"loaded": true`.
3. **Confidence.** v2 has the planner refuse below 0.90 (`PLAN_NOT_POSSIBLE`), so the robot never sees a
   low-confidence plan to confirm; a plan below 0.90 breaks the plan schema and is not used.
4. **Check order.** An unknown destination with no red block in the scene gives `PLAN_NOT_POSSIBLE`, not
   `INVALID_STATION` (the object is selected before the destination is checked). The robot's rule planner keeps
   the same order so both agree; if it changes, add a shared case for it.
5. **Running it.** `api_v2.py` imports its modules by top-level name, so it runs only from inside `spec_v2/`;
   a pinned requirements file, a Dockerfile and CI for `tests_v2` are needed before deployment.
