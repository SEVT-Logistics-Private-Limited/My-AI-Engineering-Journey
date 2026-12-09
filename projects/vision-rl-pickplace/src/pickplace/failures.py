"""One failure label per run: which stage failed (ROADMAP.md, "Quality bar: zero failures").

Every evaluation and the live page's episode log give a failed run one of four labels, so simulation and
hardware results break down the same way:

    plan        the plan was wrong, refused, or did not pass its checks
    perception  the camera did not find the object, or lost it and could not find it again
    grasp       the object was not picked up and lifted (missed, slipped, pushed away, out of reach)
    place       the held object did not end up released, upright and at rest in the right place

A success has no label (``None``). The mapping is the single source for every outcome name the controllers
report (``pipeline.Outcome``, ``task.PlaceOutcome``, the executor's modes and the evaluators' causes); an unknown
name raises, so a new outcome cannot be counted silently under the wrong stage.
"""

from __future__ import annotations

STAGES: tuple[str, ...] = ("plan", "perception", "grasp", "place")

# Outcome names as the controllers report them -> the stage that failed.
_OUTCOME_STAGE: dict[str, str | None] = {
    "success": None,
    # the classical pipeline's pick stages (pipeline.Outcome)
    "not_detected": "perception",
    "out_of_workspace": "perception",       # the camera put the object outside the workspace
    "unreachable": "grasp",
    "grasp_failed": "grasp",
    "pick_failed": "grasp",                 # evaluate.py: the learned pick did not lift the cube
    "not_lifted": "grasp",
    # carrying and setting down (pipeline.Outcome, task.PlaceOutcome)
    "place_unreachable": "place",
    "dropped_in_transit": "place",
    "not_released": "place",
    "released_too_high": "place",
    "not_at_rest": "place",
    "toppled": "place",
    "left_workspace": "place",
    "too_close": "place",
    "missed_goal": "place",
}

# The plan executor's modes (planning/executor.py) -> the stage a failure in that mode belongs to.
_MODE_STAGE: dict[str, str] = {
    "find": "perception",       # FIND never saw the object
    "refind": "perception",     # a retry could not see the object again
    "pick": "grasp",
    "regrasp": "grasp",         # PLACE's retry had to pick the dropped object up again
    "place": "place",
}

# evaluate_instructions.py's earlier cause names -> stages.
_CAUSE_STAGE: dict[str, str] = {
    "planner": "plan",
    "plan": "plan",
    "perception": "perception",
    "pick": "grasp",
    "grasp": "grasp",
    "place": "place",
}


def stage_of_outcome(outcome: str) -> str | None:
    """The stage behind a controller's outcome name (``None`` for success). Unknown names raise ``KeyError``."""
    key = str(getattr(outcome, "value", outcome))
    if key not in _OUTCOME_STAGE:
        raise KeyError(f"no failure stage for outcome {key!r}: add it to pickplace.failures")
    return _OUTCOME_STAGE[key]


def stage_of_mode(mode: str) -> str:
    """The stage behind a failure in one of the plan executor's modes."""
    if mode not in _MODE_STAGE:
        raise KeyError(f"no failure stage for executor mode {mode!r}: add it to pickplace.failures")
    return _MODE_STAGE[mode]


def stage_of_cause(cause: str) -> str:
    if cause not in _CAUSE_STAGE:
        raise KeyError(f"no failure stage for cause {cause!r}: add it to pickplace.failures")
    return _CAUSE_STAGE[cause]


def breakdown(stages: list[str | None]) -> dict[str, int]:
    """Failures per stage, every stage listed (zeros included), in ``STAGES`` order."""
    out = {s: 0 for s in STAGES}
    for s in stages:
        if s is not None:
            out[s] += 1
    return out


def format_breakdown(stages: list[str | None]) -> str:
    """``plan 0 · perception 0 · grasp 1 · place 0``."""
    return " · ".join(f"{s} {n}" for s, n in breakdown(stages).items())


__all__ = ["STAGES", "breakdown", "format_breakdown", "stage_of_cause", "stage_of_mode", "stage_of_outcome"]
