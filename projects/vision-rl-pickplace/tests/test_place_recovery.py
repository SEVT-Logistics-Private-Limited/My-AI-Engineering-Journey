"""rl.place_recovery: the supervised learned place lets go only low, rises straight up, and places a missed cube again."""

from types import SimpleNamespace

import numpy as np
import pytest

from pickplace import pick_recovery as pr
from pickplace import place_recovery as pl
from pickplace.planning.executor import UNSTICK

SIZE, TOL = 0.04, 0.03
GOAL = np.array([0.5, 0.0])
OPEN, CLOSED = -1.0, 1.0


class FakeArm:
    """Scripted stand-in for ``PickPlaceEnv``: each step returns the next frame (hand z, width, cube xy, success)."""

    def __init__(self, frames, obs_source="ground_truth"):
        self.cfg = SimpleNamespace(object=SimpleNamespace(size=SIZE), place=SimpleNamespace(goal_tolerance=TOL),
                                   task=SimpleNamespace(success_lift=0.05))
        self.obs_source, self._object_z0 = obs_source, 0.02
        self.frames, self.actions = list(frames), []
        self.estimator = SimpleNamespace(frames_since_detection=0)
        self.last_detection = object()

    def step(self, action):
        self.actions.append(np.asarray(action).copy())
        z, width, cube, success = self.frames.pop(0) if self.frames else (0.1, 0.08, GOAL, False)
        obs = np.zeros(17, dtype=np.float32)
        obs[2], obs[3], obs[4:6], obs[10:12] = z, width, cube, GOAL
        return obs, 0.0, False, False, {"is_success": success, "grasped": False,
                                        "object_position": np.r_[cube, 0.02]}


def held(z=0.08):
    return (z, SIZE, GOAL + [0.1, 0.0], False)


def rise(cube=GOAL, n=pr.RISE_STEPS + 1):
    """Open and rise, then one look that sees the cube where it was: at rest."""
    return [(0.1, 0.08, np.asarray(cube), False)] * n


def _start(z=0.012):
    """The skill holds the cube with the hand at ``z`` (default: low over the goal, ready to let go)."""
    obs = np.zeros(17, dtype=np.float32)
    obs[2], obs[3] = z, SIZE
    return obs, {"is_success": False}


def _sup(env, place_actions, steps_per_try=50):
    actions = iter(place_actions)
    return pl.SupervisedPlace(env, lambda o: np.zeros(4), lambda o: next(actions), steps_per_try)


def _act(gripper, dz=0.0):
    return np.array([0.0, 0.0, dz, gripper], dtype=np.float32)


def test_a_place_that_succeeds_is_left_alone():
    env = FakeArm([held(), (0.012, SIZE, GOAL, True)])
    run = _sup(env, [_act(CLOSED, -1), _act(OPEN)]).run(*_start(z=0.08))
    assert run.info["is_success"] and run.recoveries == [] and not run.gave_up and run.steps == 2


def test_no_letting_go_in_the_air():
    env = FakeArm([held(0.012), (0.012, SIZE, GOAL, True)])
    sup = _sup(env, [_act(OPEN, -1), _act(OPEN)])
    sup.run(*_start(z=0.06))
    assert sup.kept_closed == 1                                              # reported, never silent
    assert env.actions[0][3] == CLOSED and env.actions[0][2] == -1           # the move is kept, the release is not
    assert env.actions[1][3] == OPEN                                         # low enough: allowed


def test_after_letting_go_low_it_rises_straight_up_instead_of_sweeping():
    # Seeds 30014, 30061, 30071: the skill opened on the goal and then swept the open hand sideways at the floor.
    env = FakeArm([(0.012, 0.07, GOAL, False)] + rise())
    sweep = np.array([0.3, 0.5, -0.9, OPEN], dtype=np.float32)
    run = _sup(env, [_act(OPEN)] + [sweep] * 50).run(*_start())
    assert run.recoveries == [] and not run.gave_up
    assert all(np.array_equal(a, UNSTICK) for a in env.actions[1:1 + pr.RISE_STEPS])
    assert np.array_equal(env.actions[-1], pl.HOLD_OPEN)                     # one look: the cube is at rest
    assert len(env.actions) == 1 + pr.RISE_STEPS + 1                         # the sweep never ran


def test_seen_off_the_goal_it_is_picked_and_placed_again():
    off = GOAL + [0.0, 0.04]
    env = FakeArm([(0.012, 0.07, off, False)] + rise(off) + [(0.012, SIZE, GOAL, True)])
    sup = _sup(env, [_act(OPEN), _act(OPEN)])
    picks = []
    sup.picker.run = lambda obs, info: picks.append(1) or pr.PickRun(obs, info, steps=7)
    run = sup.run(*_start())
    assert picks == [1] and run.recoveries == ["missed the goal by 4.0 cm"] and run.info["is_success"]
    assert run.steps == 1 + pr.RISE_STEPS + 1 + 7 + 1


def test_a_place_just_inside_the_tolerance_is_checked_against_the_margin():
    inside = GOAL + [TOL - pl.GOAL_MARGIN - 0.001, 0.0]
    env = FakeArm([(0.012, 0.07, inside, False)] + rise(inside))
    assert _sup(env, [_act(OPEN)]).run(*_start()).recoveries == []
    edge = GOAL + [TOL - 0.001, 0.0]                                         # inside, but within the camera's error
    env = FakeArm([(0.012, 0.07, edge, False)] + rise(edge))
    sup = _sup(env, [_act(OPEN)] * 10)
    sup.picker.run = lambda obs, info: pr.PickRun(obs, {**info, "is_success": True})
    assert sup.run(*_start()).recoveries[0].startswith("missed the goal")


