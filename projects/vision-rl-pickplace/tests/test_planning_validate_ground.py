"""B2: the validator rejects bad plans with friendly messages; grounding returns the right coordinates."""

from types import SimpleNamespace

import numpy as np
import pytest
from pydantic import ValidationError

from pickplace.planning.ground import (
    GroundingError, Located, check_reachable, ground_location, ground_object, ground_plan,
)
from pickplace.planning.spec import parse_steps, step_text
from pickplace.planning.validate import MAX_PLAN_STEPS, PlanProblem, validate_plan
from pickplace.zones import zones_from_config

OBJECTS, LOCATIONS = ["RED_BLOCK"], ["GREEN_ZONE", "BLUE_ZONE", "PURPLE_ZONE"]
F, P = {"action": "FIND", "object": "RED_BLOCK"}, {"action": "PICK", "object": "RED_BLOCK"}
L = {"action": "PLACE", "location": "GREEN_ZONE"}
END = {"action": "END"}


def check(raw: list[dict]) -> None:
    """The validator on its own, as plain step objects: it must hold even for names and shapes the
    spec's models refuse first (defence in depth: it reads only ``action``/``object``/``location``)."""
    validate_plan([SimpleNamespace(**st) for st in raw], OBJECTS, LOCATIONS)


def test_the_spec_models_refuse_names_outside_the_v1_vocabulary():
    for raw in ([{"action": "FIND", "object": "BLUE_BLOCK"}], [{"action": "PLACE", "location": "RED_ZONE"}]):
        with pytest.raises(ValidationError):
            parse_steps(raw)


def problem(raw: list[dict]) -> PlanProblem:
    with pytest.raises(PlanProblem) as exc:
        check(raw)
    return exc.value


def test_the_normal_plan_is_accepted_and_nothing_else():
    check([F, P, L, END])
    assert problem([F, F, P, L, END]).code == "wrong_sequence"     # spec v1 revision 2: exactly four steps


@pytest.mark.parametrize("raw, code, step, words", [
    ([{"action": "FIND", "object": "BLUE_BLOCK"}, P, L, END], "unknown_name", 0, "blue block"),
    ([F, {"action": "PICK", "object": "GREEN_ZONE"}, L, END], "unknown_name", 1, "green zone"),
    ([F, P, {"action": "PLACE", "location": "RED_ZONE"}, END], "unknown_name", 2, "red zone"),
    ([F, P, {"action": "PLACE", "location": "RED_BLOCK"}, END], "unknown_name", 2, "red block"),
    ([P, L, END], "pick_before_find", 0, "without finding it"),
    ([L, F, P, END], "place_before_pick", 0, "before picking anything up"),
    ([F, L, P, END], "place_before_pick", 1, "before picking"),
    ([F, P, L, L, END], "place_before_pick", 3, "before picking"),
    ([F, P, P, L, END], "already_holding", 2, "already holding"),
    ([F, P, L], "no_end", None, "no END"),
    ([F, P, L, END, F], "steps_after_end", 4, "after END"),
    ([F, P, L, END, END], "steps_after_end", 4, "after END"),
    ([F, END], "nothing_to_do", None, "never puts anything down"),
    ([END], "nothing_to_do", None, "never puts anything down"),
])
def test_each_rejection_rule(raw, code, step, words):
    err = problem(raw)
    assert (err.code, err.step) == (code, step)
    assert words in err.message
    assert str(err).startswith(code)


def test_too_many_steps():
    err = problem([F] * MAX_PLAN_STEPS + [P, L, END])
    assert err.code == "too_many_steps" and str(MAX_PLAN_STEPS) in err.message


def test_unknown_names_are_listed_for_the_person():
    assert "red block" in problem([{"action": "FIND", "object": "BLUE_BLOCK"}, END]).message
    assert "green zone, blue zone, purple zone" in problem([F, P, {"action": "PLACE", "location": "RED_ZONE"}, END]).message


