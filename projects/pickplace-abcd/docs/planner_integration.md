# Planner integration (Plan Spec v2)

How the robot (this project) talks to the planner service (the planner side, `Robot_Brain_project/spec_v2`), what it
checks, and how to test a planner against the robot. The contract is the planner side's **Plan Spec v2.1
(APPROVED by both collaborators, 18 Dec 2026)**, vendored byte for byte in
[`src/pickplace_abcd/planning/spec_v2/`](../src/pickplace_abcd/planning/spec_v2/README.md) (source commit `2d93d7d`,
tag `spec-v2.1`; release `planner-v2.1.0` is the same commit). Sections below that name commit `3e0af66` describe
measurements on the earlier v2 draft.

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
| No answer within **5 s** in total (a second try included), connection error, another status, a body outside the schema, a plan for another destination or object, a plan below 0.90 | The rule planner answers instead; the record says `fallback` and why |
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

The full Phase 9 gate is below.

## Phase 9: the planner reads the instruction

In Phases 7-8 the robot reads the typed instruction itself and sends `destination_station`; the planner never
reads the sentence. Phase 9 tests the full path from a typed sentence to the block at the right station, so the
planner reads it. The planner side's implementation plan (14 Dec 2026, steps S0-S9) asks for exactly this as
**spec v2.1**: `destination_station` becomes optional; when it is absent the planner reads the destination (and
an optional "from X") from `instruction`, with the same phrase grammar as the robot's rule reading.

**What changes on the robot (`reader="planner"` in `ABCDExecutor`).** The same request as above, without
`destination_station`. The robot still looks first (the scene comes from its cameras) and still checks every
answer: a plan must follow the plan schema and move the requested object, and must not place where the block
already is; a refusal stops the robot before any motion. The plan's PLACE is the destination. The robot's own
reading is recorded beside it (`robot_reading`) but never overrides the planner. Phases 7-8 (`reader="robot"`,
the default) are unchanged.

**The contract.** The vendored v2.1 request schema makes `destination_station` optional, so
`spec.check_request` checks both kinds of request against the planner side's own schema. (Before v2.1 was
vendored, the robot dropped only that requirement from the v2 schema; that stop-gap is removed.) The rule planner (`rules.plan`, `planning/server.py`) reads such
requests the way the planner side's reference does (read the sentence, then the scene, then "from X" against
where the block is), so the gate runs end to end before the planner side's release.

**The sentences (`planning/wordings.py`).** 12 pairs x 100 move sentences, and 6 refusal categories x 24 (wrong
"from", already there, two destinations, no destination, unknown station, other object), each with its start
station and expected destination or error code. They are drawn from the agreed grammar (letter, `station x`,
`STATION_X`, corner, colour zone; verbs, objects, "from X", politeness) by a generator seeded with a **key**. For
the gate the key is the planner side's frozen release commit, so no sentence exists before the release is
frozen and neither side can tune on them; anyone can regenerate the set from the key, and its SHA-256 is
recorded. The planner side's own development sentences are excluded from the draw (`--exclude`). Every sentence
is checked against the robot's rule reading as it is drawn. Cross-check: the planner side's prototype reader
(the code in its implementation plan) and the robot's rule reading agree on all 6,720 sentences of five keys.

**The gate (`scripts/phase9_gate.py`).** Health, the 60 shared v2 cases (v2.1 must still answer every v2
request), 1,200 moves and 144 refusals through the executor, camera mode, release switches on, block at any yaw,
each sentence a new session with the block at its start station. A move passes only if the plan came from the
planner (no fallback), places at the expected station, and the block ends there only, seen there only; a refusal
only if the planner gives the expected code and nothing moves. Seeds **86600-87943** (gate range, unused) are
reserved for it; if it fails, the rerun after the fix takes **87944-89287**.

```bash
python scripts/phase9_gate.py --key <planner release commit> --seeds 86600-87943 \
    --planner-url http://127.0.0.1:8000 --exclude <planner dev cases .jsonl> --json docs/data/phase9.json
```

The planner runs locally from its tagged commit (`uvicorn --app-dir spec_v2 api_v2:app --port 8000`), as in the
measurement above; no cloud deployment is needed for Phase 9.

### Phase 9 gate result (18 Dec 2026): PASS

The planner side's release `planner-v2.1.0` (commit `2d93d7d`, the same commit as tag `spec-v2.1`), served locally
from that tag with `uvicorn --app-dir spec_v2 api_v2:app --port 8000`. Robot side at `036b631`. Key = the release
commit; reserved seeds 86600-87943, first use; 4 workers ([data](data/phase9.json)).

```bash
python scripts/phase9_gate.py --key 2d93d7d67f9cf71979485004dd1d53ba864e6c3e --seeds 86600-87943 \
    --planner-url http://127.0.0.1:8000 --exclude docs/data/phase9_exclude.jsonl --workers 4 --json docs/data/phase9.json
```

