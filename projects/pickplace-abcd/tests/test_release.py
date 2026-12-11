"""Regression tests for failures F2, F4, F5 and F8 (docs/failures.md): the ABCD release recovers from each.

The gate seeds that first showed these failures do not replay the same way on every machine: PyBullet's contact
physics is chaotic, and builds that differ only in compiler or numpy patch level round differently (CI did not
reproduce 10097@A toppling, F6). So each failure is **injected** here, the same way on every machine, and the
recovery is checked step by step. The gate seeds are kept as an end-to-end check of the zero-failure property:
each must end in success, whatever recoveries this machine's physics needs.
"""

import math

import numpy as np
import pybullet as p
import pytest
from pickplace.config import load_config, project_path
from pickplace.pick_recovery import SET_DOWN, PickRun, drive
from pickplace.pipeline import Outcome, PickPlaceResult, PickResult
from pickplace.planning.executor import UNSTICK

from pickplace_abcd import equivalence as E
from pickplace_abcd.env import StationPickPlaceEnv
from pickplace_abcd.frames import quat_to_world, to_world
from pickplace_abcd.pick import DIAGONAL, NARROW, TIP_HAND_Z, ABCDPick
from pickplace_abcd.release import FLAT_Z_MARGIN, NOT_FLAT, ABCDRelease, check_place

SEED = 10001          # tuning seed with a clean first pick and place


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def model(cfg):
    ev = E.live_evaluate()
    return ev._load_policy(cfg, str(project_path(ev.DEFAULT_MODELS["lift"])))


@pytest.fixture
def release(cfg, model):
    env = StationPickPlaceEnv(cfg, station="STATION_B", obs_source="ground_truth")
    yield ABCDRelease(env, model)
    env.close()


def _inject_first_place(release, before=None, after=None):
    """Wrap the place so the first attempt is spoiled: ``before`` runs ahead of it, ``after`` once it is done."""
    orig, calls = release.placer.place, []

    def place(goal, result, yaw=0.0):
        calls.append(goal)
        if len(calls) == 1 and before:
            before()
        result = orig(goal, result, yaw)
        if len(calls) == 1 and after:
            after(result)
        return result

    release.placer.place = place
    return calls


def test_baseline_seed_succeeds(release):
    obs, info = release.env.reset(seed=SEED)
    ep = release.run(obs, info)
    assert ep.outcome == "success", ep


def test_f4_cube_lost_in_transit_is_picked_and_placed_again(release):
    """F4: the grasp is lost on the way to the goal (here: the gripper opens as the carry starts)."""
    env = release.env
    calls = _inject_first_place(release, before=lambda: env.controller.set_gripper(False))
    obs, info = env.reset(seed=SEED)
    ep = release.run(obs, info)
    assert ep.replaces[:1] == ["dropped"]           # later re-places, if any, depend on this machine's physics
    assert len(calls) == 1 + len(ep.replaces)
    assert ep.outcome == "success", ep


def test_f5_cube_seen_off_the_goal_is_placed_again(release, cfg):
    """F5: the place ends with the cube off the goal (here: moved 45 mm away once it is down); the camera sees it."""
    env = release.env

    def shove(result):
        pos = env.scene.object_state().position
        env.scene.place_object(pos[:2] + np.array([0.0, 0.045]), 0.0)
        env.scene.step(20)
        release.placer._camera_check(result)          # the live place's own look, after the shove

    calls = _inject_first_place(release, after=shove)
    obs, info = env.reset(seed=SEED)
    ep = release.run(obs, info)
    assert ep.replaces[:1] == ["off goal"]
    assert len(calls) == 1 + len(ep.replaces)
    assert ep.outcome == "success", ep


