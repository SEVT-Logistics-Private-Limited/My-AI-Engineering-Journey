"""The ABCD pick: the narrow-hold check (failure F2, docs/failures.md) and its regression seeds."""

from types import SimpleNamespace

import numpy as np
import pytest

from pickplace.pick_recovery import DIAGONAL_HOLD_FRACTION, PickRun
from pickplace_abcd import equivalence as E
from pickplace_abcd.pick import NARROW, NARROW_HOLD_FRACTION, ABCDPick, abcd_learned_pick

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
        abcd_learned_pick(env, None, None, None, lambda: None, 10)


def test_unknown_pick_is_refused():
    with pytest.raises(ValueError, match="unknown pick"):
        E.run_condition(E.Condition("x", "live", "FRONT", "ground_truth", pick="other"), 1, 10000)


@pytest.mark.parametrize("station, seed", [("STATION_B", 50146), ("STATION_A", 10097)])
def test_f2_regression_edge_hold_is_put_down_and_repicked(station, seed):
    """F2: the live pick lifts the cube by two edges here and it topples on release; the ABCD pick must catch the
    narrow hold, put the cube down, pick it again and place it upright."""
    run = E.run_condition(E.Condition("f2", "station", station, "ground_truth", pick="abcd"), 1, seed)
    record = run["records"][0]
    assert run["recoveries"] == [[NARROW]]
    assert record["outcome"] == "success"
    assert record["tilt"] < np.deg2rad(1)


def test_f2_still_present_in_the_live_pick():
    """Keeps the regression honest: without the check, 10097@A still topples (if the live pick changes, revisit F2)."""
    run = E.run_condition(E.Condition("f2-live", "station", "STATION_A", "ground_truth"), 1, 10097)
    assert run["records"][0]["outcome"] == "toppled"
    assert run["recoveries"] == [[]]
