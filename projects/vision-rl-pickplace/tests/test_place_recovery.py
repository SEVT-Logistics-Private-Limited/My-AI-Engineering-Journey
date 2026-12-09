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


def _repick(sup, make):
    """Stand in for the supervised re-pick: ``make(obs, info)`` is the PickRun it ends with (no env steps)."""
    def repick(run):
        done = make(run.obs, run.info)
        run.obs, run.info, run.steps, run.gave_up = done.obs, done.info, done.steps, done.gave_up
        return run
        yield                                   # a generator, like the real one
    sup.repick = repick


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
    _repick(sup, lambda obs, info: picks.append(1) or pr.PickRun(obs, info, steps=7))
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
    _repick(sup, lambda obs, info: pr.PickRun(obs, {**info, "is_success": True}))
    assert sup.run(*_start()).recoveries[0].startswith("missed the goal")


def test_the_place_is_judged_only_once_the_cube_is_seen_at_rest():
    # Seed 30218: let go with the hand still moving, the cube slid from 1.6 cm to 3.1 cm off the goal.
    sliding = [GOAL + [0.0, d] for d in (0.016, 0.022, 0.027, 0.031, 0.031)]
    env = FakeArm([(0.012, 0.07, sliding[0], False)] + rise(sliding[0], pr.RISE_STEPS)
                  + [(0.1, 0.08, c, False) for c in sliding[1:]])
    sup = _sup(env, [_act(OPEN)] * 5)
    _repick(sup, lambda obs, info: pr.PickRun(obs, {**info, "is_success": True}))
    run = sup.run(*_start())
    assert run.recoveries == ["missed the goal by 3.1 cm"]


def test_a_cube_that_slips_out_is_picked_again():
    env = FakeArm([(0.08, 0.002, GOAL + 0.1, False)] + rise(GOAL + 0.1) + [(0.012, SIZE, GOAL, True)])
    sup = _sup(env, [_act(CLOSED), _act(OPEN)])
    _repick(sup, lambda obs, info: pr.PickRun(obs, info))
    run = sup.run(*_start(z=0.08))
    assert run.recoveries == ["dropped"] and run.info["is_success"]


def test_holding_on_past_the_budget_sets_the_cube_down_and_lets_go():
    env = FakeArm([held(0.08)] * 5 + [(0.03, SIZE, GOAL, False)] + rise())
    sup = _sup(env, [_act(CLOSED)] * 5, steps_per_try=5)
    _repick(sup, lambda obs, info: pr.PickRun(obs, {**info, "is_success": True}))
    run = sup.run(*_start(z=0.08))
    assert np.array_equal(env.actions[5], pr.SET_DOWN) and np.array_equal(env.actions[6], UNSTICK)
    assert run.recoveries == ["timed out"] and run.info["is_success"]


def test_gives_up_after_the_last_re_place_and_says_why():
    off = GOAL + [0.0, 0.1]
    env = FakeArm(([(0.012, 0.07, off, False)] + rise(off)) * (pl.MAX_REPLACES + 1))
    sup = _sup(env, [_act(OPEN)] * 10)
    _repick(sup, lambda obs, info: pr.PickRun(*_start()))            # picked up again, back low over the goal
    run = sup.run(*_start())
    assert len(run.recoveries) == pl.MAX_REPLACES and run.gave_up.endswith(f"after {pl.MAX_REPLACES} re-places")


def test_a_failed_re_pick_stops_and_says_why():
    off = GOAL + [0.0, 0.1]
    env = FakeArm([(0.012, 0.07, off, False)] + rise(off))
    sup = _sup(env, [_act(OPEN)])
    _repick(sup, lambda obs, info: pr.PickRun(obs, info, gave_up="lost sight of the cube"))
    run = sup.run(*_start())
    assert run.gave_up == "re-pick: lost sight of the cube" and len(run.recoveries) == 1


# Held-out seeds whose traces root-caused the misses (module docstring), replayed with the real policies: supervised,
# each must be placed. 30218 is the supervisor's own regression (it judged the cube while it still slid).
# What the skill does alone is not asserted: without the guard these contact-rich episodes are chaotic, and a
# last-bit difference in the numeric stack changes them (on CI's Python 3.10, seed 30072 placed fine alone; with the
# numpy actor, 30014 did). Each failure mode is pinned by the scripted-arm tests above, which do not depend on it.
@pytest.mark.parametrize("seed", [30014, 30061, 30072, 30218])
def test_supervised_place_succeeds_on_the_root_caused_seeds(cfg, seed):
    import dataclasses
    from pathlib import Path

    from pickplace.env_place import PickPlaceEnv

    sb3 = pytest.importorskip("stable_baselines3")
    # The SB3 policies evaluate.py runs, as in verify_release.py.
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

        run = pl.SupervisedPlace(env, pick, place, cfg.place.rl.max_episode_steps).run(*lifted())
        for _ in range(10):                                 # as evaluate.py: let the released cube come to rest
            if run.info["is_success"]:
                break
            _, _, _, _, run.info = env.step(np.array([0, 0, 0, -1.0], dtype=np.float32))
        assert run.info["is_success"] and not run.gave_up, (run.recoveries, run.info["outcome"])
    finally:
        env.close()


