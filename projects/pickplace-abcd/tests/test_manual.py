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
from pickplace_abcd.manual import (GLIDE_SPEED_DEG_S, TURN_ACC_DEG_S2, TURN_SPEEDS_DEG_S, ManualControl, ManualError,
                                   _brake_speed, _turn_step)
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


# ---------------------------------------------------------------------- the crane turn and the camera
def hold_turn(m: ManualControl, name: str, until, max_ticks: int = 24 * 40) -> list:
    """Hold the turn control until ``until(status)``; returns every status."""
    out = []
    for _ in range(max_ticks):
        st = m.tick({name})
        out.append(st)
        if until(st):
            return out
    raise AssertionError(f"{name} held {max_ticks} ticks without reaching the condition")


def let_go(m: ManualControl, max_ticks: int = 24 * 20) -> list:
    out = []
    for _ in range(max_ticks):
        out.append(m.tick())
        if m.mode == "station":
            return out
    return out


def test_a_held_turn_carries_the_block_from_b_to_c_through_the_front(sim):
    """B to C by hand: grip, lift, hold the turn the long way round (through the front, never through the back),
    let go near C; it glides onto C, works there, and the block is placed and handed back at C."""
    m = fresh(sim, "STATION_B", 13116)
    m.start()
    grasp_and_lift(m)
    m.tick(events=[("speed", 2)])
    statuses = hold_turn(m, "turn_cw", lambda st: st.heading_deg < -125)
    assert statuses[0].mode == "turn" and all(s.holding for s in statuses)
    assert min(abs(s.heading_deg) for s in statuses) < 3                  # it passed the front (0 degrees)
    let_go(m)
    assert m.mode == "station" and sim.env.station == "STATION_C" and sim.executor.facing == "STATION_C"
    assert m.status().holding and m.station_changes == 1 and m.turns == 1
    s = m.stats()
    assert s["turn_peak_speed_deg_s"] <= sim.env.layout.swing.max_speed_deg_s
    assert s["turn_peak_acc_deg_s2"] <= sim.env.layout.swing.max_acc_deg_s2
    assert s["turn_max_slip_mm"] < 1000 * sim.env.layout.swing.max_slip
    hand = m.env.controller.ee_position()                                 # C's frame: still inside the box
    assert np.all(hand >= m.filter.lo - 0.005) and np.all(hand <= m.filter.hi + 0.005), hand
    b = block(m)
    assert drive_to(m, np.r_[b[:2] - (b[:2] - hand[:2]), 0.06])
    m.tick(events=[("toggle_gripper", None)])
    for _ in range(24):
        m.tick()
    f = m.finish()
    assert f.ok and f.block_at == "STATION_C", f


def test_turning_past_the_limit_is_refused_and_it_snaps_back_to_the_last_station(sim):
    m = fresh(sim, "STATION_B", 13117)
    m.start()
    m.tick(events=[("speed", 2)])
    msgs = [s.message for s in hold_turn(m, "turn_ccw", lambda st: st.refused)]
    assert msgs[-1].startswith("That's as far as the arm turns")
    lim = m.limits.joint1_max_deg - m.joint1_guard_deg
    for _ in range(24):                                     # still held: it stays at the guard, said once
        st = m.tick({"turn_ccw"})
        assert st.message is None and math.degrees(abs(read_joints(m.env.scene.world)[0][0])) <= lim + 0.2
    assert m.active and m.min_joint1_margin_deg >= m.joint1_guard_deg - 0.2
    # Braking onto the guard at full speed stays inside the swing's acceleration limit (the last step used to
    # land past the guard and stop at once: 92 deg/s^2).
    assert m.stats()["turn_peak_acc_deg_s2"] <= sim.env.layout.swing.max_acc_deg_s2
    let_go(m)                                              # within 30 degrees of B: back onto B
    assert m.mode == "station" and sim.env.station == "STATION_B" and m.station_changes == 0
    assert m.finish().ok


