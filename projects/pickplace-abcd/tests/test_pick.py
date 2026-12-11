"""The ABCD pick's narrow-hold check and the place check, as units (the episodes: test_release.py)."""

from types import SimpleNamespace

import numpy as np
import pytest

from pickplace.pick_recovery import DIAGONAL_HOLD_FRACTION, PickRun
from pickplace_abcd import equivalence as E
from pickplace_abcd.pick import NARROW, NARROW_HOLD_FRACTION, ABCDPick
from pickplace_abcd.release import ABCDRelease

SIZE = 0.04


def _picker() -> ABCDPick:
    env = SimpleNamespace(cfg=SimpleNamespace(object=SimpleNamespace(size=SIZE)))
    return ABCDPick(env, policy=lambda o: np.zeros(4), done=lambda info: True, steps_per_try=1)


def _run(width: float) -> PickRun:
    obs = np.zeros(10)
    obs[3] = width
    return PickRun(obs, {})


@pytest.mark.parametrize("width, expected", [
    (0.0258, NARROW),                                   # narrowest edge hold measured (10093@A)
    (0.0387, NARROW),                                   # widest edge hold measured (10173@D)
    (NARROW_HOLD_FRACTION * SIZE - 1e-6, NARROW),
    (NARROW_HOLD_FRACTION * SIZE, None),
    (0.0395, None),                                     # narrowest face-to-face hold measured
    (0.0416, None),
    (DIAGONAL_HOLD_FRACTION * SIZE, None),
    (DIAGONAL_HOLD_FRACTION * SIZE + 1e-6, "diagonal"), # the live check is unchanged
])
def test_hold_check(width, expected):
    assert _picker()._check_hold(_run(width)) == expected


def test_threshold_sits_between_the_measured_groups():
    assert 0.0387 < NARROW_HOLD_FRACTION * SIZE < 0.0395


def test_requires_the_live_supervised_pick():
    env = SimpleNamespace(cfg=SimpleNamespace(rl=SimpleNamespace(pick_recovery=False)))
    with pytest.raises(ValueError, match="pick_recovery"):
        ABCDRelease(env, model=None)


def test_unknown_loop_is_refused():
    with pytest.raises(ValueError, match="unknown loop"):
        E.run_condition(E.Condition("x", "live", "FRONT", "ground_truth", loop="other"), 1, 10000)


# ---------------------------------------------------------------- the place check (release.check_place)
def _result(outcome="success", cam=(0.5, 0.0, 0.02), goal=(0.5, 0.0)):
    from pickplace.pipeline import Outcome, PickPlaceResult, PickResult

    r = PickPlaceResult(Outcome(outcome), PickResult(Outcome.SUCCESS), np.array(goal), np.array([0.4, 0.0]))
    if cam is not None:
        r.camera_position = np.array(cam)
        r.camera_goal_error = float(np.linalg.norm(r.camera_position[:2] - r.goal_xy))
    return r


@pytest.fixture(scope="module")
def cfg():
    from pickplace.config import load_config

    return load_config()


def test_place_check_accepts_a_flat_cube_on_the_goal(cfg):
    from pickplace_abcd.release import check_place

    assert check_place(_result(), cfg) is None


@pytest.mark.parametrize("kwargs, expected", [
    ({"outcome": "dropped_in_transit"}, "dropped"),
    ({"outcome": "place_unreachable"}, "place_unreachable"),
    ({"cam": None}, "not seen"),
    ({"cam": (0.5, 0.0, 0.035)}, "not flat"),            # on an edge: top about 17 mm high
])
def test_place_check_reasons(cfg, kwargs, expected):
    from pickplace_abcd.release import check_place

    assert check_place(_result(**kwargs), cfg) == expected


def test_place_check_judges_the_goal_with_the_camera_margin(cfg):
    from pickplace.place_recovery import GOAL_MARGIN
    from pickplace_abcd.release import check_place

    edge = float(cfg.place.goal_tolerance) - GOAL_MARGIN
    assert check_place(_result(cam=(0.5 + edge - 1e-4, 0.0, 0.02)), cfg) is None
    assert check_place(_result(cam=(0.5 + edge + 1e-4, 0.0, 0.02)), cfg) == "off goal"


def test_place_check_uses_only_robot_side_signals(cfg):
    """Toppled / missed_goal (simulator truth) do not steer the check: only the camera does."""
    from pickplace_abcd.release import check_place

    assert check_place(_result(outcome="toppled"), cfg) is None
    assert check_place(_result(outcome="missed_goal"), cfg) is None
