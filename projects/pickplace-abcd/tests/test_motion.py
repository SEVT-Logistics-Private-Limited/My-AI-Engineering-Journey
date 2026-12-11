"""motion.turn_to (Phase 4): the minimum-jerk joint-1 turn and every check it enforces, each breach injected."""

import math
from dataclasses import replace

import numpy as np
import pybullet as p
import pytest
from pickplace.config import load_config, project_path
from pickplace.pick_recovery import held_up
from pickplace.sim import ARM_JOINTS, Scene

from pickplace_abcd import equivalence as E
from pickplace_abcd.env import FRONT, StationPickPlaceEnv, TurnError
from pickplace_abcd.failures import Stage
from pickplace_abcd.motion import (
    MIN_JERK_PEAK,
    TurnLimits,
    min_jerk,
    robot_contacts,
    turn_profile,
    turn_to,
)
from pickplace_abcd.pick import ABCDPick, turn_and_pick
from pickplace_abcd.stations import load_layout

LAYOUT = load_layout()
LIMITS = LAYOUT.turn
JOINT_LIMIT, MARGIN = LAYOUT.limits.joint1_limit_deg, LAYOUT.limits.margin_deg


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture
def scene(cfg):
    sc = Scene(cfg, coupled_fingers=True)
    sc.reset()
    sc.place_object(np.array([-0.5, 0.0]), 0.0)          # out of the way
    sc.step(20)
    yield sc
    sc.close()


def joints(sc):
    return np.array([p.getJointState(sc.robot_id, j, physicsClientId=sc.client)[0] for j in ARM_JOINTS])


def at_home(sc, cfg, q1_deg: float = 0.0):
    home = np.array(cfg.robot.home_joints)
    home[0] = math.radians(q1_deg)
    for j, q in zip(ARM_JOINTS, home):
        p.resetJointState(sc.robot_id, j, float(q), physicsClientId=sc.client)
    p.setJointMotorControlArray(sc.robot_id, ARM_JOINTS, p.POSITION_CONTROL, targetPositions=home.tolist(),
                                forces=[cfg.robot.arm_max_force] * 7, physicsClientId=sc.client)
    sc.step(20)


def turn(sc, cfg, deg, limits=LIMITS, **kw):
    return turn_to(sc, cfg.robot.home_joints, math.radians(deg), limits, kw.pop("limit", JOINT_LIMIT),
                   kw.pop("margin", MARGIN), **kw)


# ------------------------------------------------------------------ profile
def test_min_jerk_starts_and_ends_at_rest():
    s = np.linspace(0, 1, 10001)
    x = min_jerk(s)
    assert x[0] == 0 and x[-1] == 1 and np.all(np.diff(x) >= 0)
    v = np.gradient(x, s)
    assert abs(v[0]) < 1e-3 and abs(v[-1]) < 1e-3 and v.max() == pytest.approx(MIN_JERK_PEAK, abs=1e-6)


@pytest.mark.parametrize("q0, q1", [(0.0, 2.2689), (2.2689, -2.2689), (-0.785, 0.0), (0.3, 0.3001)])
def test_profile_ends_exactly_at_the_target_within_the_speed(q0, q1):
    dt, peak = 1 / 24, math.radians(54)
    q = turn_profile(q0, q1, peak, dt)
    assert q[-1] == q1
    steps = np.abs(np.diff(np.r_[q0, q])) / dt
    assert steps.max() <= peak + 1e-9
    assert np.all(np.sign(np.diff(np.r_[q0, q])) * np.sign(q1 - q0) >= 0)       # never turns back


def test_profile_edge_cases():
    assert turn_profile(0.5, 0.5, 1.0, 0.1).size == 0
    with pytest.raises(ValueError):
        turn_profile(0, 1, 0.0, 0.1)
    with pytest.raises(ValueError):
        turn_profile(0, 1, 1.0, -0.1)


def test_turn_limits_come_from_the_layout_and_are_validated():
    assert LIMITS.max_speed_deg_s == 60 and LIMITS.profile_speed == pytest.approx(math.radians(54))
    good = {"max_speed_deg_s": 60, "profile_fraction": 0.9, "home_tolerance_deg": 0.5, "arrive_tolerance_deg": 0.1,
            "settle_ticks": 24}
    for key, bad in [("profile_fraction", 1.0), ("max_speed_deg_s", 0), ("settle_ticks", 0)]:
        with pytest.raises(ValueError):
            TurnLimits.from_dict({**good, key: bad})


