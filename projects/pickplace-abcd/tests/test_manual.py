"""Manual control (web demo): a person drives the arm between typed commands, inside the safety limits.

One shared simulation (module fixture): each test starts from a fresh world with ``DemoSim.new_block``.
Seeds 13100-13199 (tuning range).
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from pickplace_abcd.data.takeover import SafetyLimits
from pickplace_abcd.frames import to_station
from pickplace_abcd.manual import ManualControl, ManualError
from pickplace_abcd.motion import read_joints


@pytest.fixture(scope="module")
def sim():
    from pickplace_abcd.web.sim import DemoSim

    events: list[tuple[str, dict]] = []
    s = DemoSim(lambda k, p: events.append((k, p)), planner_url=None, pace=False, seed=1)
    s.events = events
    yield s
    s.close()


def fresh(sim, station: str, seed: int, **kw) -> ManualControl:
    sim.new_block(station, seed=seed)
    return ManualControl(sim.env, sim.executor, **kw)


def drive_to(m: ManualControl, goal, tol: float = 0.004, max_ticks: int = 600) -> bool:
    for _ in range(max_ticks):
        held = m.controls_toward(goal, tol)
        if not held:
            return True
        m.state.speed = 2 if np.linalg.norm(np.asarray(goal) - m.env.controller.ee_position()) > 0.05 else 0
        m.tick(held)
    return False


def block(m: ManualControl) -> np.ndarray:
    return to_station(m.env.scene.world.object_state().position, m.env.theta)


def grasp_and_lift(m: ManualControl) -> None:
    b = block(m)
    assert drive_to(m, np.r_[b[:2], 0.12]) and drive_to(m, b)
    m.tick(events=[("toggle_gripper", None)])
    for _ in range(20):
        m.tick()
    assert drive_to(m, np.r_[b[:2], 0.15])
    assert m.status().holding and m.status().lifted


def test_start_faces_the_blocks_station_with_the_hand_above_its_box(sim):
    m = fresh(sim, "STATION_C", 13100)
    st = m.start()
    assert st.station == "STATION_C" and sim.executor.facing == "STATION_C"
    assert not st.gripper_closed and not st.holding and st.wrist_deg == 0.0
    assert abs(st.hand[2] - 0.22) < 0.01 and abs(st.hand[1]) < 0.01
    with pytest.raises(RuntimeError):
        m.start()


@pytest.mark.parametrize("station", ["STATION_A", "STATION_B"])
def test_forward_moves_into_the_screen_at_every_station(sim, station):
    """The page's camera looks along world -x: "forward" moves the hand along world -x, "left" along world -y."""
    from pickplace_abcd.frames import to_world

    m = fresh(sim, station, 13101)
    m.start()
    for control, axis, sign in (("forward", 0, -1), ("left", 1, -1)):
        w0 = to_world(m.env.controller.ee_position(), m.env.theta)
        for _ in range(4):
            m.tick({control})
        d = to_world(m.env.controller.ee_position(), m.env.theta) - w0
        assert sign * d[axis] > 0.01 and abs(d[1 - axis]) < 0.5 * abs(d[axis]), (control, d)


def test_every_tick_stays_inside_the_speed_and_workspace_limits_however_it_is_pushed(sim):
    m = fresh(sim, "STATION_D", 13102)
    m.start()
    lo, hi = m.filter.lo, m.filter.hi
    m.tick(events=[("speed", 2)])
    for held in ({"forward", "left", "down"}, {"back", "right", "up"}, {"down"}, {"forward", "up", "twist_left"}):
        for _ in range(80):
            st = m.tick(held)
            assert m.max_step_m <= m.limits.max_step_m + 1e-9
            hand = np.asarray(st.hand)
            assert np.all(hand >= lo - 0.02) and np.all(hand <= hi + 0.02), hand    # tracking error only
    assert m.filter.workspace_clamps > 0 and m.filter.speed_clamps > 0
    assert abs(m.yaw) <= math.radians(90) + 1e-9
    f = m.finish()
    assert f.ok and f.block_at == "STATION_D" and f.rehome_ok


def test_bad_controls_and_events_are_refused(sim):
    m = fresh(sim, "STATION_A", 13103)
    with pytest.raises(RuntimeError):
        m.tick({"up"})                                     # not started
    m.start()
    with pytest.raises(ValueError):
        m.tick({"jump"})
    with pytest.raises(ValueError):
        m.tick(events=[("speed", 3)])
    with pytest.raises(ValueError):
        m.tick(events=[("reset", None)])
    assert m.finish().ok


