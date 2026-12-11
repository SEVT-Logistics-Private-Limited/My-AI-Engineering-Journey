"""motion.swing and env.rebase (Phase 5): the swing hands over above the target zone in its frame, and every check
it enforces stops it with its label when a fault is injected.

The block is picked with the live scripted pick (``PickPipeline.pick``), flat, ground truth: the same hold on every
machine, so the injected faults land the same way everywhere (F6)."""

import math
from dataclasses import replace

import numpy as np
import pybullet as p
import pytest
from pickplace.config import load_config

from pickplace_abcd.env import StationPickPlaceEnv
from pickplace_abcd.failures import Stage
from pickplace_abcd.frames import to_station, to_world
from pickplace_abcd.motion import (
    GRIPPER_LINKS,
    HAND_LINK,
    Joint1Stats,
    SwingLimits,
    block_in_hand,
    carry_contacts,
    read_joints,
    rotate_joint1,
    swing,
    turn_profile,
)
from pickplace_abcd.stations import load_layout

LAYOUT = load_layout()
SW = LAYOUT.swing
LIMIT, MARGIN = LAYOUT.limits.joint1_limit_deg, LAYOUT.limits.margin_deg
SEED = 10011


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def env(cfg):
    e = StationPickPlaceEnv(cfg, station="STATION_A", obs_source="ground_truth")
    yield e
    e.close()


def held(env, station="STATION_A", seed=SEED):
    """Reset at ``station`` and pick the block with the live scripted pick: held and lifted."""
    env.set_station(station)
    env.reset(seed=seed)
    result = env._picker.pick()
    assert result.success, result
    env._gripper_closed = True
    env.controller.set_gripper(closed=True)
    return env


def do_swing(env, to, limits=SW, **kw):
    return swing(env, to, limits, kw.pop("limit", LIMIT), kw.pop("margin", MARGIN), **kw)


def test_swing_limits_come_from_the_layout_and_are_validated():
    assert SW.carry_height == 0.20 and SW.handover_height == 0.10 and SW.max_speed_deg_s == 45
    good = {"carry_height": 0.2, "handover_height": 0.1, "max_speed_deg_s": 45, "max_acc_deg_s2": 90,
            "profile_fraction": 0.9, "arrive_tolerance_deg": 0.1, "rotate_settle_ticks": 24, "settle_ticks": 10,
            "max_slip": 0.01, "drift_tolerance_deg": 0.5, "handover_hand_z": [0.05, 0.15],
            "handover_xy_tolerance": 0.03}
    assert SwingLimits.from_dict(good) == SW
    for key, bad in [("handover_height", 0.16), ("carry_height", 0.12), ("profile_fraction", 1.0), ("max_slip", 0)]:
        with pytest.raises(ValueError):
            SwingLimits.from_dict({**good, key: bad})


def test_profile_respects_the_acceleration_bound():
    dt, v, a = 1 / 24, math.radians(40.5), math.radians(5.0)          # a low bound: acceleration sets the time
    q = turn_profile(0.0, math.radians(85), v, dt, a)
    speed = np.diff(np.r_[0.0, q]) / dt
    assert np.abs(np.diff(np.r_[0.0, speed])).max() / dt <= a * 1.01
    assert np.abs(speed).max() <= v


@pytest.mark.parametrize("a, b", [("STATION_A", "STATION_B"), ("STATION_B", "STATION_C"), ("STATION_D", "STATION_A")])
def test_swing_hands_over_above_the_target_zone(env, cfg, a, b):
    held(env, a)
    pick_w, goal_w = to_world(np.r_[env._pick_xy, 0.0], env.theta), to_world(env._goal, env.theta)
    est_w = to_world(env._object_estimate, env.theta)
    q1 = []
    r = do_swing(env, b, on_step=lambda: q1.append(read_joints(env.scene.world)[0][0]))
    assert r.ok, r.label()
    assert env.station == b and env.theta == pytest.approx(LAYOUT.station(b).theta)
    expected = LAYOUT.station(b).angle_deg - LAYOUT.station(a).angle_deg
    assert r.rotate_deg == pytest.approx(expected)                   # B -> C: -260, through the front
    assert max(abs(math.degrees(v)) for v in q1) <= LIMIT - MARGIN
    hand = env.controller.ee_position()                            # in b's frame
    np.testing.assert_allclose(hand[:2], LAYOUT.frame.drop_center, atol=0.002)
    assert SW.handover_hand_z[0] <= hand[2] <= SW.handover_hand_z[1]
    assert env.scene.is_grasped() and r.max_slip_m < SW.max_slip
    assert r.peak_speed_deg_s <= SW.max_speed_deg_s and r.peak_acc_deg_s2 <= SW.max_acc_deg_s2
    # Rebase: world-fixed positions re-expressed in b's frame; the hand target where the hand is.
    tb = env.theta
    np.testing.assert_allclose(env._pick_xy, to_station(pick_w, tb)[:2], atol=1e-9)
    np.testing.assert_allclose(env._goal, to_station(goal_w, tb), atol=1e-9)
    np.testing.assert_allclose(env._object_estimate, to_station(est_w, tb), atol=1e-9)   # not attached (truth)
    np.testing.assert_allclose(env._target, hand, atol=1e-12)
    # The block really is above b's zone, in the world.
    cube_w = env.scene.world.object_state().position
    np.testing.assert_allclose(to_station(cube_w, tb)[:2], LAYOUT.frame.drop_center, atol=0.02)


