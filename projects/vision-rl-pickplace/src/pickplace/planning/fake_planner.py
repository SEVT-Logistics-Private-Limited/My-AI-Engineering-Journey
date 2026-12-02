"""The fake planner: simple rules with the real planner's API, so the body never waits for the brain.

It stands in for the real model early on, in tests, and as the fallback when the planner
is slow or down (``client.PlannerClient``). It understands one kind of request: *put the
block in a coloured zone*, in the many ways people say it. Everything else is
``unsupported`` (nothing to do with the robot) or ``cannot_plan`` (understood, but it names
something that is not in the scene: a blue block, a red zone).
"""

from __future__ import annotations

import re
import time

from .spec import (
    MAX_INSTRUCTION_CHARS, EndStep, FindStep, PickStep, PlaceStep, PlanRequest, PlanResponse, PlannerRejected,
)

MODEL = "fake-rules@v1"
# The rules are deterministic and answer only on an exact match (anything else is refused), so a plan
# they give is the plan their rules mean: confidence 1.0, by definition (PLAN_SPEC.md, "confidence").
CONFIDENCE = 1.0

OBJECT_NOUNS = frozenset({"block", "cube", "box", "brick"})
ZONE_NOUNS = frozenset({"zone", "area", "space", "square", "spot", "pad", "patch", "region", "target", "corner"})
# Colour word -> the scene name it stands for. Block colours and zone colours never overlap in v1.
ZONE_COLOURS = {"green": "GREEN_ZONE", "blue": "BLUE_ZONE", "purple": "PURPLE_ZONE", "violet": "PURPLE_ZONE"}
OBJECT_COLOURS = {"red": "RED_BLOCK"}
OTHER_COLOURS = frozenset({"yellow", "orange", "pink", "black", "white", "brown", "grey", "gray", "cyan"})
KNOWN_COLOURS = frozenset(ZONE_COLOURS) | frozenset(OBJECT_COLOURS) | OTHER_COLOURS

_WORD = re.compile(r"[a-z]+")


def _reject(code: str, message: str) -> PlannerRejected:
    return PlannerRejected(code, message)


class FakePlanner:
    """``plan(request)`` returns a ``PlanResponse`` or raises ``PlannerRejected``."""

    model = MODEL

    def plan(self, request: PlanRequest) -> PlanResponse:
        t0 = time.perf_counter()
        words = _WORD.findall(request.instruction.lower())
        if not words or len(request.instruction) > MAX_INSTRUCTION_CHARS:
            raise _reject("bad_request", "the instruction is empty or too long")
        obj = self._object(words, request)
        zone = self._zone(words, request)
        steps = [FindStep(action="FIND", object=obj), PickStep(action="PICK", object=obj),
                 PlaceStep(action="PLACE", location=zone), EndStep(action="END")]
        return PlanResponse(steps=steps, confidence=CONFIDENCE, model=MODEL,
                            latency_ms=int(round(1000 * (time.perf_counter() - t0))))

    # ------------------------------------------------------------------ rules
    def _object(self, words: list[str], request: PlanRequest) -> str:
        """The block being moved. ``unsupported`` if the words never mention one."""
        found = [i for i, w in enumerate(words) if w in OBJECT_NOUNS]
        if not found:
            raise _reject("unsupported", "I can only move the block into a coloured zone")
        for i in found:
            colour = words[i - 1] if i > 0 and words[i - 1] in KNOWN_COLOURS else None
            if colour is not None and colour not in OBJECT_COLOURS:
                raise _reject("cannot_plan", f"I can't see a {colour} block")
        name = OBJECT_COLOURS["red"]
        if name not in request.objects:
            raise _reject("cannot_plan", "there is no block in the scene")
        return name

    def _zone(self, words: list[str], request: PlanRequest) -> str:
        """The zone to put it in: a colour word that does not describe the block."""
        colour: str | None = None
        for i, w in enumerate(words):
            nxt = words[i + 1] if i + 1 < len(words) else ""
            before_zone = nxt in ZONE_NOUNS
            if w in ZONE_COLOURS and nxt not in OBJECT_NOUNS:
                colour = w
                break
            if before_zone and w not in OBJECT_NOUNS and w not in ("the", "a", "an", "in", "to", "into", "on", "onto"):
                colour = w                      # "orange zone": a zone that does not exist
                break
        if colour is None:
            raise _reject("unsupported", "tell me which zone: green, blue or purple")
        name = ZONE_COLOURS.get(colour)
        if name is None:
            raise _reject("cannot_plan", f"there is no {colour} zone")
        if name not in request.locations:
            raise _reject("cannot_plan", f"there is no {colour} zone in this scene")
        return name


__all__ = ["FakePlanner", "MODEL"]