def test_pick_carry_place_by_hand_then_a_typed_command_runs_from_that_world(sim):
    m = fresh(sim, "STATION_C", 13104)
    m.start()
    grasp_and_lift(m)
    moved, msg = m.go_to("STATION_B")
    assert moved and sim.env.station == "STATION_B" and sim.executor.facing == "STATION_B", msg
    for _ in range(10):
        m.tick({"down"})
    m.tick(events=[("toggle_gripper", None)])
    for _ in range(20):
        m.tick()
    f = m.finish()
    assert f.ok and f.block_at == "STATION_B" and f.stats["station_changes"] == 1
    r = sim.run("move the block to station A", seed=13105)
    assert r["outcome"] == "success" and r["found_at"] == "STATION_B" and r["block_at"] == "STATION_A", r


def test_station_changes_are_refused_unless_safe(sim):
    m = fresh(sim, "STATION_A", 13106)
    m.start()
    assert m.go_to("STATION_A") == (False, "the arm already faces A")
    assert m.go_to("STATION_E")[0] is False
    b = block(m)
    assert drive_to(m, np.r_[b[:2], 0.12]) and drive_to(m, b)
    m.tick(events=[("toggle_gripper", None)])
    for _ in range(20):
        m.tick()
    assert m.status().holding and not m.status().lifted
    moved, msg = m.go_to("STATION_D")
    assert not moved and "lift" in msg and sim.env.station == "STATION_A"
    # Holding: the hand-back is refused (manual control stays on) unless forced.
    f = m.finish()
    assert not f.ok and m.active and "put the block down" in f.reason
    f = m.finish(force=True)
    assert f.forced and f.rehome_ok and not m.active and not any(sim.env.scene.world.finger_contacts())
    assert f.ok and f.block_at == "STATION_A"


def test_an_empty_hand_turns_to_another_station_through_the_gated_turn(sim):
    m = fresh(sim, "STATION_B", 13107)
    m.start()
    moved, msg = m.go_to("STATION_D")
    assert moved and msg == "turned to D" and sim.env.station == "STATION_D" and sim.executor.facing == "STATION_D"
    assert abs(m.status().hand[2] - 0.22) < 0.01
    f = m.finish()
    assert f.ok and f.block_at == "STATION_B"                 # the block stayed where it was
    r = sim.run("move the block to station C", seed=13108)
    assert r["outcome"] == "success" and r["block_at"] == "STATION_C", r


def test_joint1_reaching_its_margin_holds_the_arm_and_ends_manual_control(sim):
    """A tight joint-1 limit (the arm's own is never reached inside a station's box) shows the stop path."""
    limits = SafetyLimits.from_env(sim.env, joint1_max_deg=47.0)
    m = fresh(sim, "STATION_A", 13109, limits=limits, joint1_guard_deg=None)   # A is at +45 degrees; no guard
    m.start()
    m.tick(events=[("speed", 2)])
    with pytest.raises(ManualError) as stop:              # station-frame +y turns joint 1 further positive
        for _ in range(200):
            m.tick(m.controls_toward((0.5, 0.30, 0.22)))
    assert stop.value.stage == "limit" and not m.active


@pytest.mark.parametrize("station, corner", [("STATION_B", (0.30, 0.30, 0.10)), ("STATION_C", (0.30, -0.30, 0.10))])
def test_the_joint1_guard_slides_along_the_limit_instead_of_stopping(sim, station, corner):
    """Pushed into the far corner (towards the joint-1 limit) at full speed: the guard holds joint 1 inside its
    margin and manual control carries on."""
    m = fresh(sim, station, 13110)
    m.start()
    m.tick(events=[("speed", 2)])
    for _ in range(300):
        m.tick(m.controls_toward(corner))
    assert m.active and m.joint1_guards > 0
    assert m.min_joint1_margin_deg >= 0.5 * m.joint1_guard_deg, m.min_joint1_margin_deg
    assert m.finish().ok


def test_the_let_go_assist_frees_a_block_hanging_on_a_finger(sim, monkeypatch):
    """F10 in manual control: the block hangs on finger 9 when the person opens (a finger-block constraint, as F10's
    regression test injects it, released by the re-close); the assist closes, sets it down on the table, opens."""
    import pybullet as p
    from pickplace.sim import FINGER_JOINTS

    m = fresh(sim, "STATION_D", 13111)
    m.start()
    grasp_and_lift(m)
    w, ctl = sim.env.scene.world, sim.env.controller
    snag = [p.createConstraint(w.robot_id, FINGER_JOINTS[0], w.object_id, -1, p.JOINT_POINT2POINT, [0, 0, 0],
                               [0, 0, 0], [0, 0, 0], physicsClientId=w.client)]
    real = ctl.actuate_gripper

    def actuate(closed, *a, **k):
        if closed and snag:
            p.removeConstraint(snag.pop(), physicsClientId=w.client)
        return real(closed, *a, **k)

    monkeypatch.setattr(ctl, "actuate_gripper", actuate)
    m.tick(events=[("toggle_gripper", None)])
    for _ in range(10):
        assert m.tick().assist is None
    st = m.tick()
    assert st.assist is not None and st.assist.startswith("let-go assist"), st.assist
    assert m.let_go_assists == 1 and not snag and not any(w.finger_contacts())
    assert m.max_step_m <= m.limits.max_step_m + 1e-9
    assert float(w.object_state().position[2]) < 0.03                 # on the table, not dropped from the air
    monkeypatch.undo()
    f = m.finish()
    assert f.ok and f.block_at == "STATION_D"


