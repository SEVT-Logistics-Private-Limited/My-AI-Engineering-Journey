import dataclasses

import gymnasium as gym
import numpy as np
import pytest
from gymnasium.utils.env_checker import check_env

from pickplace.env_place import OBS_DIM, PickPlaceEnv, register
from pickplace.rewards import place_potential, place_potential_max, place_step_reward


class ScriptedPlacer:
    """Hand-written policy through the action API: proves the task is solvable,
    and with ``release_height``/``hold`` it acts out the reward hacks to reject."""

    def __init__(self, release_height: float = 0.02, hold: bool = False):
        self.release_height, self.hold = release_height, hold
        self.closing = self.released = False

    def __call__(self, obs):
        ee, width, obj, goal, lifted = obs[:3], obs[3], obs[4:7], obs[10:13], obs[16]
        rel = obj - ee
        if not lifted:
            if not self.closing and width > 0.06:
                if np.linalg.norm(rel[:2]) > 0.01:
                    return np.r_[np.clip(rel[:2] / 0.03, -1, 1), np.clip((obj[2] + 0.06 - ee[2]) / 0.03, -1, 1), -1]
                if abs(rel[2]) > 0.008:
                    return np.r_[np.clip(rel / 0.03, -1, 1), -1]
            self.closing = True
            return np.r_[0, 0, 1 if width < 0.045 else 0, 1]
        if self.released:
            return np.r_[0, 0, 1, -1]
        d = goal[:2] - obj[:2]
        if np.linalg.norm(d) > 0.004:
            return np.r_[np.clip(d / 0.03, -1, 1), np.clip((0.12 - obj[2]) / 0.03, -1, 1), 1]
        target_z = goal[2] + self.release_height
        if abs(obj[2] - target_z) > 0.004:
            return np.r_[np.clip(d / 0.03, -1, 1), np.clip((target_z - obj[2]) / 0.03, -1, 1), 1]
        if self.hold:
            return np.r_[0, 0, 0, 1]
        self.released = True
        return np.r_[0, 0, 0, -1]


def run_episode(env, policy, seed):
    obs, info = env.reset(seed=seed)
    rewards, done = [], False
    while not done:
        obs, r, terminated, truncated, info = env.step(policy(obs))
        rewards.append(r)
        done = terminated or truncated
    return np.array(rewards), terminated, info


@pytest.fixture(scope="module")
def env(cfg):
    e = PickPlaceEnv(cfg)
    yield e
    e.close()


def test_passes_gymnasium_checker(cfg):
    e = PickPlaceEnv(cfg)
    try:
        check_env(e, skip_render_check=True)
    finally:
        e.close()


def test_observation_shape_and_seeded_reset(env):
    a, info = env.reset(seed=3)
    b, _ = env.reset(seed=3)
    assert a.shape == (OBS_DIM,) == (17,)
    np.testing.assert_allclose(a, b, atol=1e-5)
    assert a[16] == 0.0 and not info["is_success"]


def test_goal_matches_the_baseline_for_the_same_seed(cfg, env):
    from pickplace.task import sample_place_goal

    obs, _ = env.reset(seed=30000)
    rng = np.random.default_rng(30000)
    pick = np.array([rng.uniform(*cfg.workspace.object_x), rng.uniform(*cfg.workspace.object_y)])
    rng.uniform(*cfg.object.yaw_range)            # the baseline's yaw draw
    np.testing.assert_allclose(obs[10:12], sample_place_goal(rng, pick, cfg), atol=1e-6)
    np.testing.assert_allclose(obs[4:6], pick, atol=2e-3)


@pytest.mark.parametrize("obs_source,start,seeds", [
    ("ground_truth", "scratch", (0, 1, 2)), ("ground_truth", "curriculum", (3, 4)),
    ("ground_truth", "in_hand", (6, 7)), ("ground_truth", "handover", (8,)), ("perception", "scratch", (5,)),
])
def test_task_is_solvable(cfg, obs_source, start, seeds):
    e = PickPlaceEnv(cfg, obs_source=obs_source, start=start)
    try:
        for seed in seeds:
            rewards, terminated, info = run_episode(e, ScriptedPlacer(), seed)
            assert info["is_success"] and terminated, (obs_source, seed, info["outcome"])
            assert info["distance_moved"] >= cfg.place.min_distance
            assert rewards[-1] > cfg.place.rl.reward.success_bonus / 2
    finally:
        e.close()


