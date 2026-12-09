import gymnasium as gym
import numpy as np
import pytest
from gymnasium.utils.env_checker import check_env

from pickplace.env import OBS_DIM, PickLiftEnv, register


def scripted_expert(obs):
    """Hand-written policy used to prove the task is solvable through the action API."""
    ee, width, obj = obs[:3], obs[3], obs[4:7]
    rel = obj - ee
    if np.linalg.norm(rel[:2]) > 0.01 and width > 0.06:
        return np.r_[np.clip(rel[:2] / 0.03, -1, 1), np.clip((obj[2] + 0.06 - ee[2]) / 0.03, -1, 1), -1]
    if abs(rel[2]) > 0.008 and width > 0.06:
        return np.r_[np.clip(rel / 0.03, -1, 1), -1]
    return np.r_[0, 0, 1 if width < 0.045 else 0, 1]


@pytest.fixture
def env(cfg):
    e = PickLiftEnv(cfg)
    yield e
    e.close()


def test_passes_gymnasium_checker(env):
    check_env(env, skip_render_check=True)


def test_reset_is_deterministic_under_seed(env):
    a, _ = env.reset(seed=3)
    b, _ = env.reset(seed=3)
    np.testing.assert_allclose(a, b, atol=1e-5)
    assert a.shape == (OBS_DIM,)


def test_rejects_bad_action_shape(env):
    env.reset(seed=0)
    with pytest.raises(ValueError):
        env.step(np.zeros(3))


def test_end_effector_stays_in_workspace(env, cfg):
    env.reset(seed=0)
    for _ in range(40):
        obs, *_ = env.step(np.array([1.0, 1.0, -1.0, -1.0]))
    assert np.all(obs[:3] >= np.array(cfg.workspace.ee_low) - 0.02)
    assert np.all(obs[:3] <= np.array(cfg.workspace.ee_high) + 0.02)


@pytest.mark.parametrize("obs_source,episodes", [("ground_truth", 5), ("perception", 2)])
def test_task_is_solvable(cfg, obs_source, episodes):
    env = PickLiftEnv(cfg, obs_source=obs_source)
    try:
        for ep in range(episodes):
            obs, _ = env.reset(seed=ep)
            done, info, total = False, {}, 0.0
            while not done:
                obs, r, terminated, truncated, info = env.step(scripted_expert(obs))
                total += r
                done = terminated or truncated
            assert info["is_success"], f"{obs_source} episode {ep} failed"
            assert terminated
    finally:
        env.close()


def test_registered_with_gymnasium():
    register()
    e = gym.make("PickLift-v0")
    obs, _ = e.reset(seed=0)
    assert obs.shape == (OBS_DIM,)
    e.close()


def _rollout(env, seed):
    obs, _ = env.reset(seed=seed)
    traj = [obs]
    for _ in range(30):
        obs, *_ = env.step(scripted_expert(obs))
        traj.append(obs)
    return np.array(traj)


def test_episode_depends_only_on_its_seed(cfg):
    """Same seed -> same trajectory, whatever ran before (PyBullet caches contacts across resets)."""
    fresh = PickLiftEnv(cfg)
    used = PickLiftEnv(cfg)
    try:
        expected = _rollout(fresh, seed=5)
        for s in range(1, 5):
            _rollout(used, seed=s)
        np.testing.assert_allclose(_rollout(used, seed=5), expected, atol=1e-6)
    finally:
        fresh.close()
        used.close()


# ------------------------------------------------------------------ wrist alignment (rl.align_wrist)
def _aligned_env(cfg, align, obs_source="ground_truth"):
    import dataclasses

    cfg = cfg.replace(rl=dataclasses.replace(cfg.rl, align_wrist=align, object_yaw_range=[0.5, 0.5]))
    return PickLiftEnv(cfg, obs_source=obs_source)


def test_without_alignment_the_hand_stays_at_yaw_zero_for_a_turned_cube(cfg):
    env = _aligned_env(cfg, align=False)
    env.reset(seed=0)
    env.step(np.zeros(4))
    assert env.wrist_yaw == 0.0                      # the published behaviour, and the live demo's default
    env.close()