def test_a_low_hand_rises_before_the_turn_and_unsafe_turns_are_refused(sim, monkeypatch):
    m = fresh(sim, "STATION_A", 13118)
    m.start()
    b = block(m)
    clear = np.r_[b[0], -0.2 if b[1] > 0 else 0.2, 0.06]        # low, well clear of the block
    assert drive_to(m, clear)
    st = m.tick({"turn_ccw"})
    assert st.message == "Rising to turn height" and m.mode == "station"
    zs = [m.tick({"turn_ccw"}) for _ in range(40)]
    assert m.mode == "turn" and all(s.message != "Rising to turn height" for s in zs)    # said once
    assert m.env.controller.ee_position()[2] >= 0.145
    let_go(m)
    assert sim.env.station == "STATION_A"
    grasp_and_lift(m)
    # Holding with the wrist turned past 45 degrees: refused, once per press.
    m.tick(events=[("speed", 2)])
    for _ in range(80):
        m.tick({"twist_left"})
    assert abs(math.degrees(m.yaw)) > 45
    st = m.tick({"turn_cw"})
    assert st.refused and "Square the wrist" in st.message and m.mode == "station"
    assert m.tick({"turn_cw"}).message is None
    # A finger on the block without a grasp (it would be dragged): refused.
    world = sim.env.scene.world
    monkeypatch.setattr(world, "is_grasped", lambda: False)
    monkeypatch.setattr(world, "finger_contacts", lambda: (True, False))
    st = m.tick({"turn_ccw"})
    assert st.refused and "Grip the block" in st.message and m.mode == "station"
    monkeypatch.undo()
    m.finish(force=True)


@pytest.mark.parametrize("fault", ["slip", "contact", "empty_contact", "dropped"])
def test_a_slip_or_collision_during_the_turn_stops_with_the_transit_label(sim, monkeypatch, fault):
    import pickplace_abcd.manual as manual_mod

    m = fresh(sim, "STATION_D", 13119)
    m.start()
    if fault != "empty_contact":
        grasp_and_lift(m)
    hold_turn(m, "turn_ccw", lambda st: m._turn is not None and m._turn.settling < 0 and abs(m._turn.v) > 0)
    if fault == "slip":
        real = manual_mod.block_in_hand
        monkeypatch.setattr(manual_mod, "block_in_hand", lambda scene: real(scene) + np.r_[0.02, 0, 0])
    elif fault == "contact":
        monkeypatch.setattr(manual_mod, "carry_contacts", lambda *a: ["robot link 4 - body 9 link -1"])
    elif fault == "empty_contact":
        monkeypatch.setattr(manual_mod, "arm_contacts", lambda *a: ["robot link 4 - body 9 link -1"])
    else:
        monkeypatch.setattr(m.env.scene.world, "is_grasped", lambda: False)
    with pytest.raises(ManualError) as stop:
        for _ in range(5):
            m.tick({"turn_ccw"})
    assert stop.value.stage == "transit" and not m.active
    assert {"slip": "slip", "contact": "contact", "empty_contact": "contact", "dropped": "dropped"}[fault] in \
        stop.value.reason


GLIDE_MAX_TICKS = 24 * 5            # let go of a turn: back on a station within 5 s (the gate's rule, F24)


def arrive(m: ManualControl, held=frozenset()) -> int:
    """Ticks (holding ``held``, no turn key) until the arm is back on a station; fails past GLIDE_MAX_TICKS."""
    for k in range(1, GLIDE_MAX_TICKS + 1):
        m.tick(held)
        if m.mode == "station":
            return k
    raise AssertionError(f"still turning {GLIDE_MAX_TICKS} ticks after the turn key was let go: the hand keys are dead")


def hand_works(m: ManualControl) -> None:
    """Every hand control acts: move, up, wrist, gripper (the controls the video showed dead, F24)."""
    before = m.env.controller.ee_position().copy()
    for _ in range(12):
        m.tick({"back", "up"})
    assert np.linalg.norm(m.env.controller.ee_position() - before) > 0.01, "the hand did not move"
    yaw = m.yaw
    for _ in range(12):
        m.tick({"twist_left" if yaw < 0 else "twist_right"})
    assert abs(m.yaw - yaw) > math.radians(2), "the wrist did not turn"
    closed = m.state.gripper_closed
    st = m.tick(events=[("toggle_gripper", None)])
    assert m.state.gripper_closed != closed and not st.refused, st


