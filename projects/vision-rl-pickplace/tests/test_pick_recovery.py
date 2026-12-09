"""rl.pick_recovery: the supervised learned pick catches a missed grasp and a stall, recovers, and never hides it."""

from types import SimpleNamespace

import numpy as np
import pytest

from pickplace import pick_recovery as pr
from pickplace.planning.executor import CLEAR_VIEW, UNSTICK

SIZE = 0.04
CLOSE = np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float32)


class FakeArm:
    """Scripted stand-in for the env: ``frames`` is what each step returns, (hand z, width, picked)."""

    def __init__(self, frames, obs_source="ground_truth", visible_after=0):
        self.cfg = SimpleNamespace(object=SimpleNamespace(size=SIZE))
        self.obs_source = obs_source
        self.frames, self.actions = list(frames), []
        self.estimator = SimpleNamespace(frames_since_detection=1)
        self.last_detection = None
        self.visible_after = visible_after

    def step(self, action):
        self.actions.append(np.asarray(action))
        z, width, picked = self.frames.pop(0) if self.frames else (0.03, 0.04, False)
        if len(self.actions) > self.visible_after:
            self.last_detection, self.estimator.frames_since_detection = object(), 0
        obs = np.zeros(10, dtype=np.float32)
        obs[2], obs[3] = z, width
        return obs, 0.0, False, False, {"lifted": picked}


def _sup(env, steps_per_try=100):
    return pr.SupervisedPick(env, lambda obs: CLOSE, lambda info: bool(info.get("lifted")), steps_per_try)


def _start():
    return np.zeros(10, dtype=np.float32), {"lifted": False}


def test_a_clean_pick_is_left_alone():
    env = FakeArm([(0.03, 0.04, False), (0.05, 0.04, False), (0.08, 0.04, True)])
    run = _sup(env).run(*_start())
    assert run.info["lifted"] and run.recoveries == [] and run.steps == 3 and not run.gave_up


def test_fingers_closed_on_nothing_is_a_missed_grasp_then_back_off_and_pick_again():
    env = FakeArm([(0.03, 0.002, False)] + [(0.1, 0.08, False)] * pr.RISE_STEPS + [(0.08, 0.04, True)])
    run = _sup(env).run(*_start())
    assert run.recoveries == ["missed"] and run.info["lifted"]
    backoff = env.actions[1:1 + pr.RISE_STEPS]
    assert all(np.array_equal(a, UNSTICK) for a in backoff)                # open and rise


def test_closed_without_rising_is_a_stall():
    stall = [(0.033, 0.021, False)] * pr.STALL_STEPS
    env = FakeArm(stall + [(0.1, 0.08, False)] * pr.RISE_STEPS + [(0.08, 0.04, True)])
    run = _sup(env).run(*_start())
    assert run.recoveries == ["stalled"] and run.info["lifted"]
    assert len(env.actions) == pr.STALL_STEPS + pr.RISE_STEPS + 1


def test_a_brief_open_does_not_reset_the_stall_count():
    actions = iter([CLOSE] * 5 + [np.array([0, 0, 0, -1.0])] + [CLOSE] * 100)
    env = FakeArm([(0.033, 0.03, False)] * 200)
    sup = pr.SupervisedPick(env, lambda obs: next(actions), lambda info: bool(info.get("lifted")), 100)
    run = sup.run(*_start())
    assert run.recoveries[0] == "stalled" and len(env.actions) >= pr.STALL_STEPS


def test_gives_up_after_the_last_recovery_and_says_why():
    env = FakeArm([(0.03, 0.002, False)] * 100)
    run = _sup(env).run(*_start())
    assert run.recoveries == ["missed"] * pr.MAX_RECOVERIES
    assert run.gave_up == f"missed after {pr.MAX_RECOVERIES} recoveries" and not run.info["lifted"]


