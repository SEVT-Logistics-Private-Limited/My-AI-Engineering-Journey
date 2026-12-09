"""Every outcome a controller can report has exactly one failure stage (ROADMAP: "Quality bar: zero failures")."""

import pytest

from pickplace.failures import STAGES, breakdown, format_breakdown, stage_of_cause, stage_of_mode, stage_of_outcome
from pickplace.pipeline import Outcome
from pickplace.task import PlaceOutcome


@pytest.mark.parametrize("outcome", list(Outcome) + list(PlaceOutcome))
def test_every_controller_outcome_has_a_stage(outcome):
    stage = stage_of_outcome(outcome)
    assert (stage is None) == (outcome.value == "success")
    assert stage is None or stage in STAGES


@pytest.mark.parametrize(("outcome", "stage"), [
    ("not_detected", "perception"), ("grasp_failed", "grasp"), ("pick_failed", "grasp"), ("not_lifted", "grasp"),
    ("dropped_in_transit", "place"), ("not_released", "place"), ("toppled", "place"), ("missed_goal", "place"),
])
def test_outcomes_map_to_the_stage_that_failed(outcome, stage):
    assert stage_of_outcome(outcome) == stage


def test_an_unknown_outcome_is_an_error_not_a_silent_guess():
    with pytest.raises(KeyError, match="add it to pickplace.failures"):
        stage_of_outcome("exploded")
    with pytest.raises(KeyError):
        stage_of_mode("dance")
    with pytest.raises(KeyError):
        stage_of_cause("grounding")


@pytest.mark.parametrize(("mode", "stage"), [("find", "perception"), ("refind", "perception"), ("pick", "grasp"),
                                             ("regrasp", "grasp"), ("place", "place")])
def test_executor_modes_map_to_stages(mode, stage):
    assert stage_of_mode(mode) == stage


def test_breakdown_lists_every_stage_in_order_with_zeros():
    assert breakdown([None, "grasp", None, "grasp", "place"]) == {"plan": 0, "perception": 0, "grasp": 2, "place": 1}
    assert format_breakdown([]) == "plan 0 · perception 0 · grasp 0 · place 0"