@pytest.mark.parametrize("obs_source", ["ground_truth", "perception"])
def test_alignment_turns_the_hand_to_the_cube_before_the_pick(cfg, obs_source):
    env = _aligned_env(cfg, align=True, obs_source=obs_source)
    env.reset(seed=0)
    assert abs(env.wrist_yaw - 0.5) < np.deg2rad(2)  # from the simulator, or the camera's estimate of the yaw
    env.close()


def test_alignment_turns_the_hand_back_to_zero_slowly_once_the_held_cube_is_lifted(cfg):
    env = _aligned_env(cfg, align=True)
    env.reset(seed=0)
    env.step(np.zeros(4))
    env.scene.is_grasped = lambda: True              # held and lifted (the pick is tested end to end elsewhere)
    env._held_cube_lifted = lambda: True
    env._steps = 1
    start, yaws = env.wrist_yaw, []
    for _ in range(5):
        env._align_wrist()
        yaws.append(env.wrist_yaw)
    steps = -np.diff([start] + yaws)
    assert yaws[-1] == 0.0 and np.all(steps <= PickLiftEnv.WRIST_TURN_RATE + 1e-9)
    env.close()


def test_alignment_does_not_reread_the_yaw_after_the_first_grasp(cfg):
    env = _aligned_env(cfg, align=True)
    env.reset(seed=0)
    env.step(np.zeros(4))
    env.scene.is_grasped = lambda: True
    env._held_cube_lifted = lambda: False
    env._align_wrist()                               # held, not lifted: the yaw holds
    env.scene.is_grasped = lambda: False             # let go (e.g. a missed grasp later in the episode)
    before = env.wrist_yaw
    env._align_wrist()
    assert env.wrist_yaw == before
    env.close()


def _guard_env(cfg, align=True):
    env = _aligned_env(cfg, align=align)
    env.reset(seed=0)
    return env, env.scene.object_state().position


def test_approach_guard_keeps_a_turned_hand_from_coming_down_beside_the_cube(cfg):
    env, cube = _guard_env(cfg)
    env._target = np.array([cube[0] - 0.06, cube[1], 0.05])              # low, 6 cm to the side
    out = env._guarded(np.array([cube[0] - 0.04, cube[1], 0.02]))         # policy: sweep in and come down
    step = cfg.rl.action_scale
    assert out[2] == 0.05                                                # no lower than it is
    assert np.allclose(out[:2], [cube[0] - 0.06 + step, cube[1]])         # steered towards the cube
    env.close()


def test_approach_guard_lets_the_hand_come_down_once_over_the_cube_but_not_leave_the_tube(cfg):
    env, cube = _guard_env(cfg)
    env._target = np.array([cube[0] - 0.01, cube[1], 0.05])              # inside the tube
    out = env._guarded(np.array([cube[0] - 0.035, cube[1], 0.02]))
    assert out[2] == 0.02                                                # comes down
    assert np.isclose(np.linalg.norm(out[:2] - cube[:2]), PickLiftEnv.GUARD_RADIUS)   # clamped to the tube
    env.close()


def test_approach_guard_leaves_high_moves_unturned_hands_and_the_default_alone(cfg):
    env, cube = _guard_env(cfg)
    env._target = np.array([cube[0] - 0.1, cube[1], 0.15])
    high = np.array([cube[0] - 0.08, cube[1], 0.1])
    assert np.array_equal(env._guarded(high), high)                       # above the guard line
    low = np.array([cube[0] - 0.08, cube[1], 0.02])
    env._wrist_yaw = 0.0
    assert np.array_equal(env._guarded(low), low)                         # hand not turned
    env.close()
    env, cube = _guard_env(cfg, align=False)
    env._target = np.array([cube[0] - 0.1, cube[1], 0.05])
    assert np.array_equal(env._guarded(low), low)                         # rl.align_wrist off: published behaviour
    env.close()