@pytest.mark.parametrize("tip_deg", [30.0, 45.0])
def test_f2_cube_resting_on_an_edge_is_seen_not_flat(release, cfg, tip_deg):
    """F2's end state: a cube tipped onto an edge (as it rested at 50146@B). The camera, arm home, must read its top
    high enough for the place check to refuse it. Rendering only: no physics step, so no machine dependence."""
    env = release.env
    env.reset(seed=SEED)
    s, tip = cfg.object.size, math.radians(tip_deg)
    centre_z = s / 2 * (math.cos(tip) + math.sin(tip))                  # lowest edge on the floor
    xy = to_world(np.array([0.5, 0.0]), env.theta)
    q = quat_to_world(p.getQuaternionFromEuler([tip, 0.0, 0.0]), env.theta)
    p.resetBasePositionAndOrientation(env.scene.object_id, [float(xy[0]), float(xy[1]), centre_z], q,
                                      physicsClientId=env.scene.client)
    det = release.placer.perceive()
    assert det is not None
    seen_centre_z = det.position[2] - s / 2
    assert seen_centre_z > s / 2 + FLAT_Z_MARGIN, seen_centre_z

    result = PickPlaceResult(Outcome.SUCCESS, PickResult(Outcome.SUCCESS), np.array([0.5, 0.0]), np.array([0.4, 0.0]))
    result.final_position = np.r_[0.5, 0.0, centre_z]       # the live check compares against it
    release.placer._camera_check(result)
    assert check_place(result, cfg) == NOT_FLAT


def test_f2_narrow_hold_is_set_down_then_backed_off_and_picked_again():
    """F2's cause: an edge-to-edge hold once lifted. The supervisor must lower it, let go and rise, then pick
    again. Driven step by step with scripted observations, so it is the same on every machine."""
    from types import SimpleNamespace

    env = SimpleNamespace(cfg=SimpleNamespace(object=SimpleNamespace(size=0.04)), obs_source="ground_truth",
                          object_estimate=np.array([0.5, 0.0, 0.02]))                     # set down flat
    picker = ABCDPick(env, policy=lambda o: np.zeros(4), done=lambda info: info["held"], steps_per_try=5)
    picker.tips = []

    def obs(hand_z, width):
        o = np.zeros(10)
        o[2], o[3] = hand_z, width
        return o

    run = PickRun(obs(0.10, 0.030), {"held": True})                    # lifted, fingers 30 mm on a 40 mm cube
    steps = picker.steps(run)
    actions = [next(steps)]
    replies = [(obs(0.06, 0.030), {"held": True}), (obs(0.03, 0.030), {"held": True})]    # lowering
    replies += [(obs(0.05 + 0.02 * k, 0.08), {"held": False}) for k in range(4)]          # rising, open
    replies += [(obs(0.10, 0.040), {"held": True})]                     # picked again, face to face
    try:
        for reply in replies:
            actions.append(steps.send(reply))
    except StopIteration:
        pass
    assert run.recoveries == [NARROW] and not run.gave_up
    np.testing.assert_array_equal(actions[0], SET_DOWN)
    np.testing.assert_array_equal(actions[1], SET_DOWN)
    for a in actions[2:6]:
        np.testing.assert_array_equal(a, UNSTICK)