def test_the_validator_follows_the_scene_not_a_fixed_list():
    steps = parse_steps([F, P, {"action": "PLACE", "location": "BLUE_ZONE"}, END])
    validate_plan(steps, OBJECTS, LOCATIONS)
    with pytest.raises(PlanProblem, match="unknown_name"):
        validate_plan(steps, OBJECTS, ["GREEN_ZONE"])
    with pytest.raises(PlanProblem, match="unknown_name"):
        validate_plan(steps, ["BLUE_BLOCK"], LOCATIONS)


# ---------------------------------------------------------------- grounding
class FakeScene:
    def __init__(self, position=(0.52, -0.08, 0.02), seen=True, names=("RED_BLOCK",)):
        self.position, self.seen, self.names, self.asked = np.array(position), seen, names, []

    def locate(self, name, source):
        self.asked.append((name, source))
        return Located(self.position, self.seen, source) if name in self.names else None


def test_an_object_is_grounded_where_the_camera_puts_it(cfg):
    scene = FakeScene()
    np.testing.assert_allclose(ground_object("RED_BLOCK", scene, cfg), [0.52, -0.08, 0.02])
    assert scene.asked == [("RED_BLOCK", "camera")]


def test_the_ground_truth_switch_asks_the_simulator_instead(cfg):
    scene = FakeScene()
    ground_object("RED_BLOCK", scene, cfg, source="truth")
    assert scene.asked == [("RED_BLOCK", "truth")]


def test_an_object_that_is_not_in_the_scene_or_not_visible_is_a_friendly_error(cfg):
    with pytest.raises(GroundingError, match="isn't in this scene") as exc:
        ground_object("BLUE_BLOCK", FakeScene(), cfg)
    assert exc.value.code == "unknown_object" and "blue block" in exc.value.message
    with pytest.raises(GroundingError, match="camera doesn't find it") as exc:
        ground_object("RED_BLOCK", FakeScene(seen=False), cfg)
    assert exc.value.code == "not_visible"


@pytest.mark.parametrize("xy", [(0.9, 0.0), (0.1, 0.0), (0.5, 0.5), (0.5, -0.5)])
def test_an_object_out_of_reach_is_refused(cfg, xy):
    with pytest.raises(GroundingError, match="outside my workspace") as exc:
        ground_object("RED_BLOCK", FakeScene(position=(*xy, 0.02)), cfg)
    assert exc.value.code == "unreachable"


@pytest.mark.parametrize("name, centre", [("GREEN_ZONE", (0.47, -0.12)), ("BLUE_ZONE", (0.47, 0.12)),
                                          ("PURPLE_ZONE", (0.58, 0.0))])
def test_a_location_is_grounded_to_its_zone_centre(cfg, name, centre):
    zone = ground_location(name, zones_from_config(cfg), cfg)
    np.testing.assert_allclose(zone.center, centre)


def test_an_unknown_location_is_a_friendly_error(cfg):
    with pytest.raises(GroundingError, match="no red zone") as exc:
        ground_location("RED_ZONE", zones_from_config(cfg), cfg)
    assert exc.value.code == "unknown_location"


def test_every_zone_centre_is_reachable(cfg):
    for z in zones_from_config(cfg).values():
        check_reachable(z.center, cfg)


def test_the_plan_is_grounded_to_the_zone_its_place_step_names(cfg):
    zones = zones_from_config(cfg)
    plan = parse_steps([F, P, {"action": "PLACE", "location": "PURPLE_ZONE"}, END])
    assert ground_plan(plan, zones, cfg).name == "PURPLE_ZONE"
    with pytest.raises(GroundingError, match="exactly one PLACE"):
        ground_plan(parse_steps([F, P, L, F, P, L, END]), zones, cfg)


def test_the_readable_form_of_a_plan():
    assert [step_text(s) for s in parse_steps([F, P, L, END])] == ["FIND RED_BLOCK", "PICK RED_BLOCK", "PLACE GREEN_ZONE", "END"]
