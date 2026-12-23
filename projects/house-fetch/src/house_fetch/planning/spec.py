"""The robot's checks of a planner answer: schema, then rule, then scene (Plan Spec v3, sections 5 to 8).

The files in ``spec_v3/`` belong to the planner side and are never edited here; this module only loads them.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

from jsonschema import Draft202012Validator

SPEC = Path(__file__).parent / "spec_v3"
VERSION = "3"
MIN_CONFIDENCE = 0.90


def _load(name: str) -> Any:
    return json.loads((SPEC / name).read_text(encoding="utf-8"))


def _reference() -> ModuleType:
    where = importlib.util.spec_from_file_location("house_fetch.planning.reference_planner_v3",
                                                   SPEC / "reference_planner_v3.py")
    module = importlib.util.module_from_spec(where)
    where.loader.exec_module(module)
    return module


reference = _reference()                # the rule planner: the robot's own copy, used as the fallback
REQUEST = Draft202012Validator(_load("request_schema_v3.json"))
PLAN = Draft202012Validator(_load("plan_schema_v3.json"))
ERROR = Draft202012Validator(_load("error_response_schema_v3.json"))
ERROR_CODES = ("INVALID_REQUEST", "UNSUPPORTED_OBJECT", "INVALID_LOCATION", "PLAN_NOT_POSSIBLE")


class Rejected(Exception):
    """A planner answer the robot does not accept. ``by`` is schema, rule or scene."""

    def __init__(self, by: str, why: str):
        super().__init__(f"{by}: {why}")
        self.by = by


def request(instruction: str, scene: dict) -> dict:
    return {"spec_version": VERSION, "instruction": instruction, "scene": scene}


def check_plan(body: Any, asked: dict) -> None:
    """Raise ``Rejected`` unless ``body`` is a plan the robot may run for this request."""
    if e := next(PLAN.iter_errors(body), None):
        raise Rejected("schema", e.message[:200])
    if body["confidence"] < MIN_CONFIDENCE:
        raise Rejected("schema", f"confidence {body['confidence']} is below {MIN_CONFIDENCE}")
    steps = body["steps"]
    if steps[1]["object"] != steps[2]["object"]:
        raise Rejected("rule", "FIND and PICK name different objects")
    try:
        reference.check_scene(steps[1]["object"], steps[0]["location"], asked["scene"])
    except reference.Refused as e:
        raise Rejected("scene", e.message) from None


def check_error(body: Any) -> None:
    if e := next(ERROR.iter_errors(body), None):
        raise Rejected("schema", e.message[:200])
