"""reseat (Phase 5, failure F9): the transport grasp turns any hold into a centred one before the swing, and refuses
with its label when it cannot.

The holds that failed the swing came from the learned pick and do not replay the same way on every machine (F6).
So the bad hold is injected: the block is picked with the scripted pick, then slid along the finger pads by hand,
the same way everywhere."""

import math

import numpy as np
import pybullet as p
import pytest
from pickplace.config import load_config
from pickplace.pipeline import Outcome, PickResult

from pickplace_abcd.env import StationPickPlaceEnv
from pickplace_abcd.failures import Stage
from pickplace_abcd.frames import quat_to_world, to_world
from pickplace_abcd.motion import block_in_hand, swing
from pickplace_abcd.reseat import RESEAT_TRIES, _push_over, reseat
from pickplace_abcd.stations import load_layout

LAYOUT = load_layout()
SEED = 10011


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def env(cfg):
    e = StationPickPlaceEnv(cfg, station="STATION_C", obs_source="perception")
    yield e
    e.close()


def held_off_centre(env, slide=0.015):
    """Pick with the scripted pick, then slide the block ``slide`` m along the pads (hand x): an off-centre hold."""
    env.set_station("STATION_C")
    env.reset(seed=SEED)
    assert env._picker.pick().success
    env._gripper_closed = True
    env.controller.set_gripper(closed=True)
    sc = env.scene.world
    ee = p.getLinkState(sc.robot_id, 11, computeForwardKinematics=True, physicsClientId=sc.client)
    rot = np.array(p.getMatrixFromQuaternion(ee[5])).reshape(3, 3)
    pos, orn = p.getBasePositionAndOrientation(sc.object_id, physicsClientId=sc.client)
    p.resetBasePositionAndOrientation(sc.object_id, np.asarray(pos) + rot @ np.array([slide, 0.0, 0.0]), orn,
                                      physicsClientId=sc.client)
    for _ in range(10):
        sc.step(env.cfg.sim.control_substeps)
    assert sc.is_grasped()
    return env


def test_f9_off_centre_hold_is_reseated_centred_and_carried(env, cfg):
    held_off_centre(env)
    sc = env.scene.world
    assert abs(block_in_hand(sc)[0]) > 0.010                         # the injected hold: >1 cm off the centre line
    r = reseat(env)
    assert r.ok and not r.retries and r.stage is None, r
    off = block_in_hand(sc)
    assert np.linalg.norm(off[:2]) < 0.006 and abs(off[2]) < 0.006, off          # centred, shallow
    assert 0.975 * cfg.object.size <= r.width <= 1.3 * cfg.object.size
    assert env.estimator.attached
    assert np.linalg.norm(env.object_estimate - env.scene.object_state().position) < 0.006
    assert abs(env.wrist_yaw - r.yaw) < 1e-9
    s = swing(env, "STATION_D", LAYOUT.swing, LAYOUT.limits.joint1_limit_deg, LAYOUT.limits.margin_deg)
    assert s.ok and s.max_slip_m < 0.003, s.label()


def test_reseat_refuses_a_block_it_cannot_see(env, monkeypatch):
    held_off_centre(env)
    monkeypatch.setattr(env._picker, "perceive", lambda: None)
    r = reseat(env)
    assert not r.ok and r.stage is Stage.PERCEPTION and "not seen" in r.reason


def test_reseat_retries_then_refuses_with_grasp(env, monkeypatch):
    held_off_centre(env)
    calls = []

    def failing_pick():
        calls.append(1)
        return PickResult(Outcome.GRASP_FAILED)

    monkeypatch.setattr(env._picker, "pick", failing_pick)
    r = reseat(env)
    assert not r.ok and r.stage is Stage.GRASP
    assert len(calls) == RESEAT_TRIES + 1 and len(r.retries) == RESEAT_TRIES + 1
    assert r.reason == f"scripted pick: grasp_failed after {RESEAT_TRIES} re-seats"


def test_reseat_pushes_over_a_block_left_on_an_edge(env, cfg):
    """F8 inside the re-seat: a block resting on an edge after the set-down is pushed flat before the pick."""
    env.set_station("STATION_C")
    env.reset(seed=SEED)
    s = cfg.object.size
    xy = to_world(np.array([0.55, 0.0]), env.theta)
    q = quat_to_world(p.getQuaternionFromEuler([math.pi / 4, 0.0, 0.0]), env.theta)
    p.resetBasePositionAndOrientation(env.scene.object_id, [float(xy[0]), float(xy[1]), s / math.sqrt(2)], q,
                                      physicsClientId=env.scene.client)
    env.controller.move_linear(np.array([0.30, 0.0, 0.25]), 0.0)
    det = env._picker.perceive()
    assert det is not None and det.position[2] - s / 2 > s / 2 + 0.006, det
    _push_over(env, det, np.array([0.0, 1.0]), None)
    assert env.scene.object_tilt() < math.radians(5), math.degrees(env.scene.object_tilt())


def test_f11_rotated_block_at_a_back_box_edge_is_reseated_on_the_centre_line(env, cfg, monkeypatch):
    """F11: a block rotated -29 deg at C's box edge (y = -0.205), held with the arm as the release pick left it
    (joint 1 at -157.1 deg, joint 3 at 3 deg: injected). Picked again where it was, the IK (which starts from the
    current joints, D7) ends with joint 1 at about -161 deg, past the swing's limit - margin. The re-seat sets it
    down on the centre line instead: joint 1 comes back well inside, and the swing runs."""
    sc = env.scene.world
    q_pre = np.radians([-157.1, 19.6, 3.0, -134.9, -2.4, 154.3, 61.7])

    def hold_at_the_edge():
        env.set_station("STATION_C")
        env.reset(seed=SEED)
        env.scene.place_object(np.array([0.47, -0.205]), -0.5)
        env.scene.step(20)
        env.controller.move_linear(np.array([0.30, 0.0, 0.25]), 0.0)
        assert env._picker.pick().success
        env._gripper_closed = True
        env.controller.set_gripper(closed=True)
        p.setJointMotorControlArray(sc.robot_id, list(range(7)), p.POSITION_CONTROL, targetPositions=list(q_pre),
                                    forces=[200.0] * 7, physicsClientId=sc.client)
        for _ in range(60):
            sc.step(cfg.sim.control_substeps)
        assert sc.is_grasped()
        env._wrist_yaw = -0.5

    q_max = LAYOUT.limits.joint1_limit_deg - LAYOUT.limits.margin_deg
    hold_at_the_edge()
    r = reseat(env)
    q1 = math.degrees(env.controller.joint_positions()[0])
    assert r.ok and abs(q1) < q_max - 8.0, (r, q1)                      # was 160.8 picked where it was
    pos = env.scene.object_state().position
    assert np.linalg.norm(pos[:2] - np.asarray(LAYOUT.frame.drop_center)) < 0.01, pos
    s = swing(env, "STATION_A", LAYOUT.swing, LAYOUT.limits.joint1_limit_deg, LAYOUT.limits.margin_deg)
    assert s.ok, s.label()

    # The mechanism, so the test cannot pass for another reason: re-seated where it was, joint 1 ends past the margin.
    import pickplace_abcd.reseat as R
    let_go = R._let_go
    monkeypatch.setattr(R, "_let_go", lambda e, sync, xy=None: let_go(e, sync, None))
    hold_at_the_edge()
    assert reseat(env).ok
    assert abs(math.degrees(env.controller.joint_positions()[0])) > q_max