def test_let_go_in_front_between_a_and_d_glides_onto_a_station_and_every_control_works(sim):
    """F24, the user's video: let go of the turn at 3 degrees (in front, 42 from A and 48 from D). It used to stay
    there, in turn mode, where only J / L and Go to worked: W A S D Q E Z X and Space lit their keys and did
    nothing for 40 s. Now it glides onto the nearest station and every control works."""
    m = fresh(sim, "STATION_D", 13126)
    m.start()
    m.tick(events=[("speed", 0)])                                     # slow, so it lets go near 3 degrees
    hold_turn(m, "turn_ccw", lambda st: st.heading_deg >= 3)
    assert m.mode == "turn"
    k = arrive(m)
    assert m.mode == "station" and sim.env.station in ("STATION_A", "STATION_D"), sim.env.station
    assert k <= GLIDE_MAX_TICKS and m.turn_glides == 1
    hand_works(m)
    s = m.stats()
    assert s["turn_peak_acc_deg_s2"] <= sim.env.layout.swing.max_acc_deg_s2
    m.tick(events=[("toggle_gripper", None)]) if m.state.gripper_closed else None
    for _ in range(12):
        m.tick()
    assert m.finish().ok


@pytest.mark.parametrize("speed", [0, 2])
def test_letting_go_anywhere_in_the_turn_range_comes_back_to_a_station_within_5_s(sim, speed):
    """F24, every heading: let go of the turn every 15 degrees across the whole range, both ways, at the slowest
    and the fastest speed; each time it is on a station within 5 s, inside the acceleration limit."""
    m = fresh(sim, "STATION_A", 13127 + speed)
    m.start()
    m.tick(events=[("speed", speed)])
    h0, lets = m.status().heading_deg, 0
    for name, sign in (("turn_ccw", 1), ("turn_cw", -1)):
        for step in range(1, 25):                                   # let go 15, 30, 45 ... degrees from A
            goal = h0 + sign * 15 * step
            if sign * (m.status().heading_deg - goal) >= 0:             # it glided past this heading already
                continue
            out = hold_turn(m, name, lambda st: st.refused or (st.mode == "turn" and sign * (st.heading_deg - goal) >= 0))
            arrive(m)
            lets += 1
            assert m.mode == "station"
            if out[-1].refused:                                         # reached the guard: this way is done
                break
        else:
            raise AssertionError(f"{name} never reached joint 1's guard")
    assert lets >= 10 and m.turn_glides == lets, (lets, m.turn_glides)
    assert m.stats()["turn_peak_acc_deg_s2"] <= sim.env.layout.swing.max_acc_deg_s2
    hand_works(m)
    m.tick(events=[("toggle_gripper", None)]) if m.state.gripper_closed else None
    for _ in range(12):
        m.tick()
    assert m.finish().ok


def test_a_hand_key_while_gliding_is_said_once_and_acts_on_arrival(sim):
    """Never silent: a hand key held while the arm glides says why once; the gripper waits with a refusal; the
    held key moves the hand as soon as the arm is on the station; Go to redirects the glide; Done mid-turn glides
    onto a station first, then hands back."""
    m = fresh(sim, "STATION_A", 13129)
    m.start()
    m.tick(events=[("speed", 2)])
    hold_turn(m, "turn_ccw", lambda st: st.heading_deg > 88)            # half-way to B
    msgs = []
    st = m.tick({"forward"})
    msgs.append(st.message)
    assert m.mode == "turn" and st.goal in ("STATION_A", "STATION_B")
    for _ in range(6):
        msgs.append(m.tick({"forward"}).message)
    said = [x for x in msgs if x and "hand moves when it gets there" in x]
    assert len(said) == 1, msgs
    st = m.tick(events=[("toggle_gripper", None)])
    assert st.refused and "then use the gripper" in st.message and not m.state.gripper_closed
    before = None
    for _ in range(GLIDE_MAX_TICKS):
        m.tick({"forward"})
        if m.mode == "station" and before is None:
            before = m.env.controller.ee_position().copy()
            break
    assert before is not None
    for _ in range(10):
        m.tick({"forward"})
    assert np.linalg.norm(m.env.controller.ee_position() - before) > 0.01      # the held key acted on arrival
    here = sim.env.station
    hold_turn(m, "turn_cw" if here == "STATION_B" else "turn_ccw", lambda st: st.mode == "turn" and abs(
        st.heading_deg - 87.5) < 4)                                     # half-way between A and B again
    other = "STATION_A" if here == "STATION_B" else "STATION_B"
    moved, msg = m.go_to(other)
    assert moved, msg
    arrive(m)
    assert sim.env.station == other
    hold_turn(m, "turn_cw", lambda st: st.mode == "turn" and st.heading_deg < 20)
    f = m.finish()                                                     # Done mid-turn: glides first, not refused
    assert f.ok and f.rehome_ok and f.block_at == "STATION_A", f