def test_reverse_curriculum_starts_holding_the_cube_above_the_goal(cfg):
    cur = dataclasses.replace(cfg.place.rl.curriculum, start_grasped_prob=0.0, start_above_goal_prob=1.0)
    c = cfg.replace(place=dataclasses.replace(cfg.place, rl=dataclasses.replace(cfg.place.rl, curriculum=cur)))
    e = PickPlaceEnv(c, start="curriculum")
    try:
        obs, info = e.reset(seed=7)
        assert info["lifted"] and info["grasped"] and obs[16] == 1.0
        assert info["distance_to_goal"] < 2 * cfg.place.goal_tolerance
        bottom = info["object_position"][2] - cfg.object.size / 2
        assert cfg.place.max_release_height < bottom < 0.15     # must lower before letting go
        rewards, terminated, info = run_episode(e, ScriptedPlacer(), seed=7)
        assert info["is_success"] and terminated
    finally:
        e.close()


@pytest.mark.parametrize("start", ["curriculum", "in_hand", "handover"])
def test_training_starts_reject_perception(cfg, start):
    with pytest.raises(ValueError, match="training"):
        PickPlaceEnv(cfg, obs_source="perception", start=start)


def test_handover_start_holds_the_cube_lifted_above_the_pick_spot(cfg):
    e = PickPlaceEnv(cfg, start="handover")
    lo, hi = cfg.place.rl.skill.held_height_range
    try:
        for seed in range(3):
            obs, info = e.reset(seed=seed)
            assert info["lifted"] and info["grasped"] and obs[16] == 1.0
            assert np.linalg.norm(info["object_position"][:2] - info["pick_xy"]) < 0.03
            assert lo - 0.02 < obs[2] < hi + 0.02          # hand height in the configured range
    finally:
        e.close()


def test_drop_height_softens_only_low_releases(cfg):
    """A release recorded at about 3.5 cm fails the success rule either way, but ends the episode only by default.

    (A scripted release with the cube bottom 4.5 cm up is recorded at ~3.5 cm: the cube slides down the
    opening finger pads, and the release height is measured when contact ends.)"""
    for drop_height, ends in ((None, True), (cfg.place.rl.skill.drop_height, False)):
        e = PickPlaceEnv(cfg, drop_height=drop_height)
        try:
            obs, _ = e.reset(seed=0)
            policy = ScriptedPlacer(release_height=0.045)
            outcomes, terminated, truncated = [], False, False
            while not (terminated or truncated):
                obs, r, terminated, truncated, info = e.step(policy(obs))
                outcomes.append(info["outcome"])
            assert "released_too_high" in outcomes and not info["is_success"]
            assert terminated is ends
        finally:
            e.close()


def test_precision_bonus_pays_more_for_a_centred_placement(cfg):
    """The scripted placer lands within a few mm of the goal: the bonus is nearly the full amount."""
    w, bonus = cfg.place.rl.reward, 25.0
    last = {}
    for b in (0.0, bonus):
        e = PickPlaceEnv(cfg, precision_bonus=b)
        try:
            rewards, terminated, info = run_episode(e, ScriptedPlacer(), seed=1)
            assert info["is_success"] and terminated
            last[b] = rewards[-1]
            centred = 1.0 - info["distance_to_goal"] / cfg.place.goal_tolerance
        finally:
            e.close()
    assert last[bonus] - last[0.0] == pytest.approx(bonus * centred, abs=1e-6)
    assert last[bonus] > w.success_bonus + 0.8 * bonus


def test_unknown_start_rejected(cfg):
    with pytest.raises(ValueError, match="start"):
        PickPlaceEnv(cfg, start="teleport")


def test_registered_with_gymnasium():
    register()
    e = gym.make("PickPlace-v0")
    obs, _ = e.reset(seed=0)
    assert obs.shape == (OBS_DIM,)
    e.close()