def test_the_place_is_judged_only_once_the_cube_is_seen_at_rest():
    # Seed 30218: let go with the hand still moving, the cube slid from 1.6 cm to 3.1 cm off the goal.
    sliding = [GOAL + [0.0, d] for d in (0.016, 0.022, 0.027, 0.031, 0.031)]
    env = FakeArm([(0.012, 0.07, sliding[0], False)] + rise(sliding[0], pr.RISE_STEPS)
                  + [(0.1, 0.08, c, False) for c in sliding[1:]])
    sup = _sup(env, [_act(OPEN)] * 5)
    sup.picker.run = lambda obs, info: pr.PickRun(obs, {**info, "is_success": True})
    run = sup.run(*_start())
    assert run.recoveries == ["missed the goal by 3.1 cm"]


def test_a_cube_that_slips_out_is_picked_again():
    env = FakeArm([(0.08, 0.002, GOAL + 0.1, False)] + rise(GOAL + 0.1) + [(0.012, SIZE, GOAL, True)])
    sup = _sup(env, [_act(CLOSED), _act(OPEN)])
    sup.picker.run = lambda obs, info: pr.PickRun(obs, info)
    run = sup.run(*_start(z=0.08))
    assert run.recoveries == ["dropped"] and run.info["is_success"]


def test_holding_on_past_the_budget_sets_the_cube_down_and_lets_go():
    env = FakeArm([held(0.08)] * 5 + [(0.03, SIZE, GOAL, False)] + rise())
    sup = _sup(env, [_act(CLOSED)] * 5, steps_per_try=5)
    sup.picker.run = lambda obs, info: pr.PickRun(obs, {**info, "is_success": True})
    run = sup.run(*_start(z=0.08))
    assert np.array_equal(env.actions[5], pr.SET_DOWN) and np.array_equal(env.actions[6], UNSTICK)
    assert run.recoveries == ["timed out"] and run.info["is_success"]


def test_gives_up_after_the_last_re_place_and_says_why():
    off = GOAL + [0.0, 0.1]
    env = FakeArm(([(0.012, 0.07, off, False)] + rise(off)) * (pl.MAX_REPLACES + 1))
    sup = _sup(env, [_act(OPEN)] * 10)
    sup.picker.run = lambda obs, info: pr.PickRun(*_start())            # picked up again, back low over the goal
    run = sup.run(*_start())
    assert len(run.recoveries) == pl.MAX_REPLACES and run.gave_up.endswith(f"after {pl.MAX_REPLACES} re-places")


def test_a_failed_re_pick_stops_and_says_why():
    off = GOAL + [0.0, 0.1]
    env = FakeArm([(0.012, 0.07, off, False)] + rise(off))
    sup = _sup(env, [_act(OPEN)])
    sup.picker.run = lambda obs, info: pr.PickRun(obs, info, gave_up="lost sight of the cube")
    run = sup.run(*_start())
    assert run.gave_up == "re-pick: lost sight of the cube" and len(run.recoveries) == 1


# Held-out seeds whose traces root-caused the misses (module docstring): the skill alone fails each, in the way
# named; supervised, each is placed. Ground truth keeps them fast; the camera conditions are in verify_release.py.
# 30218 is the supervisor's own regression: it judged the cube while it still slid, before REST_MOVE.
@pytest.mark.parametrize("seed,alone", [(30014, "left_workspace"), (30061, "not_released"), (30072, "missed_goal"),
                                        (30218, None)])
def test_supervised_place_succeeds_where_the_skill_alone_fails(cfg, seed, alone):
    import dataclasses
    from pathlib import Path

    from pickplace.env_place import PickPlaceEnv

    sb3 = pytest.importorskip("stable_baselines3")
    # The SB3 policies evaluate.py runs: the numpy export differs in the last float bits, and a contact-rich place
    # amplifies that (with it, seed 30014 happens to succeed alone).
    models = Path(__file__).resolve().parents[1] / "models"
    pick_model = sb3.SAC.load(models / "sac_picklift.zip", device="cpu")
    place_model = sb3.SAC.load(models / "sac_place_skill.zip", device="cpu")
    pick = lambda o: pick_model.predict(o, deterministic=True)[0]
    place = lambda o: place_model.predict(o, deterministic=True)[0]
    cfg = cfg.replace(rl=dataclasses.replace(cfg.rl, align_wrist=True, pick_recovery=True))
    env = PickPlaceEnv(cfg, drop_height=cfg.place.rl.skill.drop_height)
    try:
        def lifted():
            obs, info = env.reset(seed=seed)
            run = pr.SupervisedPick(env, pick, pr.held_up(env), cfg.rl.max_episode_steps).run(obs, info)
            assert run.info["lifted"] and not run.gave_up
            return run.obs, run.info

        if alone is not None:
            obs, info = lifted()
            done = False
            while not done:
                obs, _, terminated, truncated, info = env.step(place(obs))
                done = terminated or truncated
            assert info["outcome"] == alone

        run = pl.SupervisedPlace(env, pick, place, cfg.place.rl.max_episode_steps).run(*lifted())
        for _ in range(10):                                 # as evaluate.py: let the released cube come to rest
            if run.info["is_success"]:
                break
            _, _, _, _, run.info = env.step(np.array([0, 0, 0, -1.0], dtype=np.float32))
        assert run.info["is_success"] and not run.gave_up, (run.recoveries, run.info["outcome"])
    finally:
        env.close()