# ------------------------------------------------------------------ the turn
@pytest.mark.parametrize("start, target", [(0, 130), (0, -130), (130, -130), (-45, 45)])
def test_turn_arrives_smoothly_with_only_joint_1_moving(scene, cfg, start, target):
    at_home(scene, cfg, start)
    ticks = []
    res = turn(scene, cfg, target, on_step=lambda: ticks.append(joints(scene)))
    assert res.ok, res.label()
    q = np.array(ticks)
    home = np.array(cfg.robot.home_joints)
    assert abs(math.degrees(q[-1, 0]) - target) <= LIMITS.arrive_tolerance_deg
    assert np.degrees(np.abs(q[:, 1:] - home[1:])).max() <= LIMITS.home_tolerance_deg
    speed = np.degrees(np.abs(np.diff(np.r_[[math.radians(start)], q[:, 0]]))) * 24
    assert speed.max() < LIMITS.max_speed_deg_s and res.peak_speed_deg_s == pytest.approx(speed.max())
    assert res.contacts == [] and res.ticks == len(ticks)
    # Minimum jerk: no faster than the profile's peak, and it takes at least the profile's time.
    assert res.ticks >= MIN_JERK_PEAK * abs(target - start) / (LIMITS.max_speed_deg_s * LIMITS.profile_fraction) * 24


def test_no_turn_needed_is_ok_at_once(scene, cfg):
    at_home(scene, cfg, 45)
    res = turn(scene, cfg, 45)
    assert res.ok and res.ticks <= 2


def test_target_outside_the_limit_is_refused_without_moving(scene, cfg):
    at_home(scene, cfg, 0)
    res = turn(scene, cfg, JOINT_LIMIT - MARGIN + 0.5)
    assert not res.ok and res.stage is Stage.LIMIT and res.ticks == 0
    assert abs(joints(scene)[0]) < 1e-3


def test_joint_1_past_the_limit_stops_with_limit(scene, cfg):
    at_home(scene, cfg, 30)
    res = turn(scene, cfg, 20, limit=34, margin=8)            # the arm starts at 30, past 34 - 8
    assert not res.ok and res.stage is Stage.LIMIT and res.ticks == 1


def test_not_at_home_is_refused(scene, cfg):
    at_home(scene, cfg, 0)
    p.resetJointState(scene.robot_id, ARM_JOINTS[3], cfg.robot.home_joints[3] + 0.1, physicsClientId=scene.client)
    res = turn(scene, cfg, 45)
    assert not res.ok and res.stage is Stage.TURN and res.reason.startswith("not at home") and res.ticks == 0


def test_contact_stops_the_turn_and_holds(scene, cfg):
    at_home(scene, cfg, 0)
    hand = np.array(p.getLinkState(scene.robot_id, 11, physicsClientId=scene.client)[4])
    r = np.hypot(*hand[:2])
    a = math.radians(20)                                     # an obstacle 20 deg along the hand's circle
    box = p.createCollisionShape(p.GEOM_BOX, halfExtents=[0.03, 0.03, 0.03], physicsClientId=scene.client)
    obstacle = p.createMultiBody(0, box, basePosition=[r * math.cos(a), r * math.sin(a), hand[2]],
                                 physicsClientId=scene.client)
    res = turn(scene, cfg, 45)
    assert not res.ok and res.stage is Stage.TURN and res.reason.startswith("contact")
    assert any(f"body {obstacle}" in c for c in res.contacts)
    stopped = joints(scene)[0]
    assert math.degrees(stopped) < 20
    scene.step(cfg.sim.control_substeps * 24)                # held: it does not carry on turning
    assert abs(joints(scene)[0] - stopped) < math.radians(1)


def test_the_wrist_self_contact_is_the_only_one_allowed(scene, cfg):
    at_home(scene, cfg, 0)
    raw = p.getContactPoints(bodyA=scene.robot_id, physicsClientId=scene.client)
    assert {frozenset({c[3], c[4]}) for c in raw if c[2] == scene.robot_id} <= {frozenset({6, 8})}
    assert robot_contacts(scene.robot_id, scene.client) == []
    hand = p.getLinkState(scene.robot_id, 8, physicsClientId=scene.client)[4]      # panda_hand
    p.resetBasePositionAndOrientation(scene.object_id, hand, [0, 0, 0, 1], physicsClientId=scene.client)
    p.performCollisionDetection(physicsClientId=scene.client)
    assert any(f"body {scene.object_id}" in c for c in robot_contacts(scene.robot_id, scene.client))