# ------------------------------------------------------------------ reward hacking
def test_hovering_with_the_cube_at_the_goal_never_pays(cfg, env):
    rewards, terminated, info = run_episode(env, ScriptedPlacer(hold=True), seed=1)
    assert not info["is_success"] and not terminated
    assert info["outcome"] == "not_released" and info["distance_to_goal"] < cfg.place.goal_tolerance
    assert np.all(rewards[-50:] < 0)           # every step of hovering costs reward


def test_cube_on_the_goal_without_lifting_is_not_success(cfg, env):
    """Pushing or sliding: the cube reaches the goal without ever being lifted."""
    obs, _ = env.reset(seed=2)
    env.scene.place_object(obs[10:12], 0.0)
    for _ in range(20):
        obs, r, terminated, _, info = env.step(np.array([0, 0, 1.0, -1.0]))
        assert not terminated and r < 0
    assert info["outcome"] == "not_lifted" and info["distance_to_goal"] < 0.005


def test_throwing_is_a_terminal_failure(cfg, env):
    rewards, terminated, info = run_episode(env, ScriptedPlacer(release_height=0.10), seed=0)
    assert terminated and not info["is_success"]
    assert info["outcome"] == "released_too_high"
    assert rewards[-1] < -cfg.place.rl.reward.fail_penalty / 2


def _potential(cfg, **state):
    return place_potential(cfg.place.rl.reward, cfg.task.success_lift, **state)


def _random_states(rng, n):
    return [dict(lifted=bool(rng.random() < 0.5), grasped=bool(rng.random() < 0.5),
                 reach_dist=rng.uniform(0, 0.6), lift=rng.uniform(0, 0.2),
                 goal_dist=rng.uniform(0, 0.6), bottom_height=rng.uniform(0, 0.25)) for _ in range(n)]


def test_dense_reward_never_pays_for_standing_still_or_looping(cfg):
    """Dense (default): every step costs at least step_penalty, whatever the state."""
    w = cfg.place.rl.reward
    assert w.shaping == "dense"
    phi_max = place_potential_max(w, cfg.task.success_lift)
    for s in _random_states(np.random.default_rng(0), 500):
        phi = _potential(cfg, **s)
        assert 0 <= phi <= phi_max + 1e-12
        r = place_step_reward(w, cfg.place.rl.gamma, cfg.task.success_lift, phi, phi_prev=0.0)
        assert r <= -w.step_penalty + 1e-12


def test_dense_pick_stage_matches_pick_and_lift_reward(cfg):
    """Before the lift, the dense reward is PickLiftEnv's reward shape up to a constant."""
    w = cfg.place.rl.reward

    def dense(**s):
        return place_step_reward(w, cfg.place.rl.gamma, cfg.task.success_lift, _potential(cfg, **s), 0.0)

    base = dict(lifted=False, goal_dist=0.2, bottom_height=0.0)
    far = dense(**base, grasped=False, reach_dist=0.3, lift=0.0)
    near = dense(**base, grasped=False, reach_dist=0.1, lift=0.0)
    held = dense(**base, grasped=True, reach_dist=0.0, lift=0.03)
    assert near - far == pytest.approx(w.reach_weight * 0.2)
    assert held - near == pytest.approx(w.reach_weight * 0.1 + w.grasp_bonus + w.lift_weight * 0.03)


def _loop_return(cfg, states):
    """Total potential-shaping reward around a closed loop of states (first == last)."""
    gamma = cfg.place.rl.gamma
    phis = [_potential(cfg, **s) for s in states]
    return sum(gamma * b - a for a, b in zip(phis, phis[1:]))


def test_lifting_again_and_again_earns_nothing(cfg):
    held = dict(lifted=True, grasped=True, reach_dist=0.0, goal_dist=0.2)
    loop = [dict(held, lift=0.06, bottom_height=0.06), dict(held, lift=0.0, bottom_height=0.0),
            dict(held, lift=0.06, bottom_height=0.06)]
    assert _loop_return(cfg, loop * 5) < 0
    # Once lifted, the lift height away from the goal no longer changes the potential.
    assert _potential(cfg, **loop[0]) == _potential(cfg, **loop[1])