def test_from_the_camera_it_looks_again_with_the_hand_out_of_view_before_picking():
    env = FakeArm([(0.03, 0.002, False)] + [(0.1, 0.08, False)] * 10 + [(0.08, 0.04, True)],
                  obs_source="perception", visible_after=1 + pr.RISE_STEPS + 2)
    run = _sup(env).run(*_start())
    looks = env.actions[1 + pr.RISE_STEPS:]
    assert np.array_equal(looks[0], CLEAR_VIEW) and run.info["lifted"]


def test_from_the_camera_it_stops_if_the_cube_stays_out_of_sight():
    env = FakeArm([(0.03, 0.002, False)] * 100, obs_source="perception", visible_after=10_000)
    run = _sup(env).run(*_start())
    assert run.gave_up == "lost sight of the cube" and run.recoveries == ["missed"]


def test_a_cube_lifted_across_its_diagonal_is_set_down_and_picked_again():
    diagonal = (0.08, 1.4 * SIZE, True)                      # lifted, fingers sqrt(2) cubes apart
    env = FakeArm([diagonal] + [(0.05, 1.4 * SIZE, False), (0.03, 1.4 * SIZE, False)]
                  + [(0.1, 0.08, False)] * pr.RISE_STEPS + [(0.08, SIZE, True)])
    env.released = 0
    env.release_wrist_alignment = lambda: setattr(env, "released", env.released + 1)
    run = _sup(env).run(*_start())
    assert run.recoveries == ["diagonal"] and run.info["lifted"] and env.released == 1
    assert np.array_equal(env.actions[1], pr.SET_DOWN) and np.array_equal(env.actions[2], pr.SET_DOWN)
    assert np.array_equal(env.actions[3], UNSTICK)            # down to the table first, then let go


def test_a_face_to_face_hold_is_accepted():
    env = FakeArm([(0.08, 1.26 * SIZE, True)])                 # the widest upright hold measured
    assert _sup(env).run(*_start()).recoveries == []


def test_held_up_needs_the_cube_held_now_not_ever_lifted():
    env = SimpleNamespace(_object_z0=0.02, cfg=SimpleNamespace(task=SimpleNamespace(success_lift=0.05)))
    done = pr.held_up(env)
    assert done({"grasped": True, "object_position": np.array([0, 0, 0.08]), "lifted": True})
    assert not done({"grasped": False, "object_position": np.array([0, 0, 0.02]), "lifted": True})  # set down
    assert not done({"grasped": True, "object_position": np.array([0, 0, 0.04]), "lifted": True})   # not up yet


# Development seeds where the learned pick lifted the cube across its diagonal and the scripted place then
# toppled it or missed the goal (all four fail without the supervisor, with or without wrist alignment).
@pytest.mark.parametrize("seed,source", [(20097, "perception"), (20127, "perception"), (20235, "perception"),
                                         (20038, "ground_truth")])
def test_supervised_pick_then_scripted_place_succeeds_where_the_policy_alone_fails(cfg, seed, source):
    import dataclasses
    from pathlib import Path

    from pickplace.agent import MlpActor
    from pickplace.env_place import PickPlaceEnv
    from pickplace.pipeline import Outcome, PickPlacePipeline, PickPlaceResult, PickResult

    cfg = cfg.replace(rl=dataclasses.replace(cfg.rl, align_wrist=True, pick_recovery=True))
    policy = MlpActor.load(Path(__file__).resolve().parents[1] / "models" / "sac_picklift.npz")
    env = PickPlaceEnv(cfg, obs_source=source)
    try:
        obs, info = env.reset(seed=seed)
        run = pr.SupervisedPick(env, policy, pr.held_up(env), cfg.rl.max_episode_steps).run(obs, info)
        assert run.recoveries and "diagonal" in run.recoveries and not run.gave_up, (run.recoveries, run.gave_up)
        placer = PickPlacePipeline(env.scene, env.camera, controller=env.controller)
        held = PickPlaceResult(Outcome.SUCCESS, PickResult(Outcome.SUCCESS), run.info["goal"][:2], run.info["pick_xy"])
        assert placer.place(run.info["goal"][:2], held, yaw=env.wrist_yaw).outcome is Outcome.SUCCESS
    finally:
        env.close()
