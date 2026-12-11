"""The ABCD pick: the narrow-hold check (failure F2, docs/failures.md) and its regression seeds."""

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


@pytest.mark.parametrize("station, seed", [("STATION_B", 50146), ("STATION_A", 10097)])
def test_f2_regression_edge_hold_is_put_down_and_repicked(station, seed):
    """F2: the live pick lifts the cube by two edges here and it topples on release; the ABCD pick must catch the
    narrow hold, put the cube down, pick it again and place it upright."""
    run = E.run_condition(E.Condition("f2", "station", station, "ground_truth", loop="abcd"), 1, seed)
    record = run["records"][0]
    assert run["recoveries"] == [[NARROW]]
    assert record["outcome"] == "success"
    assert record["tilt"] < np.deg2rad(1)


def test_f2_still_present_in_the_live_pick():
    """Keeps the regression honest: without the check, 10097@A still topples (if the live pick changes, revisit F2)."""
    run = E.run_condition(E.Condition("f2-live", "station", "STATION_A", "ground_truth"), 1, 10097)
    assert run["records"][0]["outcome"] == "toppled"
    assert run["recoveries"] == [[]]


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


@pytest.mark.parametrize("station", ["STATION_C", "STATION_D"])
def test_f4_regression_dropped_cube_is_picked_and_placed_again(station):
    """F4: gate seed 56169 lifts the cube in a wide, tilted hold (48.6 mm, 33.5 deg); lowered onto the goal, its
    corner meets the table and it slips out (dropped_in_transit). The release must pick it up and place it again."""
    run = E.run_condition(E.Condition("f4", "station", station, "ground_truth", loop="abcd"), 1, 56169)
    record = run["records"][0]
    assert run["recoveries"] == [["re-place dropped"]]
    assert record["outcome"] == "success"
    assert record["tilt"] < np.deg2rad(1)


def test_f5_regression_off_centre_hold_is_placed_again():
    """F5: gate seed 56044 (camera) holds the cube 27 mm off-centre; the live place lands it 33 mm off the goal. The
    camera check must see that and place it again."""
    run = E.run_condition(E.Condition("f5", "live", "FRONT", "perception", loop="abcd"), 1, 56044)
    record = run["records"][0]
    assert run["recoveries"] == [["re-place off goal"]]
    assert record["outcome"] == "success"