@pytest.mark.parametrize("station", ["STATION_A", "STATION_B", "STATION_C", "STATION_D"])
def test_forward_moves_into_the_screen_from_eight_camera_angles(sim, station):
    """The page sends its camera's forward heading: "forward" moves the hand that way on the floor, "right" to its
    right, from any camera angle at any station."""
    from pickplace_abcd.frames import to_world

    m = fresh(sim, station, 13121)
    m.start()
    m.tick(events=[("speed", 2)])
    for k in range(8):
        view = math.remainder(k * math.pi / 4 + 0.3, math.tau)
        for control, heading in (("forward", view), ("right", view - math.pi / 2)):
            w0 = to_world(m.env.controller.ee_position(), m.env.theta)
            for _ in range(4):
                m.tick({control}, view=view)
            d = (to_world(m.env.controller.ee_position(), m.env.theta) - w0)[:2]
            want = np.r_[math.cos(heading), math.sin(heading)]
            assert float(d @ want) > 0.02 and float(d @ want) > 0.9 * float(np.linalg.norm(d)), (k, control, d)
            for _ in range(4):                                             # and back, to stay inside the box
                m.tick({"back" if control == "forward" else "left"}, view=view)
    assert m.finish().ok


def test_bad_view_values_are_refused(sim):
    m = fresh(sim, "STATION_C", 13122)
    m.start()
    for bad in ("north", True, float("nan"), float("inf"), [1.0]):
        with pytest.raises(ValueError):
            m.tick({"up"}, view=bad)
    m.tick(view=7.0)
    assert abs(m.view - (7.0 - math.tau)) < 1e-12                    # wrapped to +-pi
    assert m.finish().ok


def test_an_empty_turn_with_the_gripper_closed_on_nothing_is_not_a_collision(sim):
    """Fingers closed on nothing touch each other: the gripper's own contact, not a collision (it stopped turns
    in the gate's rehearsal); any other contact still stops the turn (the fault test above)."""
    m = fresh(sim, "STATION_D", 13123)
    m.start()
    m.tick(events=[("toggle_gripper", None)])
    for _ in range(24):
        m.tick()
    assert m.state.gripper_closed and not m.status().touching
    m.tick(events=[("speed", 2)])
    hold_turn(m, "turn_ccw", lambda st: st.heading_deg > 40)
    let_go(m)
    assert m.active and sim.env.station == "STATION_A" and m.station_changes == 1
    assert m.finish().ok


def _turn_profile(rng: np.random.Generator, ticks: int, lim: float, stations: list[float]) -> list[float]:
    """Joint-1 commands from ``_turn_step`` under random presses, let-gos and speed changes, as ``_turn_tick``
    drives it (held: its speed; let go: glide onto the station nearest where it would stop; capped at the guard)."""
    acc, dt = math.radians(TURN_ACC_DEG_S2), 1 / 24
    q, v, d, speed, goal = float(rng.uniform(-lim, lim)), 0.0, 0, 2, None
    out = [q]
    for _ in range(ticks):
        if rng.random() < 0.08:
            d = int(rng.choice([-1, 0, 0, 1]))
        if rng.random() < 0.02:
            speed = int(rng.integers(0, 3))
        vmax = math.radians(TURN_SPEEDS_DEG_S[speed])
        if d:
            goal, v_des = None, d * vmax
        else:
            if goal is None:
                stop = q + math.copysign(v * v / (2 * acc), v)
                goal = min((x for x in stations if abs(x) <= lim), key=lambda x: abs(x - stop))
            v_des = math.copysign(min(math.radians(GLIDE_SPEED_DEG_S), _brake_speed(abs(goal - q), acc, dt)),
                                  goal - q)
        cap = _brake_speed(lim - q if v_des > 0 else lim + q, acc, dt)
        if abs(v_des) > cap:
            v_des = math.copysign(cap, v_des)
        q2, v2 = _turn_step(q, v, v_des, goal, lim, acc, dt)
        assert v2 == pytest.approx((q2 - q) / dt, abs=1e-9)      # the speed kept is the step's own
        q, v = q2, v2
        out.append(q)
    return out