def test_speed_over_the_limit_stops_the_turn(scene, cfg):
    at_home(scene, cfg, 0)
    fast = replace(LIMITS, profile_fraction=1.5)               # a profile at 90 deg/s: an injected fault
    res = turn(scene, cfg, 90, limits=fast)
    assert not res.ok and res.stage is Stage.TURN and res.reason.startswith("speed")
    assert res.peak_speed_deg_s > LIMITS.max_speed_deg_s


def test_drift_of_joints_2_to_7_stops_the_turn(scene, cfg):
    at_home(scene, cfg, 0)
    ticks = []

    def knock():                                              # an injected fault: the elbow knocked 1 deg on tick 10
        ticks.append(1)
        if len(ticks) == 10:
            q = cfg.robot.home_joints[3] + math.radians(1)
            p.resetJointState(scene.robot_id, ARM_JOINTS[3], q, physicsClientId=scene.client)

    res = turn(scene, cfg, 90, on_step=knock)
    assert not res.ok and res.stage is Stage.TURN and res.reason.startswith("drift") and res.ticks == 10


def test_not_arriving_stops_the_turn(scene, cfg):
    at_home(scene, cfg, 0)
    res = turn(scene, cfg, 45, limits=replace(LIMITS, arrive_tolerance_deg=1e-9, settle_ticks=2))
    assert not res.ok and res.stage is Stage.TURN and res.reason.startswith("did not arrive")


# ------------------------------------------------------------------ in the env
@pytest.fixture(scope="module")
def env(cfg):
    e = StationPickPlaceEnv(cfg, station="STATION_B", obs_source="perception")
    yield e
    e.close()


def test_reset_with_a_turn_sees_the_same_world(env):
    obs, info = env.reset(seed=10003)
    assert env.last_turn is None
    obs_t, info_t = env.reset(seed=10003, options={"turn_from": "STATION_C"})
    t = env.last_turn
    assert t.ok and t.start_deg == pytest.approx(-130, abs=1e-6) and t.target_deg == pytest.approx(130)
    np.testing.assert_array_equal(info["goal"], info_t["goal"])
    np.testing.assert_allclose(obs, obs_t, atol=1e-3)          # same cube, goal and hand start; the arm's state
    assert env.scene.arm_theta is None                         # differs by the turn's last micro-radians


def test_reset_refuses_bad_turn_requests(cfg, env):
    with pytest.raises(ValueError, match="unknown station"):
        env.reset(seed=10003, options={"turn_from": "STATION_Z"})
    train = StationPickPlaceEnv(cfg, station="STATION_A", start="handover")
    try:
        with pytest.raises(ValueError, match="scratch"):
            train.reset(seed=10003, options={"turn_from": FRONT})
    finally:
        train.close()


def test_a_stopped_turn_raises_and_labels_the_episode(cfg, env, monkeypatch):
    picker = ABCDPick(env, lambda o: pytest.fail("no pick after a stopped turn"), held_up(env),
                      cfg.rl.max_episode_steps)
    monkeypatch.setattr(env, "layout", replace(LAYOUT, turn=replace(LIMITS, profile_fraction=1.5)))   # 90 deg/s
    with pytest.raises(TurnError) as exc:
        env.reset(seed=10003, options={"turn_from": FRONT})
    assert exc.value.result.stage is Stage.TURN and env.last_turn is exc.value.result
    ep = turn_and_pick(env, picker, 10003, FRONT)
    assert ep.outcome == "turn" and ep.reason.startswith("speed") and ep.steps == 0


def test_turn_and_pick_succeeds_after_the_longest_turn(cfg, env):
    ev = E.live_evaluate()
    model = ev._load_policy(cfg, str(project_path(ev.DEFAULT_MODELS["lift"])))
    picker = ABCDPick(env, ev.act(model), held_up(env), cfg.rl.max_episode_steps)
    ep = turn_and_pick(env, picker, 10003, "STATION_C")       # C -> B: 260 deg, through the front
    assert ep.outcome == "success", ep
    assert ep.turn.ok and ep.lift >= cfg.task.success_lift and env.scene.is_grasped()
