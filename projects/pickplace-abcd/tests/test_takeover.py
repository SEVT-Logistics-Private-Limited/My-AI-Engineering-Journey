"""Stage 2.3: the takeover switch's safety filter, operator limits, hand-back and the full fault -> takeover loop."""

import math
from types import SimpleNamespace

import numpy as np
import pybullet as p
import pytest

pytest.importorskip("pyarrow")

from pickplace.kinematics import top_down_orientation
from pickplace.teleop import Command, Event, ScriptedInput

from pickplace_abcd.data.takeover import SafetyFilter, SafetyLimits, TakeoverSwitch, move_block, wrist_yaw
from pickplace_abcd.motion import STILL_DEG_S, read_joints

LIMITS = SafetyLimits(ee_low=(0.30, -0.30, 0.01), ee_high=(0.75, 0.30, 0.35), max_step_m=0.01)


def test_the_filter_never_steps_too_far_and_never_leaves_the_box():
    rng = np.random.default_rng(0)
    f = SafetyFilter(LIMITS)
    lo, hi = np.array(LIMITS.ee_low), np.array(LIMITS.ee_high)
    for _ in range(10_000):
        inside = rng.random() < 0.8
        ee = rng.uniform(lo, hi) if inside else rng.uniform(lo - 0.05, hi + 0.05)
        desired = ee + rng.normal(0, 0.2, 3) * rng.choice([0.01, 1.0, 10.0])
        t = f(ee, desired)
        assert np.linalg.norm(t - ee) <= LIMITS.max_step_m + 1e-12
        if inside:
            assert np.all(t >= lo - 1e-12) and np.all(t <= hi + 1e-12)
        else:                                       # outside: the step never moves further out
            dist = lambda x: np.linalg.norm(x - np.clip(x, lo, hi))
            assert dist(t) <= dist(ee) + 1e-12
    assert f.speed_clamps > 0 and f.workspace_clamps > 0


def test_the_filter_refuses_non_finite_input():
    with pytest.raises(ValueError):
        SafetyFilter(LIMITS)(np.array([0.5, 0, 0.2]), np.array([np.nan, 0, 0]))


def test_wrist_yaw_inverts_top_down_orientation():
    for yaw in np.linspace(-3.1, 3.1, 25):
        assert math.isclose(wrist_yaw(top_down_orientation(yaw)), yaw, abs_tol=1e-9)


@pytest.fixture(scope="module")
def env():
    from pickplace.config import load_config

    from pickplace_abcd.env import StationPickPlaceEnv

    e = StationPickPlaceEnv(load_config(), station="STATION_B")
    yield e
    e.close()


def fresh(env, seed):
    env.set_station("STATION_B")
    env.reset(seed=seed)
    return TakeoverSwitch(env, SimpleNamespace(facing=None))


def wander(n, seed):
    rng = np.random.default_rng(seed)
    moves = ["forward", "back", "left", "right", "up", "down"]
    cmds = [Command(frozenset(rng.choice(moves, int(rng.integers(1, 3)), replace=False)),
                    (Event("speed", 2),) if k == 0 else ()) for k in range(n)]
    return cmds + [Command(events=(Event("autopilot"),))]


def test_hand_back_leaves_the_arm_ready_for_the_turn(env):
    """Regression (takeover trial, seed 34301): ``move_home`` stops within 0.02 rad, but the turn needs joints 2-7
    within 0.5 deg and joint 1 still; ``rehome`` must settle until that holds."""
    sw = fresh(env, 34400)
    rep = sw.operate(ScriptedInput(wander(60, 1)), "grasp")
    assert rep.handed_back and rep.rehome_ok and rep.stopped is None
    assert rep.max_step_m <= LIMITS.max_step_m + 1e-12 and rep.speed_clamps > 0
    assert rep.max_outside_m < 0.01                      # tracking error only
    q, qd = read_joints(env.scene.world)
    home = np.asarray(env.cfg.robot.home_joints)
    assert np.max(np.abs(q[1:] - home[1:])) < math.radians(env.layout.turn.home_tolerance_deg)
    assert abs(qd[0]) < math.radians(STILL_DEG_S)
    assert sw.executor.facing == "STATION_B"
    tr = env.turn_to_station()                          # the executor's next command starts with this check
    assert tr.ok, tr.reason


def test_joint_one_near_its_limit_stops_the_operator_and_holds(env):
    sw = fresh(env, 34401)
    sw.limits = SafetyLimits.from_env(env, joint1_max_deg=10.0)     # station B is at 130 deg: already past it
    rep = sw.operate(ScriptedInput(wander(20, 2)), "transit")
    assert rep.stopped.startswith("limit") and not rep.handed_back and rep.ticks == 1


def test_no_hand_back_with_the_block_in_the_gripper(env, monkeypatch):
    sw = fresh(env, 34402)
    sw.limits = SafetyLimits.from_env(env, max_operator_ticks=5)
    monkeypatch.setattr(type(env.scene.world), "finger_contacts", lambda self: (True, True))
    rep = sw.operate(ScriptedInput(lambda: Command(events=(Event("autopilot"),))), "place")
    assert not rep.handed_back and rep.handback_refused == 5 and "no hand-back" in rep.stopped


def test_move_block_puts_it_inside_the_station_box(env):
    from pickplace_abcd.frames import to_station

    for k, st in enumerate(("STATION_A", "STATION_C")):
        pos = move_block(env, st, 34403 + k)
        local = to_station(pos, env.layout.station(st).theta)
        fr = env.layout.frame
        assert fr.object_x[0] < local[0] < fr.object_x[1] and fr.object_y[0] < local[1] < fr.object_y[1]
        got, _ = p.getBasePositionAndOrientation(env.scene.world.object_id, physicsClientId=env.scene.world.client)
        assert np.allclose(got, pos)


def test_fault_takeover_hand_back_and_success_end_to_end(tmp_path):
    """The takeover gate in miniature: the block jumps when the arm first moves, the robot stops safely, the
    operator drives (filtered) and hands back, the robot finishes; recorded, valid, and it replays exactly."""
    from pickplace_abcd.data.runs import make_rig, replay_episode
    from pickplace_abcd.data.schema import stage_index
    from pickplace_abcd.data.takeover import inject_on_first_motion
    from pickplace_abcd.data.writer import LeRobotWriter, validate

    rig = make_rig()
    try:
        seed, text = 34404, "move the block to station c"
        rig.executor.new_session(seed, "STATION_A")
        rig.recorder.begin(text)
        inj = inject_on_first_motion(rig.recorder, rig.env, "STATION_B", seed)
        out = TakeoverSwitch(rig.env, rig.executor, rig.recorder).run(text, seed, ScriptedInput(wander(40, 3)))
        ep = rig.recorder.end({"seed": seed, "start_station": "STATION_A"})
        assert inj and [a["outcome"] for a in out.attempts] == [out.attempts[0]["outcome"], "success"]
        stop = out.attempts[0]["outcome"]
        assert stop != "success" and out.operator[0]["handed_back"] and out.operator[0]["rehome_ok"]
        iv = np.array([f["is_intervention"] for f in ep.frames])
        assert ep.meta["interventions"] == 1 and iv.sum() > 40
        assert {f["failure_stage"] for f in ep.frames if f["is_intervention"]} == {stage_index(stop)}
        assert sum(f["is_pre_roll"] for f in ep.frames) == 48
        w = LeRobotWriter(tmp_path / "ds")
        w.add(ep)
        root = w.close()
        validate(root)
        rep = replay_episode(root, 0, rig)
        assert rep["ok"], rep
    finally:
        rig.close()