def test_hand_back_resets_a_block_left_outside_the_pick_area(sim):
    """Rehearsal finding (tuning seeds 20086 and others): a block dropped beside the box is still seen "at" its station,
    but no command can start from there. The hand-back judges it with the station's camera and resets the world."""
    import pybullet as p

    from pickplace_abcd.frames import to_world

    m = fresh(sim, "STATION_B", 13112)
    m.start()
    w = sim.env.scene.world
    pos = to_world(np.array([0.57, -0.34, sim.cfg.object.size / 2]), sim.env.theta)
    p.resetBasePositionAndOrientation(w.object_id, pos.tolist(), [0, 0, 0, 1], physicsClientId=w.client)
    f = m.finish()
    assert not f.ok and f.rehome_ok and "outside station B's pick area" in f.reason


def test_an_empty_hand_turn_squares_the_wrist_and_a_twisted_carry_is_refused(sim):
    """Rehearsal finding (tuning seed 20106): a turn to B with the wrist left at +90 degrees put joint 1 past its
    margin before the guard saw a tick. The wrist is squared on every empty-hand turn; a carry needs |yaw| <= 45."""
    m = fresh(sim, "STATION_C", 13113)
    m.start()
    m.tick(events=[("speed", 2)])
    for _ in range(80):                                  # the joint-speed limit paces the wrist (about 45 deg/s)
        m.tick({"twist_left"})
    assert math.degrees(m.yaw) > 80
    assert m.go_to("STATION_B")[0] and m.yaw == 0.0
    assert m.min_joint1_margin_deg > 10 and m.active
    assert m.go_to("STATION_C")[0]                       # back to the block
    grasp_and_lift(m)
    m.tick(events=[("speed", 2)])
    for _ in range(40):
        m.tick({"twist_right"})
    assert math.degrees(m.yaw) < -45
    moved, msg = m.go_to("STATION_A")
    assert not moved and "wrist" in msg and sim.env.station == "STATION_C"
    assert m.finish(force=True).rehome_ok


def test_a_target_that_needs_a_joint_jump_is_not_commanded(sim, monkeypatch):
    """A 1 cm step near a singular pose can ask the IK for a 30-degree joint jump: no candidate passes, the arm holds."""
    m = fresh(sim, "STATION_A", 13114)
    m.start()
    real = m._solve

    def jumpy(t, y):
        q, err = real(t, y)
        return q + np.r_[0, 0, 0, 30.0, 0, 0, 0], err

    monkeypatch.setattr(m, "_solve", jumpy)
    q0 = np.degrees(read_joints(sim.env.scene.world)[0])
    for _ in range(5):
        m.tick({"forward"})
    assert m.joint_step_holds == 5
    assert float(np.max(np.abs(np.degrees(read_joints(sim.env.scene.world)[0]) - q0))) < 1.0
    monkeypatch.undo()
    assert m.finish().ok


def test_turning_the_wrist_at_the_far_low_corner_keeps_the_hand_still(sim):
    """Rehearsal finding (tuning seed 20005 and 98 others): one IK solve lands 11.5 mm off for a 3.75 degree wrist
    turn, and re-aiming each tick at where the hand ended up added that up: a wrist turn alone at A's far low corner
    dragged the hand 15 mm per tick, 15-27 mm outside the box. Now the setpoint is held and the joints are solved
    until they land within 0.5 mm of it."""
    m = fresh(sim, "STATION_A", 13115)
    m.start()
    assert drive_to(m, (0.65, -0.14, 0.02))
    for _ in range(10):                                  # let the hand settle on its setpoint
        m.tick()
    here = sim.env.controller.ee_position()
    lo, hi = m.filter.lo, m.filter.hi
    m.tick(events=[("speed", 2)])
    worst = outside = 0.0
    turned = []
    for name in ("twist_right", "twist_left"):
        for _ in range(60):
            m.tick({name})
            turned.append(math.degrees(m.yaw))
            ee = sim.env.controller.ee_position()
            worst = max(worst, float(np.linalg.norm(ee - here)))
            outside = max(outside, float(np.max(np.r_[lo - ee, ee - hi, 0.0])))
    assert min(turned) <= -89 and max(turned) >= 0     # the wrist did turn, both ways
    assert worst < 0.003, f"the hand moved {worst * 1000:.1f} mm while only the wrist turned"
    assert outside <= 0.001
    assert m.finish().ok
