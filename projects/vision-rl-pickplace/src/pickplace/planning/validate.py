"""Checks a plan before anything moves. A model's output is never trusted blindly.

``validate_plan`` is pure (names and order only; no simulator) and rejects, with a message a
person can read:

* names that are not in this scene (``unknown_name``)
* ``PICK`` without a ``FIND`` of the same object first (``pick_before_find``)
* ``PLACE`` while nothing is held, e.g. before ``PICK`` (``place_before_pick``) and a ``PICK`` while
  already holding something (``already_holding``)
* no ``END`` (``no_end``), steps after ``END`` (``steps_after_end``), too many steps (``too_many_steps``)
* a plan that never picks anything up and puts it down (``nothing_to_do``)
* anything but exactly ``FIND o, PICK o, PLACE l, END`` (``wrong_sequence``): spec v1's only plan shape;
  the schema checks the order, this also checks that FIND and PICK name the same object
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from .names import spoken, the

if TYPE_CHECKING:        # steps are read by their ``action``: this module needs no pydantic at run time
    from .spec import Step

MAX_PLAN_STEPS = 8


class PlanProblem(Exception):
    """Why a plan cannot run: ``code`` for logs and tests, ``message`` for the person at the page."""

    def __init__(self, code: str, message: str, step: int | None = None):
        super().__init__(f"{code}: {message}")
        self.code, self.message = code, message
        self.step = step                 # index of the offending step, if one is to blame


def validate_plan(steps: Sequence[Step], objects: Sequence[str], locations: Sequence[str],
                  max_steps: int = MAX_PLAN_STEPS) -> None:
    """Raise ``PlanProblem`` for the first thing wrong with ``steps``; return None if it can run."""
    if len(steps) > max_steps:
        raise PlanProblem("too_many_steps", f"That plan has {len(steps)} steps; I run at most {max_steps}.")
    found: set[str] = set()
    held: str | None = None
    placed = False
    ended = False
    for i, step in enumerate(steps):
        if ended:
            raise PlanProblem("steps_after_end", "The plan has steps after END.", i)
        action = step.action
        if action in ("FIND", "PICK") and step.object not in objects:
            raise PlanProblem("unknown_name", _unknown(step.object, "object", objects), i)
        if action == "FIND":
            found.add(step.object)
        elif action == "PICK":
            if step.object not in found:
                raise PlanProblem("pick_before_find", f"The plan picks up {the(step.object)} without finding it first.", i)
            if held is not None:
                raise PlanProblem("already_holding", f"The plan picks up {the(step.object)} while already holding "
                                                     f"{the(held)}.", i)
            held = step.object
        elif action == "PLACE":
            if step.location not in locations:
                raise PlanProblem("unknown_name", _unknown(step.location, "place", locations), i)
            if held is None:
                raise PlanProblem("place_before_pick", f"The plan places something at {the(step.location)} before "
                                                       "picking anything up.", i)
            held, placed = None, True
        elif action == "END":
            ended = True
    if not ended:
        raise PlanProblem("no_end", "The plan never ends: it has no END step.")
    if not placed:
        raise PlanProblem("nothing_to_do", "The plan never puts anything down.")
    actions = [step.action for step in steps]
    if actions != ["FIND", "PICK", "PLACE", "END"] or steps[0].object != steps[1].object:
        raise PlanProblem("wrong_sequence", "A v1 plan is exactly: FIND the block, PICK the same block, "
                                            f"PLACE it, END. This one is {', '.join(actions)}.")


def _unknown(name: str, kind: str, known: Sequence[str]) -> str:
    options = ", ".join(spoken(n) for n in known)
    return f"I don't know a {kind} called {spoken(name)!r} here. I know: {options}."


__all__ = ["MAX_PLAN_STEPS", "PlanProblem", "validate_plan"]