def test_the_turn_command_never_changes_speed_faster_than_its_limit_and_stops_on_the_guard():
    """F19, F21: every commanded step's speed is within 60 deg/s^2 of the last, through presses, let-gos onto a
    station (and a press the tick after), speed changes and braking onto the guard; never past the guard."""
    lim, acc = math.radians(156.0), math.radians(TURN_ACC_DEG_S2)
    stations = [math.radians(a) for a in (45.0, 130.0, -130.0, -45.0)]
    rng = np.random.default_rng(13124)
    worst = 0.0
    for _ in range(300):
        q = np.asarray(_turn_profile(rng, 600, lim, stations))
        s = np.diff(q) * 24
        worst = max(worst, float(np.max(np.abs(np.diff(s))) * 24))
        assert np.max(np.abs(q)) <= lim + 1e-12
    assert worst <= acc * (1 + 1e-9), f"{math.degrees(worst):.2f} deg/s^2"


def test_the_brake_speed_is_exact_for_whole_ticks():
    """Slowing by acc*dt a tick from the brake speed stops within the room, and any faster does not (F21: the
    smooth formula allowed up to 12% too much speed between whole multiples of acc*dt)."""
    acc, dt = math.radians(TURN_ACC_DEG_S2), 1 / 24

    def stop_distance(v):
        d = 0.0
        while v > 1e-15:
            d += v * dt
            v -= acc * dt
        return d

    for room in np.linspace(0.0, math.radians(20), 401):
        v = _brake_speed(float(room), acc, dt)
        assert stop_distance(v) <= room + 1e-12
        assert stop_distance(v + 1e-6) > room


def test_a_press_right_after_the_turn_lands_on_a_station_stays_inside_the_limits(sim):
    """F21, gate seed 56588: let go near C, it glides onto C, and the operator presses the other way the very
    tick the command lands (before the arm is still): the reverse starts from the speed of the last step."""
    m = fresh(sim, "STATION_D", 13124)
    m.start()
    m.tick(events=[("speed", 1)])
    hold_turn(m, "turn_cw", lambda st: st.heading_deg < -115)                # 15 degrees short of C
    goal = None
    for _ in range(24 * 10):                                    # let go: it glides; stop the tick it lands
        m.tick()
        t = m._turn
        if t is None:
            break
        if t.goal is not None and t.q1 == m._station_q1(t.goal):
            goal = t.goal
            break
    assert goal is not None, "the glide did not land on a station before the arm came to rest"
    for _ in range(12):                                         # the other way at once, then let go again
        m.tick({"turn_ccw"})
    let_go(m)
    s = m.stats()
    assert s["turn_peak_acc_deg_s2"] <= sim.env.layout.swing.max_acc_deg_s2, s
    assert m.active and m.mode == "station"
    assert m.finish().ok


def _gate():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import manual_gate

    return manual_gate


def test_the_gate_operator_sets_the_block_down_inside_the_pick_area_before_letting_go(sim):
    """F22, F23 (the gate's operator, not the robot). Gate seed 56512: at the slow speed the competent operator let
    go with the block 10 cm up; it bounced out of the pick area. 58187: it put a block gripped 0.1 mm inside the
    pick area's edge back where it gripped it, and it came to rest 0.8 mm outside. ``set_down`` brings it 2 cm
    inside the pick area and lowers it until it rests, at any speed. Here: gripped, then held over the edge."""
    from pickplace.task import spawn_region

    g = _gate()
    sim.new_block("STATION_C", seed=13125)
    assert sim.drive_start()
    s = g.Session(sim, 13125)
    b = s.block()
    assert s.toward(np.r_[b[:2], 0.12]) and s.toward(b)
    assert s.event("toggle_gripper") and s.ticks(20)
    area = spawn_region(sim.env.cfg)
    assert s.toward(np.r_[area.low[0] + 0.002, b[1], 0.15]) and s.m.status().holding    # over the near edge
    assert s.event("speed", 0)
    assert s.set_down(float(b[2]))
    assert s.m.frame_hand()[2] <= b[2] + 0.01                 # let go within 1 cm of the height it rests at
    assert s.ticks(20) and s.ticks(10, {"up"})
    xy = s.block()[:2]
    assert np.all(xy >= area.low + 0.015) and np.all(xy <= area.high - 0.015), xy
    assert sim.drive_stop()
    assert s._last_manual().get("block_at") == "STATION_C"


