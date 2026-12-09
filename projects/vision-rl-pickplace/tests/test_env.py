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