def test_margin_speed_scales_the_rotation_and_its_limits(env):
    held(env, "STATION_B")
    r = do_swing(env, "STATION_C", speed_factor=1.5)
    assert r.ok, r.label()
    assert SW.max_speed_deg_s < r.peak_speed_deg_s <= 1.5 * SW.max_speed_deg_s


def test_swing_refuses_without_a_held_block(env):
    env.set_station("STATION_A")
    env.reset(seed=SEED)
    q0 = read_joints(env.scene.world)[0]
    r = do_swing(env, "STATION_B")
    assert not r.ok and r.stage is Stage.GRASP and r.ticks == 0 and env.station == "STATION_A"
    np.testing.assert_allclose(read_joints(env.scene.world)[0], q0, atol=1e-3)


def test_swing_to_the_same_station_is_a_plan_refusal(env):
    held(env, "STATION_A")
    r = do_swing(env, "STATION_A")
    assert not r.ok and r.stage is Stage.PLAN and r.ticks == 0


def test_dropped_block_stops_the_swing_and_holds(env):
    held(env, "STATION_A")
    ticks = []

    def let_go():                                                    # injected fault: the gripper opens
        ticks.append(1)
        if len(ticks) == 40:
            env.controller.set_gripper(closed=False)

    r = do_swing(env, "STATION_C", on_step=let_go)
    assert not r.ok and r.stage is Stage.TRANSIT and r.reason.startswith("dropped") and r.phase == "rotate"
    assert env.station == "STATION_A"                                # stopped before the rebase
    q = read_joints(env.scene.world)[0]
    env.scene.world.step(env.cfg.sim.control_substeps * 24)
    np.testing.assert_allclose(read_joints(env.scene.world)[0], q, atol=math.radians(1))    # held


def test_slip_in_the_hand_stops_the_swing(env):
    held(env, "STATION_A")
    sc, ticks = env.scene.world, []

    def shove():                                                     # injected fault: the block slides 12 mm
        ticks.append(1)
        if len(ticks) == 30:
            pos, orn = p.getBasePositionAndOrientation(sc.object_id, physicsClientId=sc.client)
            p.resetBasePositionAndOrientation(sc.object_id, np.r_[pos[:2], pos[2] - 0.012], orn,
                                              physicsClientId=sc.client)

    r = do_swing(env, "STATION_B", on_step=shove)
    assert not r.ok and r.stage is Stage.TRANSIT and r.reason.startswith("slip") and r.max_slip_m >= SW.max_slip


def test_contact_on_the_swing_circle_stops_the_rotation(env):
    held(env, "STATION_A")
    sc = env.scene.world
    mid = math.radians(87.5)                                         # half-way from A (45) to B (130)
    r_hand = float(np.hypot(*LAYOUT.frame.drop_center))
    box = p.createCollisionShape(p.GEOM_BOX, halfExtents=[0.03, 0.03, 0.03], physicsClientId=sc.client)
    obstacle = p.createMultiBody(0, box, basePosition=[r_hand * math.cos(mid), r_hand * math.sin(mid),
                                                       SW.carry_height], physicsClientId=sc.client)
    r = do_swing(env, "STATION_B")
    assert not r.ok and r.stage is Stage.TRANSIT and r.phase == "rotate" and r.reason.startswith("contact")
    assert any(f"body {obstacle}" in c for c in r.contacts)


def _seat(env, dz):
    """Move the held block ``dz`` metres up in the hand (top-down grasp: towards the palm) and refresh contacts."""
    sc = env.scene.world
    pos, orn = p.getBasePositionAndOrientation(sc.object_id, physicsClientId=sc.client)
    p.resetBasePositionAndOrientation(sc.object_id, np.r_[pos[:2], pos[2] + dz], orn, physicsClientId=sc.client)
    p.performCollisionDetection(physicsClientId=sc.client)
    return {c[3] for c in p.getContactPoints(bodyA=sc.robot_id, bodyB=sc.object_id, physicsClientId=sc.client)}


