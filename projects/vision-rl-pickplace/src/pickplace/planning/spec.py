"""The plan agreement, spec v1: request, response, error and health bodies of the planner's API.

Mirrors ``tests/fixtures/plan_spec_v1/PLAN_SPEC.md`` and ``plan_schema.json`` (the files the
planner repo owns); ``tests/test_planning_spec.py`` checks that this module and the schema
accept and reject the same documents. A change needs both people and a new ``SPEC_VERSION``.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

SPEC_VERSION = "1"
MAX_INSTRUCTION_CHARS = 200
MAX_STEPS = 16
NAME_PATTERN = r"^[A-Z][A-Z0-9_]{0,63}$"

# The v1 vocabulary: every name the spec knows. A request's scene lists say which of these exist right
# now (restricted decoding chooses among them); a name outside the vocabulary is a bad_request, and a
# new object or location needs a new spec version, agreed by both sides.
OBJECTS_V1 = ("RED_BLOCK",)
LOCATIONS_V1 = ("GREEN_ZONE", "BLUE_ZONE", "PURPLE_ZONE")
# A v1 plan is exactly these four actions, in this order (schema: prefixItems).
SEQUENCE_V1 = ("FIND", "PICK", "PLACE", "END")

ErrorCode = Literal["unsupported", "cannot_plan", "bad_request"]
Name = Annotated[str, Field(pattern=NAME_PATTERN)]
ObjectName = Literal["RED_BLOCK"]
LocationName = Literal["GREEN_ZONE", "BLUE_ZONE", "PURPLE_ZONE"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FindStep(_Model):
    action: Literal["FIND"]
    object: ObjectName


class PickStep(_Model):
    action: Literal["PICK"]
    object: ObjectName


class PlaceStep(_Model):
    action: Literal["PLACE"]
    location: LocationName


class EndStep(_Model):
    action: Literal["END"]


Step = Annotated[FindStep | PickStep | PlaceStep | EndStep, Field(discriminator="action")]
_STEPS = TypeAdapter(list[Step])


def step_text(step: Step) -> str:
    """``FIND RED_BLOCK``, ``PLACE GREEN_ZONE``, ``END``: how a step reads in logs and messages."""
    if isinstance(step, (FindStep, PickStep)):
        return f"{step.action} {step.object}"
    if isinstance(step, PlaceStep):
        return f"PLACE {step.location}"
    return "END"


def parse_steps(raw: list[dict[str, Any]]) -> list[Step]:
    return _STEPS.validate_python(raw)


class PlanRequest(_Model):
    spec_version: Literal["1"] = SPEC_VERSION
    instruction: str = Field(min_length=1, max_length=MAX_INSTRUCTION_CHARS)
    objects: list[ObjectName] = Field(min_length=1)
    locations: list[LocationName] = Field(min_length=1)

    @field_validator("objects", "locations")
    @classmethod
    def _unique(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("names must be unique")
        return v


class PlanResponse(_Model):
    spec_version: Literal["1"] = SPEC_VERSION
    steps: list[Step] = Field(min_length=len(SEQUENCE_V1), max_length=len(SEQUENCE_V1))
    # The planner's estimate that this is the plan meant, in [0, 1]. Each planner documents how it gets
    # it (PLAN_SPEC.md); the simulation shows it but never acts on it.
    confidence: float = Field(ge=0.0, le=1.0)
    model: str = Field(min_length=1, max_length=128)
    latency_ms: int = Field(ge=0)

    @model_validator(mode="after")
    def _exactly_find_pick_place_end(self) -> PlanResponse:
        actions = tuple(st.action for st in self.steps)
        if actions != SEQUENCE_V1:
            raise ValueError(f"a v1 plan is exactly {', '.join(SEQUENCE_V1)}; got {', '.join(actions)}")
        return self


class PlanError(_Model):
    error: ErrorCode
    message: str = Field(max_length=500)


class Health(_Model):
    ok: bool
    model: str
    loaded: bool


class PlannerRejected(Exception):
    """The planner understood the request and said no (HTTP 422): not an outage, so no fallback."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code, self.message = code, message


__all__ = [
    "EndStep", "ErrorCode", "FindStep", "Health", "LOCATIONS_V1", "MAX_INSTRUCTION_CHARS", "MAX_STEPS", "OBJECTS_V1",
    "PickStep", "PlaceStep", "PlanError", "PlanRequest", "PlanResponse", "PlannerRejected", "SEQUENCE_V1",
    "SPEC_VERSION", "Step",
    "parse_steps", "step_text",
]