def test_the_gate_lists_every_failed_session_with_the_tests_it_failed():
    """F23: the gate's failure list left out a world failure (only crashes, stops, commands and events were
    listed), so the failing seed was not printed."""
    g = _gate()
    ok = {"kind": "competent", "target": "STATION_A", "max_step_mm": 10.0, "max_outside_mm": 0.0,
          "min_joint1_margin_deg": 20.0, "max_wrist_deg": 0.0, "stopped": None, "refusals": [], "unexpected": [],
          "end": {"block_at": "STATION_A", "reset": None}, "command_result": {"outcome": "success"},
          "events_ok": True}
    world = {**ok, "seed": 2, "end": {"block_at": None, "reset": "the block is outside station A's pick area"}}
    fast = {**ok, "seed": 3, "turn_peak_acc_deg_s2": 99.1}
    recs = [{**ok, "seed": 1}, world, fast]
    v = g.verdict(recs)
    assert v["tests"]["world"] == "2/3" and v["tests"]["safety"] == "2/3" and not v["passed"]
    assert [(f["seed"], f["failed"]) for f in g.failures(recs)] == [(2, ["world"]), (3, ["safety"])]


def test_the_gate_bounds_a_let_go_glide_and_a_go_to_mid_turn_separately():
    """F24's gate rule: a let-go must be back on a station within 5 s; a Go to pressed mid-turn is a journey the
    operator asked for (up to 312 degrees round) and gets 12 s. The rule's first version timed both against 5 s."""
    g = _gate()
    ok = {"kind": "abusive", "max_step_mm": 10.0, "max_outside_mm": 0.0, "min_joint1_margin_deg": 20.0,
          "max_wrist_deg": 0.0, "stopped": None, "refusals": [], "unexpected": [],
          "end": {"block_at": "STATION_A", "reset": None}, "command_result": {"outcome": "success"},
          "events_ok": True, "max_glide_ticks": g.GLIDE_MAX_TICKS, "max_goto_ticks": g.GOTO_MAX_TICKS}
    assert g.checks(ok)["controls"]
    assert not g.checks({**ok, "max_glide_ticks": g.GLIDE_MAX_TICKS + 1})["controls"]
    assert not g.checks({**ok, "max_goto_ticks": g.GOTO_MAX_TICKS + 1})["controls"]
    assert g.GOTO_MAX_TICKS / 24 >= (2 * 156 / GLIDE_SPEED_DEG_S) + 1          # the longest path, plus braking


def test_the_gate_times_a_go_to_mid_turn_apart_from_a_let_go(sim):
    """Tracing the rehearsal's 10 slow sessions (24005, 24095, ...): each was a Go to pressed mid-glide, timed as
    a let-go. The gate's session now times them apart."""
    g = _gate()
    sim.new_block("STATION_A", seed=13128)
    assert sim.drive_start()
    s = g.Session(sim, 13128)
    s.event("speed", 2)
    for _ in range(24 * 20):
        assert s.tick({"turn_ccw"})
        if (s._last_manual().get("message") or "").startswith("That's as far"):
            break
    assert s.m.mode == "turn" and s.go("STATION_D")
    for _ in range(24 * 15):
        if s.m.mode == "station":
            break
        assert s.tick()
    assert sim.env.station == "STATION_D"
    assert s.max_goto > g.GLIDE_MAX_TICKS >= s.max_glide, (s.max_goto, s.max_glide)
    assert s.max_goto <= g.GOTO_MAX_TICKS
    assert sim.drive_stop()