def test_putting_down_and_picking_up_again_earns_nothing(cfg):
    on_goal = dict(lifted=True, reach_dist=0.0, lift=0.0, goal_dist=0.01, bottom_height=0.0)
    loop = [dict(on_goal, grasped=True), dict(on_goal, grasped=False),
            dict(on_goal, grasped=True, lift=0.1, bottom_height=0.1), dict(on_goal, grasped=True)]
    assert _loop_return(cfg, loop) < 0


def test_no_loop_of_states_pays(cfg):
    """Potential mode: phi >= 0, so any closed loop returns (gamma - 1) * sum(phi) <= 0."""
    rng = np.random.default_rng(0)
    for _ in range(200):
        states = _random_states(rng, int(rng.integers(2, 8)))
        assert all(_potential(cfg, **s) >= 0 for s in states)
        assert _loop_return(cfg, states + states[:1]) <= 1e-12


def test_progress_through_the_stages_increases_the_potential(cfg):
    stages = [
        dict(lifted=False, grasped=False, reach_dist=0.3, lift=0.0, goal_dist=0.2, bottom_height=0.0),
        dict(lifted=False, grasped=False, reach_dist=0.0, lift=0.0, goal_dist=0.2, bottom_height=0.0),
        dict(lifted=False, grasped=True, reach_dist=0.0, lift=0.0, goal_dist=0.2, bottom_height=0.0),
        dict(lifted=True, grasped=True, reach_dist=0.0, lift=0.05, goal_dist=0.2, bottom_height=0.05),
        dict(lifted=True, grasped=True, reach_dist=0.0, lift=0.10, goal_dist=0.0, bottom_height=0.10),
        dict(lifted=True, grasped=True, reach_dist=0.0, lift=0.00, goal_dist=0.0, bottom_height=0.0),
    ]
    phis = [_potential(cfg, **s) for s in stages]
    assert all(b > a for a, b in zip(phis, phis[1:])), phis


def _joint_states(e):
    import pybullet as p

    c, robot = e.scene.client, e.scene.robot_id
    return [p.getJointState(robot, j, physicsClientId=c)[:2] for j in range(p.getNumJoints(robot, physicsClientId=c))]


@pytest.mark.parametrize("parts", [(5, 5), (2, 2, 2, 2, 2)])
def test_a_step_spread_over_ticks_is_exactly_one_step(cfg, parts):
    """The live demo's slow motion: begin_step, the physics steps in pieces, end_step."""
    assert sum(parts) == cfg.sim.control_substeps
    whole, split = PickPlaceEnv(cfg), PickPlaceEnv(cfg)
    try:
        whole.reset(seed=3)
        split.reset(seed=3)
        policy = ScriptedPlacer()
        obs = whole._observe()
        for _ in range(60):
            action = policy(obs)
            obs, r, term, trunc, info = whole.step(action)
            split.begin_step(action)
            for n in parts:
                split.scene.step(n)
            obs2, r2, term2, trunc2, info2 = split.end_step()
            assert np.array_equal(obs, obs2) and (r, term, trunc) == (r2, term2, trunc2)
            assert info["outcome"] == info2["outcome"] and np.array_equal(info["object_position"], info2["object_position"])
            assert _joint_states(whole) == _joint_states(split)
            if term or trunc:
                break
        assert info["lifted"]                      # the comparison covered the grasp, not only the reach
    finally:
        whole.close()
        split.close()


def test_switching_settings_between_episodes(cfg):
    e = PickPlaceEnv(cfg)
    try:
        e.set_obs_source("perception")
        e.reset(seed=1)
        assert e.last_frame is not None and e.last_frame.rgb.shape == (cfg.camera.height, cfg.camera.width, 3)
        first = e.last_frame
        e.step(np.zeros(4))
        assert e.last_frame is not first                       # a new picture every step under perception
        e.set_obs_source("ground_truth")
        e.reset(seed=1)
        assert e.last_frame is None and e.last_detection is None
        e.set_drop_height(cfg.place.rl.skill.drop_height)
        e.set_drop_height(None)
        with pytest.raises(ValueError):
            e.set_drop_height(cfg.place.max_release_height / 2)
        with pytest.raises(ValueError):
            e.set_obs_source("lidar")
    finally:
        e.close()
    training = PickPlaceEnv(cfg, start="handover")
    try:
        with pytest.raises(ValueError, match="training"):
            training.set_obs_source("perception")
    finally:
        training.close()