def test_approach_guard_cannot_stall_a_policy_that_keeps_aiming_beside_the_cube(cfg):
    env, cube = _guard_env(cfg)
    env._target = np.array([cube[0] - 0.08, cube[1] + 0.05, 0.08])
    for _ in range(10):                                                  # aims 2.2 cm off-centre and down, every step
        env._target = env._guarded(np.clip(env._target + np.array([0.018, -0.014, -0.03]), env._ee_low, env._ee_high))
    assert env._target[2] <= 0.02 and np.linalg.norm(env._target[:2] - cube[:2]) <= PickLiftEnv.GUARD_RADIUS + 1e-9
    env.close()


# Development seeds (the test set stays untouched) where, with rl.align_wrist on, the turned hand came down
# beside the cube without the approach guard: 20003/20011 pushed the cube away (pick failed), 20128/20141
# tipped it into a tilted hold (missed goal, toppled). 20006/20050 stalled under earlier guard designs.
@pytest.mark.parametrize("seed", [20003, 20006, 20011, 20050, 20128, 20141])
def test_aligned_learned_pick_and_scripted_place_succeed_on_turned_cubes(cfg, seed):
    import dataclasses
    from pathlib import Path

    from pickplace.agent import MlpActor
    from pickplace.env_place import PickPlaceEnv
    from pickplace.pipeline import Outcome, PickPlacePipeline, PickPlaceResult, PickResult

    cfg = cfg.replace(rl=dataclasses.replace(cfg.rl, align_wrist=True))
    pick = MlpActor.load(Path(__file__).resolve().parents[1] / "models" / "sac_picklift.npz")
    env = PickPlaceEnv(cfg, obs_source="perception", object_yaw_range=cfg.object.yaw_range)
    try:
        obs, info = env.reset(seed=seed)
        for _ in range(cfg.rl.max_episode_steps):
            if info["lifted"]:
                break
            obs, _, _, _, info = env.step(pick(obs[:10]))
        assert info["lifted"] and info["tilt"] < 0.1, (info["lifted"], info["tilt"])     # an upright hold
        placer = PickPlacePipeline(env.scene, env.camera, controller=env.controller)
        held = PickPlaceResult(Outcome.SUCCESS, PickResult(Outcome.SUCCESS), info["goal"][:2], info["pick_xy"])
        assert placer.place(info["goal"][:2], held, yaw=env.wrist_yaw).outcome is Outcome.SUCCESS
    finally:
        env.close()


def test_alignment_leaves_a_nearly_square_cube_exactly_as_without_it(cfg):
    import dataclasses

    def rollout(align):
        c = cfg.replace(rl=dataclasses.replace(cfg.rl, align_wrist=align, object_yaw_range=[0.03, 0.03]))
        env = PickLiftEnv(c, obs_source="ground_truth")
        obs, _ = env.reset(seed=1)
        trace = [obs]
        for a in ([0.3, -0.2, -0.8, -1.0],) * 6 + ([0.0, 0.0, -0.5, 1.0],) * 4:
            trace.append(env.step(np.array(a, dtype=np.float32))[0])
        env.close()
        return np.array(trace)
    # 1.7 deg is inside the deadband: even a tiny turn changes the arm's IK and a contact-rich pick (seed 30044)
    assert np.array_equal(rollout(True), rollout(False))


def test_alignment_does_not_reread_the_yaw_once_the_hand_is_low_over_the_cube(cfg):
    env = _aligned_env(cfg, align=True)
    env.reset(seed=0)
    env._steps, env._wrist_yaw = 1, 0.2                # partway through the turn towards 0.5
    env._target = np.array([0.5, 0.0, PickLiftEnv.GUARD_HEIGHT - 0.02])
    env._align_wrist()
    assert env.wrist_yaw == 0.2                        # low: contact can spin the cube (seed 30099), so it holds
    env._target[2] = PickLiftEnv.GUARD_HEIGHT + 0.05
    env._align_wrist()
    assert env.wrist_yaw > 0.2                         # high, on the approach: keeps turning to the cube
    env.close()