| Test | Result |
|---|---|
| Health | `{"status": "ok", "spec_version": "2", "planner_version": "2.1.0", "reader": "rules"}` |
| Contract: 60 shared v2 cases over HTTP | **60/60** (every category full); answer 2.45 ms mean, 4.54 ms max |
| Moves: 12 pairs x 100 held-out sentences | **1,200/1,200**; every pair 100/100; every plan from the planner (0 fallbacks, 0 retries); block at b only and seen at b only 1,200/1,200 |
| By naming | colour 199/199, corner 270/270, letter 256/256, name 224/224, `station x` 251/251 |
| Refusals: 6 categories x 24 | **144/144** (every category 24/24, each the expected error code from the planner); nothing moved |
| Robot's own reading agrees with the planner | 1,200/1,200 (recorded only; it never overrides the planner) |
| Recoveries | pick diagonal 4, missed 4, all recovered; 0 re-places |
| Place error | 4.00 mm mean, 10.83 mm p95, 18.10 mm max (zone half-width 50 mm) |
| Plan time inside a command | 4.48 ms mean, 21.71 ms max (moves); 3.35 ms mean, 15.92 ms max (refusals) |
| Time | 2.79 s per move (mean), 5.67 s max; 1,344 commands in 931.3 s (1.44 commands/s, 4 workers) |

- **Sentence set:** SHA-256 `15b443575bfa2a661f8918a8a65b7d5ee77a1b735df0243d5b30cc477ba3bb11`; anyone can
  regenerate it from the key.
- **Excluded:** the planner side's own development sentences from the release
  ([`data/phase9_exclude.jsonl`](data/phase9_exclude.jsonl): its `plan_cases_v2_instruction.jsonl`, 61 lines, then
  `plan_cases_v2.jsonl`, 60 lines; 120 sentences, 98 unique; file SHA-256 `f53126fa...`).
- **What the planner is:** the release reads the instruction with the agreed §4.1 grammar (its health says
  `reader: "rules"`); no trained language model is involved. Phase 9 shows that the planner side's service, not the
  robot, reads held-out sentences and that the whole path holds end to end.
- **What this supports:** 0 failures in 1,200 moves bounds the move failure rate below 0.25%, and 0 in 144
  refusals below 2.1% (95% confidence), in simulation, with this release and the agreed grammar.

### Executor gate on the vendored v2.1

After vendoring the approved v2.1 files (this commit), the Phase 7 executor gate against the same release, on
tuning seeds (a check, not a gate):

```bash
python scripts/executor_gate.py --seeds 30000-33599 --scale 0.1 --workers 4 --planner-url http://127.0.0.1:8000
```

**PASS**: contract 60/60; stops 34/34 (max change 1.10e-07); matrix 360/360 (every pair 30/30, every plan from the
planner, block at b only and seen at b only 360/360); place 3.74 mm mean, 13.98 mm max; 1.34 commands/s.

### Dry runs (tuning seeds; not the gate)

Code at commit `f6ecc9a`, camera mode, release switches on, block at any yaw, 4 workers.

| Planner | Command | Result |
|---|---|---|
| The robot side's rule planner (local HTTP) | `--key prep-smoke --seeds 43000-44343 --scale 0.05` | **PASS**: health; contract 60/60; moves 60/60; refusals 6/6 |
| The planner side's prototype: its `3e0af66` plus the S4 code from its implementation plan, served with `uvicorn --app-dir spec_v2 api_v2:app` | `--key prep-dryrun-rk-prototype --seeds 44400-45743` (full size) | **PASS**: health; contract 60/60; moves **1,200/1,200** (every pair 100/100; every naming full); refusals **144/144** (every category 24/24, nothing moved) |

Full-size run against the prototype ([data](data/phase9_dryrun_prototype.json)), sentence set SHA-256
`5a973b6e...` (key `prep-dryrun-rk-prototype`):

| Measure | Value |
|---|---|
| Plans from the planner | 1,344/1,344 (0 fallbacks, 0 retries) |
| Block at b only / seen at b only | 1,200 / 1,200 |
| Robot's own reading agrees with the planner | 1,200/1,200 |
| Place error | 3.87 mm mean, 10.11 mm p95, 16.89 mm max (zone half-width 50 mm) |
| Plan time inside a command | 3.36 ms mean, 11.7 ms max |
| Time | 2.11 s per command; 1,344 commands in 11.8 min on 4 cores |

This shows the robot side, the sentence set and the gate work end to end with a planner built to the
implementation plan. It is not the Phase 9 result, which is [above](#phase-9-gate-result-18-dec-2026-pass).

## Notes on the draft for the planner side

Checked on the planner side's commit `3e0af66`: its tests pass (22/22), and its planner answers all 60 shared
cases with the expected plan or error code (the 25 error fixtures carry placeholder messages, so codes are
compared, not messages). Points raised then; the planner side's implementation plan (steps S1-S8) now settles
1-3 and 5 (the planner reads the instruction when `destination_station` is absent; health adds
`planner_version` and `reader`; pinned requirements, CI and `--app-dir` packaging), and 4 is kept as is:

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