def test_f8_cube_left_standing_after_a_diagonal_hold_is_pushed_over_then_picked():
    """F8's cause: a diagonal hold set down comes to rest on an edge. Once the camera sees it standing, the
    supervisor must sweep the closed fingers into it (low, sideways), back off, look, and only then pick again.
    Scripted observations: the same on every machine."""
    from types import SimpleNamespace

    env = SimpleNamespace(cfg=SimpleNamespace(object=SimpleNamespace(size=0.04), rl=SimpleNamespace(action_scale=0.03)),
                          obs_source="ground_truth", object_estimate=np.array([0.55, 0.0, 0.031]), wrist_yaw=0.0)
    picker = ABCDPick(env, policy=lambda o: np.zeros(4), done=lambda info: info["held"], steps_per_try=5)
    picker.tips = []
    hand = np.array([0.55, 0.0, 0.10])

    def obs(width=0.08):
        o = np.zeros(10)
        o[:3], o[3] = hand, width
        return o

    run = PickRun(obs(0.056), {"held": True})                          # lifted across the diagonal (56 mm)
    steps, actions, flat_at = picker.steps(run), [], None
    action = next(steps)
    try:
        for k in range(400):
            actions.append(action)
            hand = hand + np.asarray(action[:3]) * 0.03                     # the env: the hand follows the action
            if flat_at is None and action[3] > 0 and action[1] > 0.1 and hand[2] < 0.06 and hand[1] >= -0.021:
                env.object_estimate, flat_at = np.array([0.55, 0.02, 0.02]), k      # the sweep knocked it flat
            held = flat_at is not None and k > flat_at + 4                  # backed off, then picked face to face
            action = steps.send((obs(0.040 if held else 0.08), {"held": held}))
    except StopIteration:
        pass
    assert run.recoveries == [DIAGONAL] and not run.gave_up, (run.recoveries, run.gave_up)
    assert picker.tips == ["tip after diagonal"]
    sweep = [a for a in actions if a[3] > 0 and a[1] > 0.1 and abs(a[2]) < 0.1]   # closed fingers moving +y, level
    assert sweep, "no sideways sweep"
    k = next(i for i, a in enumerate(actions) if a[3] > 0 and a[1] > 0.1)
    for a in actions[k + 1:k + 5]:
        if a[3] < 0:                                                       # then back off before picking again
            np.testing.assert_array_equal(a, UNSTICK)


def test_f8_sweep_pushes_a_cube_balanced_on_an_edge_flat(cfg):
    """The push itself, on the real arm: a cube balanced on an edge (tipped 45 degrees, as it rested after the
    set-down at 15981@B) is seen standing, the sweep knocks it flat, and the camera then sees it flat. No policy
    runs, so this is the same on every machine."""
    env = StationPickPlaceEnv(cfg, station="STATION_B", obs_source="perception")
    try:
        env.reset(seed=SEED)
        s = cfg.object.size
        xy = to_world(np.array([0.58, -0.15]), env.theta)
        q = quat_to_world(p.getQuaternionFromEuler([math.pi / 4, 0.0, 0.0]), env.theta)
        p.resetBasePositionAndOrientation(env.scene.object_id, [float(xy[0]), float(xy[1]), s / math.sqrt(2)], q,
                                          physicsClientId=env.scene.client)
        picker = ABCDPick(env, policy=lambda o: np.zeros(4), done=lambda info: False, steps_per_try=1)
        picker.tips = []
        run = PickRun(np.asarray(env.step(np.zeros(4, dtype=np.float32))[0]), {})
        drive(env, picker.back_off_and_look(PickRun(run.obs, {})))          # look: arm out of view
        assert env.scene.object_tilt() > math.radians(40), "the cube did not stay balanced on its edge"
        assert picker.standing(), env.object_estimate
        run = PickRun(np.asarray(env.step(np.zeros(4, dtype=np.float32))[0]), {})
        drive(env, picker._tip(run, np.array([0.0, 1.0])))
        assert abs(float(run.obs[2]) - TIP_HAND_Z) < 0.01
        for _ in range(5):
            run.obs = np.asarray(env.step(np.array([0, 0, 1, -1], dtype=np.float32))[0])
        assert drive(env, picker.back_off_and_look(run))
        assert env.scene.object_tilt() < math.radians(5), math.degrees(env.scene.object_tilt())
        assert not picker.standing(), env.object_estimate
    finally:
        env.close()


@pytest.mark.parametrize("env_kind, station, obs_source, seed", [
    ("station", "STATION_B", "ground_truth", 50146),     # F2
    ("station", "STATION_A", "ground_truth", 10097),     # F2 (tuning seed)
    ("station", "STATION_C", "ground_truth", 56169),     # F4
    ("station", "STATION_D", "ground_truth", 56169),     # F4
    ("live", "FRONT", "perception", 56044),              # F5
])
def test_failure_seeds_end_in_success(env_kind, station, obs_source, seed):
    run = E.run_condition(E.Condition("seed", env_kind, station, obs_source, loop="abcd"), 1, seed)
    record = run["records"][0]
    assert record["outcome"] == "success", (record, run["recoveries"])