def _release_cfg(cfg):
    import dataclasses

    return cfg.replace(rl=dataclasses.replace(cfg.rl, align_wrist=True, pick_recovery=True, place_recovery=True),
                       perception=dataclasses.replace(cfg.perception, occlusion_check="expected_blob"))


def test_the_live_pilot_takes_exactly_the_evaluations_actions(cfg):
    """SupervisedPilot (one action per control step, the live AI) and drive() (evaluate.py) run one generator:
    same actions, same outcome, on a seed where the supervisors step in (30014: a diagonal hold re-picked)."""
    from pathlib import Path

    from pickplace.agent import MlpActor
    from pickplace.env_place import PickPlaceEnv

    cfg = _release_cfg(cfg)
    models = Path(__file__).resolve().parents[1] / "models"
    pick, place = MlpActor.load(models / "sac_picklift.npz"), MlpActor.load(models / "sac_place_skill.npz")
    limits = (cfg.rl.max_episode_steps, cfg.place.rl.max_episode_steps)

    def episode(run):
        env = PickPlaceEnv(cfg, drop_height=cfg.place.rl.skill.drop_height)
        actions = []
        orig = env.step
        env.step = lambda a: actions.append(np.asarray(a).copy()) or orig(a)
        try:
            obs, info = env.reset(seed=30014)
            return run(env, obs, info), actions
        finally:
            env.close()

    def evaluation(env, obs, info):
        ep = pl.SupervisedEpisode(env, pick, place, *limits)
        return pr.drive(env, ep.steps(obs, info)), ep.notes()

    def live(env, obs, info):
        pilot = pl.SupervisedPilot(env, pick, place, *limits)
        while True:
            obs, _, terminated, truncated, info = env.step(pilot.act(obs, info))
            pilot.observe(obs, info)
            if pilot.ends_episode(terminated, truncated, info):
                break
        for _ in range(pl.SETTLE_STEPS + 1):        # the session stops on success; the generator may still be
            if pilot.finished:                       # settling when is_success arrives: finish it for the outcome
                break
            obs, _, _, _, info = env.step(pilot.act(obs, info))
            pilot.observe(obs, info)
        return (pilot.outcome or info["outcome"]), pilot.episode.notes()

    (out_eval, notes_eval), acts_eval = episode(evaluation)
    (out_live, notes_live), acts_live = episode(live)
    assert out_eval == out_live == "success" and notes_eval == notes_live and notes_eval
    n = min(len(acts_eval), len(acts_live))
    assert n > 30 and all(np.array_equal(a, b) for a, b in zip(acts_eval[:n], acts_live[:n]))


def test_the_live_pilot_ends_on_success_or_when_its_supervisors_are_done_not_on_the_time_limit(cfg):
    pilot = pl.SupervisedPilot(SimpleNamespace(cfg=cfg), SimpleNamespace(obs_dim=10), SimpleNamespace(obs_dim=17), 10, 10)
    assert not pilot.ends_episode(False, True, {"is_success": False})       # env time limit: keep going
    assert not pilot.ends_episode(True, False, {"is_success": False})       # a failure it can still undo
    assert pilot.ends_episode(True, False, {"is_success": True})
    pilot.finished, pilot.outcome = True, "pick_failed"
    assert pilot.ends_episode(False, False, {}) and pilot.gave_up({})


def test_watch_the_ai_drives_the_supervised_pilot_from_the_camera(cfg):
    from pickplace.teleop import Command, PickPlaceSim, ScriptedInput, TeleopSession

    cfg = _release_cfg(cfg)
    sim = PickPlaceSim(cfg)
    try:
        s = TeleopSession(sim, ScriptedInput(lambda: Command()), cfg.teleop, period_s=1 / 24, seed=1,
                          autopilot=cfg.autopilot)
        assert isinstance(s.pilot, pl.SupervisedPilot) and sim.env.obs_source == "perception"
        ticks, end = 0, None
        while end is None and ticks < 1500:
            end = s.tick().episode_end
            ticks += 1
        assert end is not None and end["outcome"] == "SUCCESS" and end["driver"] == "ai", end
    finally:
        sim.close()
