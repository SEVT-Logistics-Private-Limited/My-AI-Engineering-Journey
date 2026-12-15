"""Plan Spec v2: the contract between the planner and this robot, read from the vendored files in ``spec_v2/``.

The JSON schemas are the planner side's own (copied byte for byte, see ``spec_v2/README.md``); this module only
loads them and adds the checks a schema cannot express:

* ``check_request``: the request schema (the scene schema inlined, as the planner does).
* ``check_plan``: the plan schema, plus FIND and PICK naming the same object, and (given the request) the plan
  being the answer to *that* request: the object the request selects and its destination. The robot never runs a
  plan that does not match what it asked for.

**Instruction-only requests (Phase 9, spec v2.1 amendment).** A request without ``destination_station`` asks the
planner to read the destination from ``instruction``. The vendored v2 schema still requires the field, so such a
request is checked against the same schema with only that requirement dropped (the amendment the planner side
adopts in v2.1; once v2.1 is vendored this is a no-op). For it, ``check_plan`` cannot compare PLACE with a
destination the robot did not send: the plan must still be well formed and move the requested object, and the
caller records the planner's PLACE as the destination.
* ``check_error``: the error schema (one of the four codes, a non-empty message).

Each raises ``ContractError`` with the reason; nothing is coerced or repaired.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

SPEC_DIR = Path(__file__).resolve().parent / "spec_v2"
SPEC_VERSION = "2"
OBJECT_TYPE = "RED_BLOCK"
STATIONS = ("STATION_A", "STATION_B", "STATION_C", "STATION_D")
MIN_CONFIDENCE = 0.90
ERROR_CODES = ("INVALID_REQUEST", "UNSUPPORTED_OBJECT", "INVALID_STATION", "PLAN_NOT_POSSIBLE")
ACTIONS = ("FIND", "PICK", "PLACE", "END")


class ContractError(ValueError):
    """A request, plan or error body that does not follow Plan Spec v2."""


def load(name: str) -> Any:
    with open(SPEC_DIR / name, encoding="utf-8") as f:
        return json.load(f)


def load_cases(name: str = "plan_cases_v2.jsonl") -> list[dict]:
    with open(SPEC_DIR / name, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


@cache
def _validators() -> dict[str, Draft202012Validator]:
    request = load("request_schema_v2.json")
    request["properties"]["scene"] = load("scene_schema_v2.json")     # inline the $ref, as the planner does
    instruction_only = json.loads(json.dumps(request))                  # v2.1: destination_station optional
    instruction_only["required"] = [k for k in request["required"] if k != "destination_station"]
    out = {"request": request, "request_instruction_only": instruction_only, "plan": load("plan_schema_v2.json"), "error": load("error_response_schema_v2.json"),
           "scene": load("scene_schema_v2.json")}
    for schema in out.values():
        Draft202012Validator.check_schema(schema)
    return {k: Draft202012Validator(v) for k, v in out.items()}


def _schema(kind: str, body: Any) -> None:
    errors = sorted(_validators()[kind].iter_errors(body), key=lambda e: list(e.path))
    if errors:
        where = lambda e: "/".join(str(p) for p in e.path) or "(top)"
        raise ContractError(f"{kind} does not follow the v2 schema: "
                            + "; ".join(f"{where(e)}: {e.message}" for e in errors[:5]))


def check_request(request: Any) -> None:
    """The v2 request schema; a request without ``destination_station`` is an instruction-only request (v2.1)."""
    if isinstance(request, dict) and "destination_station" not in request:
        _schema("request_instruction_only", request)
    else:
        _schema("request", request)


def instruction_only(request: dict) -> bool:
    """The planner reads the destination from the instruction (no ``destination_station`` sent)."""
    return "destination_station" not in request


def check_scene(scene: Any) -> None:
    _schema("scene", scene)


def check_error(body: Any) -> str:
    """The error code of a valid v2 error body."""
    _schema("error", body)
    return body["error"]["code"]


def check_plan(plan: Any, request: dict | None = None) -> None:
    _schema("plan", plan)
    find, pick, place = plan["steps"][:3]
    if find["object_id"] != pick["object_id"]:
        raise ContractError(f"FIND names {find['object_id']} but PICK names {pick['object_id']}")
    if request is None:
        return
    if not instruction_only(request) and place["station"] != request["destination_station"]:
        raise ContractError(f"the plan places at {place['station']}, the request asked for "
                            f"{request['destination_station']}")
    wanted = request.get("object_id")
    ids = {o["id"] for o in request["scene"]["objects"]}
    if wanted is not None and find["object_id"] != wanted:
        raise ContractError(f"the plan moves {find['object_id']}, the request selected {wanted}")
    if find["object_id"] not in ids:
        raise ContractError(f"the plan moves {find['object_id']}, which is not in the scene")


__all__ = ["ACTIONS", "ERROR_CODES", "MIN_CONFIDENCE", "OBJECT_TYPE", "SPEC_DIR", "SPEC_VERSION", "STATIONS",
           "ContractError", "check_error", "check_plan", "check_request", "check_scene", "instruction_only", "load",
           "load_cases"]