def test_f7_block_seated_against_the_palm_is_the_grasp_not_a_collision(env):
    """F7: a deep hold seats the block against the palm (link 8) as well as the fingers; the swing must carry it.
    The block is pushed up into the palm by hand, so the hold is the same on every machine (F6)."""
    held(env, "STATION_A")
    links = _seat(env, 0.0)
    for _ in range(20):                                              # up until it touches the palm
        if HAND_LINK in links:
            break
        links = _seat(env, 0.002)
    assert HAND_LINK in links and links <= GRIPPER_LINKS, links
    sc = env.scene.world
    assert carry_contacts(sc.robot_id, sc.object_id, sc.client) == []
    r = do_swing(env, "STATION_B")
    assert r.ok, r.label()


def test_f7_other_contacts_are_still_violations(env):
    """The F7 allowance is the gripper only: the block against the forearm or wrist, or on the floor, is not."""
    held(env, "STATION_A")
    sc = env.scene.world
    for link in (4, 6):                                              # at panda_link5 and panda_link7
        at = p.getLinkState(sc.robot_id, link, physicsClientId=sc.client)[4]
        p.resetBasePositionAndOrientation(sc.object_id, at, [0, 0, 0, 1], physicsClientId=sc.client)
        p.performCollisionDetection(physicsClientId=sc.client)
        arm = [c for c in carry_contacts(sc.robot_id, sc.object_id, sc.client) if c.startswith("robot link")]
        assert arm and all(int(c.split()[2]) not in GRIPPER_LINKS for c in arm), arm
    p.resetBasePositionAndOrientation(sc.object_id, [0.5, 0.5, 0.019], [0, 0, 0, 1], physicsClientId=sc.client)
    p.performCollisionDetection(physicsClientId=sc.client)
    assert any(c.startswith("block - body") for c in carry_contacts(sc.robot_id, sc.object_id, sc.client))


def test_target_past_the_joint_limit_is_refused_before_rotating(env):
    held(env, "STATION_A")
    r = do_swing(env, "STATION_B", limit=100, margin=0)              # B at 130 deg is past a 100 deg limit
    assert not r.ok and r.stage is Stage.LIMIT and r.phase == "rotate" and env.station == "STATION_A"


def test_speed_over_the_limit_stops_the_rotation(env):
    held(env, "STATION_A")
    r = do_swing(env, "STATION_B", limits=replace(SW, profile_fraction=1.5))     # 67.5 deg/s: injected
    assert not r.ok and r.stage is Stage.TRANSIT and r.reason.startswith("speed")


def test_acceleration_over_the_limit_stops_the_rotation(env):
    sc = env.scene.world
    held(env, "STATION_A")
    q, _ = read_joints(sc)
    dt = env.cfg.sim.time_step * env.cfg.sim.control_substeps
    target = q[0] + math.radians(20)
    fast = turn_profile(q[0], target, math.radians(40), dt)           # no acceleration bound: about 120 deg/s^2
    breach = rotate_joint1(sc, q, target, fast, settle_ticks=24, arrive_deg=0.1, max_speed_deg_s=45,
                           max_acc_deg_s2=90, q_max=math.radians(158), drift_max_deg=0.5, check=lambda: None,
                           stats=Joint1Stats(), speed_stage=Stage.TRANSIT)
    assert breach is not None and breach[0] is Stage.TRANSIT and breach[1].startswith("acceleration")


def test_hand_over_outside_the_trained_start_is_refused(env):
    held(env, "STATION_A")
    low = replace(SW, handover_height=0.04)                          # below the trained 0.05-0.15
    r = do_swing(env, "STATION_D", limits=low)
    assert not r.ok and r.stage is Stage.TRANSIT and r.phase == "handover" and r.reason.startswith("hand-over")


def test_rebase_refuses_a_target_zone(cfg):
    e = StationPickPlaceEnv(cfg, station="STATION_A", obs_source="ground_truth")
    try:
        e.reset(seed=SEED, options={"target_zone": "STATION_A"})
        with pytest.raises(ValueError, match="target zone"):
            e.rebase("STATION_B")
    finally:
        e.close()


def test_block_in_hand_follows_the_hand(env):
    held(env, "STATION_A")
    before = block_in_hand(env.scene.world)
    env.controller.move_linear(np.r_[env.controller.ee_position()[:2], 0.2], env.wrist_yaw)
    assert np.linalg.norm(block_in_hand(env.scene.world) - before) < 0.003
