"""Manual control: one test per rule of the safety table in docs/PLAN.md, section 9."""

import math
from dataclasses import replace

import mujoco
import numpy as np
import pytest

from house_fetch import limits, manual, motion, operators, where
from house_fetch.arm import READY, Hand
from house_fetch.data.checks import put_block
from house_fetch.failures import Touched
from house_fetch.gates import bench, in_use
from house_fetch.house import DROP, FETCH_ROOMS, FLOOR_PICK
from house_fetch.kit import CLEARANCE_M, CLEARANCE_UNSURE_M, from_map, to_map
from house_fetch.manual import ManualControl, blocks_fault

TICK = limits.TICK_S


class Driver:
    def __init__(self, surface=None, seed=4711, start=None, use=None):
        self.b = bench()
        s = self.b.kit.house.surfaces[surface] if surface else None
        self.blocks = self.b.reset(seed, use or in_use(self.b, surface if surface != DROP else None),
                                   start=start or ((*s.approach, s.heading) if s else None))
        self.r, self.kit = self.b.kit.robot, self.b.kit
        self.m = ManualControl(self.b.commander.executor)
        self.view = float(self.r.pose[2])
        self.referee = operators.ManualReferee(self.b, self.m)
        self.said = []

    def tick(self, *held, events=(), silent=False):
        s = self.m.tick(None if silent else held, events, self.view)
        self.referee.step()
        if s.message:
            self.said.append(s.message)
        return s

    def hold(self, seconds, *held, silent=False):
        for _ in range(round(seconds / TICK)):
            if self.m.ended:
                return
            self.tick(*held, silent=silent)

    def press(self, name, value=None):
        s = self.tick(events=[(name, value)])
        while (self.m.auto or self.m._waiting) and not self.m.ended:
            s = self.tick()
        return self.said[-1] if self.said else s.message


def test_a_contact_in_an_automatic_move_is_a_safe_stop():
    def bump():
        yield
        raise Touched("wall and gripper")
    d = Driver()
    d.m._start(bump(), "waiting")
    d.tick()
    assert (d.m.ended.ok, d.m.ended.label, d.m.ended.reason) == (False, "grasp", "contact: wall and gripper")


def test_forward_moves_into_the_screen_from_any_angle():
    d = Driver(start=(2.5, 3.0, 0.7))
    for view in (0.0, 1.0, math.pi / 2, -2.5):
        d.view, before = view, d.r.pose[:2].copy()
        d.hold(0.8, "forward")
        d.hold(0.6)
        moved = d.r.pose[:2] - before
        assert np.linalg.norm(moved) > 0.1
        assert abs(math.remainder(math.atan2(moved[1], moved[0]) - view, math.tau)) < math.radians(3)


def test_the_controls_may_be_taken_while_the_robot_still_rolls():
    """A trip ends a few millimetres from home at up to 1 cm/s. The referee took that for a standstill, and the first step by hand for
    a jump (H63)."""
    b = bench()
    b.reset(4711, in_use(b))
    for _ in range(3):
        b.kit.robot.drive(-0.5, 0.0, 0.0)
        b.kit.robot.tick()
    s = operators.Session(b, np.random.default_rng(0))
    s.view = 0.0
    s.hold(0.3, "back")
    assert s.ref.peak["m/s2"] == pytest.approx(limits.ACCEL, abs=1e-3)


def test_opposite_keys_together_ask_for_nothing():
    """The scripted person took them for keys that the robot does not react to (H64). A key without an answer is still noticed."""
    b = bench()
    b.reset(4711, in_use(b))
    s = operators.Session(b, np.random.default_rng(0))
    s.hold(operators.SILENT_S + 0.1, "left", "right")
    s.m.tick = lambda *_: s.m.status()
    with pytest.raises(operators.Broken, match="did nothing"):
        s.hold(operators.SILENT_S + 0.1, "left")


def test_dead_man_brakes_when_nothing_arrives():
    d = Driver(start=(2.5, 3.0, 0.0))
    d.m.speeds["drive"] = 2
    d.hold(1.2, "forward")
    assert d.r.velocity[0] == pytest.approx(0.5)
    d.hold(0.28, silent=True)
    assert d.r.velocity[0] == pytest.approx(0.5)
    d.hold(1.2, silent=True)
    assert not d.r.moving()


@pytest.mark.parametrize("n,speed", list(enumerate(manual.DRIVE_SPEEDS)))
def test_drive_speeds(n, speed):
    d = Driver(start=(2.5, 3.0, 0.0))
    d.press("speed", n)
    d.hold(1.3, "forward")
    assert d.r.velocity[0] == pytest.approx(speed)


def test_a_block_in_the_hand_limits_speed_and_turning():
    d = Driver(start=(2.5, 3.0, 0.0))
    d.r.carrying = "RED_BLOCK"
    d.r.gripping = lambda: True
    try:
        d.m.speeds["drive"] = 2
        for _ in range(100):
            d.m.tick(("forward", "turn_left"), (), 0.0)
        assert math.hypot(*d.r.velocity[:2]) <= limits.SPEED_CARRY + 1e-9
        assert d.r.velocity[2] == pytest.approx(limits.TURN_CARRY)
    finally:
        del d.r.gripping
        d.r.carrying = None


@pytest.mark.parametrize("start,view,turn", [
    ((4.2, 0.7, 0.0), 0.0, ()), ((1.2, 3.4, 2.0), math.pi, ()), ((3.6, 4.3, 1.0), 1.0, ("turn_left",)),
    ((5.0, 2.9, 0.3), 0.0, ("turn_right",)), ((7.0, 2.78, 1.0), 1.5, ("turn_left", "left"))])
def test_the_base_stops_two_centimetres_from_everything(start, view, turn):
    d = Driver(start=start)
    d.view = view
    d.m.speeds["drive"] = 2
    d.hold(6.0, "forward", *turn)                                    # the referee checks the distance on every step
    d.hold(1.0)
    assert d.referee.closest >= manual.KEEP_M - 0.0005


def test_no_room_to_turn_says_so():
    d = Driver(surface="kitchen_low_table")
    d.hold(4.0, "turn_left")
    assert "No room to turn here: drive away a little first" in d.said


def test_blocks_on_the_floor_are_obstacles():
    d = Driver(start=(2.5, 3.0, 0.0))
    w = d.kit.world
    i = w.block_q["RED_BLOCK"]
    w.data.qpos[i:i + 3] = 3.3, 3.0, 0.02
    before = w.data.qpos[i:i + 2].copy()
    d.hold(4.0, "forward")
    assert "Wall ahead" in d.said or np.allclose(w.data.qpos[i:i + 2], before, atol=1e-3)
    assert not d.m.ended
    assert not d.m.map.is_free(3.3, 3.0) and d.kit.map.is_free(3.3, 3.0)


def test_keys_of_the_other_mode_say_what_to_do():
    d = Driver(surface="kitchen_low_table")
    d.tick("up")
    assert d.said[-1] == "Press Tab to move the arm"
    assert d.press("gripper") == "Press Tab to use the gripper"
    d.press("mode")
    pose = d.r.pose.copy()
    d.tick("turn_left")
    assert d.said[-1] == "Press Tab to drive"
    assert d.press("go", "HALL") == "Fold the arm to drive (Tab)"
    d.hold(1.0, "forward")
    assert np.allclose(d.r.pose, pose, atol=1e-3)                    # in Arm mode the base stands still


@pytest.mark.parametrize("surface", ["kitchen_low_table", "study_table", "counter_south", "floor_pick"])
def test_arm_mode_takes_the_tilt_of_the_surface_and_stays_above_it(surface):
    d = Driver(surface=surface)
    s = d.kit.house.surfaces[surface]
    d.press("mode")
    assert d.m.mode == "arm" and d.m.target.tilt == s.tilt
    d.m.speeds["arm"] = 2
    d.hold(4.0, "down")
    assert d.m.target.z == pytest.approx(s.height + s.grip_height, abs=0.002)
    d.hold(2.0, "back", "left")
    d.press("mode")
    assert d.r.tucked() and d.m.mode == "drive"


@pytest.mark.parametrize("drift", [0.0, 1e-5])
def test_the_hand_never_slides_over_furniture_it_is_too_low_for(drift):
    """Beside the bedside table and lower than its top allows, the hand can't go over it, not even with a trace of an upward
    speed left from the key before (H21)."""
    d = Driver(surface="bedside_1")
    d.press("mode")
    m, table = d.m, d.kit.house.surfaces["bedside_1"]
    side = from_map(d.r.pose, d.kit.house.furniture["bedside_1"]["box"][2], table.approach[1])[1] - manual.UNDER_M - 0.002
    beside = replace(m.target, x=0.42, y=side, z=table.height + 0.04)
    assert m._below(beside) == 0.0
    over = replace(beside, y=side + 0.05, z=beside.z + drift)
    assert "right below" in m._not_there(beside, over, np.array([0.0, 0.2, drift, 0.0]))
    assert m._not_there(beside, replace(over, z=table.height + 0.06), np.array([0.0, 0.2, 0.2, 0.0])) == ""
    assert m._not_there(over, replace(over, z=over.z + 0.004), np.array([0.0, 0.0, 0.2, 0.0])) == ""          # up is the way out
    assert "right below" in m._not_there(over, replace(over, z=over.z - 0.001), np.array([0.0, 0.0, -0.2, 0.0]))


def test_the_surface_in_front():
    """Where the robot stops at a surface, and 12 cm to either side, that is the surface arm mode works on."""
    d = Driver()
    h = d.kit.house
    for name in [DROP] + [s.name for r in FETCH_ROOMS for s in h.fetch_surfaces(r)]:
        s = h.surfaces[name]
        for slide in (-0.12, 0.0, 0.12):
            x, y = s.approach[0] - slide * math.sin(s.heading), s.approach[1] + slide * math.cos(s.heading)
            d.r.pose[:] = x, y, s.heading
            assert d.m._in_front() == (s, s.height), (name, slide)


@pytest.mark.parametrize("y,turn,slip", [(7.15, 20, False), (7.05, 0, False), (7.15, 4, True), (7.009, -118, True), (6.95, 131, True)])
def test_a_floor_block_beside_the_bed_can_be_gripped(y, turn, slip, monkeypatch):
    """The edge of the floor spot is 9 cm from the bed. What is beside the hand is not below it (H35)."""
    x = 6.95
    b = bench()
    floor = b.kit.house.surfaces[FLOOR_PICK]
    blocks = b.reset(4711, in_use(b, FLOOR_PICK), start=(*floor.approach, floor.heading), slip=slip)
    if slip:                                                         # as unsure of its place as it usually is there
        b.kit.robot.where.p[:3, :3] = np.diag([0.0035, 0.003, math.radians(0.27)]) ** 2
    block = next(p.block for p in blocks if p.surface == FLOOR_PICK)
    put_block(b, block, x, y, 0.0, math.radians(turn))
    monkeypatch.setattr(b.kit.robot, "watch", [])                    # the referee did not see the block being moved
    s = operators.Session(b, np.random.default_rng(1))
    assert (operators._line_up(s, floor, x, y) or operators._grip(s, block, floor)) == ""
    assert b.kit.robot.carrying == block and not s.over
    if turn == 0:                                                   # turned so, the block reaches 9 mm further than the fingers
        assert s.hand_to(s.m.target.x, 0.0, 0.43) and s.hand_to(s.m.target.x, 0.0, 0.43, math.pi / 2)
        s.hold(6.0, "right")                                        # held against it for a long time (H39)
        assert "touch the bed 2" in s.last and not s.over
        side = b.kit.world.block_pose(block)[0][0] + 0.02
        assert b.kit.house.furniture["bed_2"]["box"][0] - side > 0.8 * CLEARANCE_M


@pytest.mark.parametrize("slip", [False, True])
def test_beside_an_obstacle_the_hand_can_go_along_and_away_but_no_nearer(slip):
    """Pushed against the side of the bed for a long time, the hand slides along it and comes no nearer. Up works too (H35)."""
    d = Driver(start=(6.947, 6.547, math.pi / 2))
    if slip:
        d.kit.lose_position(7)

    def gap():
        with d.kit.check.keeping(0.05):
            return d.kit.check.nearest(d.r.pose, d.r.q)[0]
    d.press("mode")
    d.hold(2.5, "down")
    d.hold(1.6, "forward")
    d.hold(3.0, "right")
    assert "touch the bed 2" in d.said[-1]
    d.hold(5.0, "right", "turn_left")
    at = d.m.target
    d.hold(5.0, "right", "forward")
    assert d.m.target.x > at.x + 0.05
    assert gap() > 0.9 * CLEARANCE_M
    at = d.m.target
    d.hold(0.5, "back")
    assert d.m.target.x < at.x - 0.02
    d.hold(1.0, "right", "up")
    assert d.m.target.z > at.z + 0.07
    assert gap() > 0.9 * CLEARANCE_M


@pytest.mark.parametrize("slip", [False, True])
def test_the_arm_does_not_come_down_on_a_block(slip):
    """The hand goes down beside the end of a table, and the upper arm follows it, to where a block stands (H45)."""
    d = Driver(start=(6.822, 2.851, math.pi / 2))
    if slip:
        d.kit.lose_position(7)
    block = next(p.block for p in d.blocks if p.surface == "kitchen_low_table")
    put_block(d.b, block, 6.729, 3.297, 0.5, 0.0)
    d.press("mode")
    for seconds, key in ((2.1, "left"), (2.5, "down"), (3.0, "forward"), (4.0, "down")):
        d.hold(seconds, key)
    assert "touch the" in d.said[-1] and "block" in d.said[-1] and not d.m.ended
    at = d.m.target
    assert at.z < 0.3
    d.hold(1.0, "up")
    assert d.m.target.z > at.z + 0.05
    assert "Drive mode" in d.press("mode") and d.r.tucked()


def hand_to(d, x, y, yaw):
    """Move the hand level to here, as the robot sees it, slowly, with the keys."""
    d.press("speed", 0)
    for _ in range(900):
        t = d.m.target
        off = {"forward": x - t.x, "back": t.x - x, "left": y - t.y, "right": t.y - y,
               "twist_left": yaw - t.yaw, "twist_right": t.yaw - yaw}
        if not (keys := [k for k, far in off.items() if far > (0.02 if "twist" in k else 0.003)]) and not d.m.hand_v.any():
            return d.press("speed", 2)
        d.tick(*keys)
    raise AssertionError(d.said[-3:])


@pytest.mark.parametrize("surface,block,turned,hand,then", [
    ("bedside_1", (0.345, 0.005), -0.687, (0.343, 0.075, -0.234), ("left",)),
    ("study_table", (0.389, 0.034), 0.333, (0.390, -0.006, -0.398), ("back", "twist_right"))])
def test_the_hand_does_not_come_down_on_a_block(surface, block, turned, hand, then):
    """An open finger came down on a block near the edge of the table and dragged it along, over the edge, onto the robot (H47)."""
    d = Driver(surface)
    name = next(p.block for p in d.blocks if p.surface == surface)
    height, w = d.kit.house.surfaces[surface].height, d.kit.world
    put_block(d.b, name, *to_map(d.r.pose, *block), height, float(d.r.pose[2]) + turned)
    was = w.block_pose(name)[0]
    d.press("mode")
    hand_to(d, *hand)
    d.hold(3.0, "down")
    assert "touch the" in d.said[-1] and np.abs(w.block_pose(name)[0] - was).max() < 0.001
    d.hold(1.0, *then)
    assert not d.m.ended and np.abs(w.block_pose(name)[0] - was).max() < 0.001
    at = d.m.target
    d.hold(1.0, "up")
    assert d.m.target.z > at.z + 0.05


def test_a_block_askew_is_turned_into_line_or_let_go_again(monkeypatch):
    """25 degrees askew, the closing fingers need almost 4 s to turn it. Waiting only 2 s ended the person's turn (H49)."""
    d = Driver("kitchen_low_table")
    name = next(p.block for p in d.blocks if p.surface == "kitchen_low_table")
    put_block(d.b, name, *to_map(d.r.pose, 0.45, 0.0), 0.5, float(d.r.pose[2]) + math.radians(25))
    d.press("mode")
    hand_to(d, 0.45, 0.0, 0.0)
    d.hold(4.0, "down")
    d.press("gripper")
    assert d.r.carrying == name and not d.m.ended
    d.press("gripper")
    monkeypatch.setattr(motion, "REST_M", 0.0)                       # caught by a corner it creeps on for longer still
    d.press("gripper")
    assert d.said[-1] == "Turn the hand in line with the block" and not d.m.ended and not d.r.carrying
    monkeypatch.undo()
    d.press("gripper")
    assert d.r.carrying == name


def test_the_arm_folds_with_the_hand_twisted_at_the_edge_of_the_counter():
    """There it can neither rise nor, with the 15 mm of Stage 3, fold as it is: it turns the hand back first (H51)."""
    d = in_posture("counter_south", (7.0, 2.199, 4.47), (72.9, 42.7, 91.2, -41.3, 1.2, -118.7, 160.9))
    with d.kit.check.keeping(CLEARANCE_UNSURE_M):
        assert d.press("mode") == "Drive mode"
    assert d.r.tucked()


def test_a_block_held_by_a_corner_is_let_go_again():
    """High up and 3 cm off, the fingertips catch only a corner. The gap and the colour look right, but on the way it creeps out (H50)."""
    d = Driver("kitchen_low_table")
    name = next(p.block for p in d.blocks if p.surface == "kitchen_low_table")
    put_block(d.b, name, *to_map(d.r.pose, 0.422, 0.0), 0.5, float(d.r.pose[2]))
    d.press("mode")
    hand_to(d, 0.45, 0.0, 0.0)
    d.press("speed", 0)
    while d.m.target.z > 0.575:
        d.tick("down")
    assert "Only a corner" in d.press("gripper") and not d.r.carrying
    hand_to(d, 0.425, 0.0, 0.0)
    d.hold(2.0, "down")
    assert "Holding" in d.press("gripper") and d.kit.world.on_pads(name) > 0.5


@pytest.mark.parametrize("slip", [False, True])
def test_the_fingers_close_only_where_their_tips_have_room(slip):
    """Closing, the fingertips reach 13 mm further. Low over the edge of the bed they would touch it (H37)."""
    d = Driver(start=(6.947, 6.547, math.pi / 2))
    if slip:
        d.kit.lose_position(7)
    d.press("mode")
    d.hold(2.0, "up")
    d.hold(1.6, "forward")
    d.hold(0.6, "right")
    d.hold(3.0, "down")
    assert "touch the bed 2" in d.said[-1] and d.m.target.z > 0.4
    assert "fingers would touch the bed 2" in d.press("gripper")
    d.hold(0.5, "up")
    assert "No block" in d.press("gripper") and not d.m.ended


def test_the_arm_starts_low_enough_to_reach_the_slots(holding):
    """Over the drop table the hand can go straight ahead to every slot, and too high up the page says what to do (H15)."""
    d = holding
    d.press("mode")
    d.press("go", "HALL")
    assert "Arm mode" in d.press("mode")
    x, _ = from_map(d.r.pose, *d.kit.house.drop_slots[1])
    d.view = float(d.r.pose[2])
    d.hold(2.0, "forward")
    assert d.m.target.x > x
    d.press("look")
    d.hold(1.5, "up")
    d.hold(4.0, "forward")
    assert "lower the hand first" in d.said[-1]


def test_the_arm_never_gets_stuck_stretched_out():
    """Out and up as far as the arm goes, the page says to bring the hand back, and that works (H19)."""
    d = Driver(surface="counter_south")
    d.press("mode")
    d.view = float(d.r.pose[2])
    d.press("speed", 2)
    d.hold(1.2, "forward")
    d.hold(5.0, "up")
    assert "bring the hand back first" in d.said[-1]
    assert abs(d.r.q[manual.ELBOW]) >= manual.BENT
    t = d.m.target
    d.hold(1.0, "back")
    assert d.m.target.x < t.x - 0.05
    d.hold(1.0, "up")
    assert d.m.target.z > t.z + 0.01


def in_posture(surface, start, degrees):
    """A person has moved the arm to these joints."""
    d = Driver(surface=surface, start=start)
    d.press("mode")
    q, w = np.radians(degrees), d.kit.world
    d.r.q, d.r.q_want, d.referee.last_q, d.referee.last_hand = q.copy(), q.copy(), q.copy(), d.r.arm.fk(q)[0]
    w.data.qpos[w.arm_q], w.data.qvel[w.arm_v] = q, 0.0
    mujoco.mj_forward(w.model, w.data)
    assert w.forbidden() is None
    d.m.target = motion.hand_now(d.kit)
    return d


@pytest.mark.parametrize(("surface", "start", "degrees"), [
    ("bedside_1", (3.066, 8.26, math.pi / 2), (20.1, 94.3, 180.0, -9.0, 0.0, -76.8, 77.5)),
    ("kitchen_low_table", (6.895, 2.85, math.pi / 2), (-25.1, 70.2, 180.0, -48.5, 0.0, -61.3, 70.7)),
    (DROP, (4.55, 0.971, 0.0), (-27.5, 33.9, 159.2, -111.6, 18.8, -37.8, 106.5))])
def test_the_arm_folds_by_itself_from_low_beside_a_table(surface, start, degrees):
    """There, up is out of reach and straight back would touch the table: it brings the hand closer step by step (H38)."""
    d = in_posture(surface, start, degrees)
    assert d.press("mode") == "Drive mode"
    assert d.r.tucked()


def test_the_elbow_may_lag_behind_the_hand():
    """After many turns by hand the arm's spare joint is 22 degrees from where the robot's own straight moves have it. They let it
    catch up on the way (H38). Before, "look" was refused and the arm did not fold."""
    where = ("kitchen_low_table", (6.714, 2.85, math.pi / 2), (-17.5, 59.7, 187.5, -99.9, -17.9, -21.6, 10.2))
    d = in_posture(*where)
    q = d.r.arm.descend(d.m.target, d.r.q)
    assert np.abs(q - d.r.q).max() > motion.JOINT_JUMP
    assert d.press("mode") == "Drive mode"
    d = in_posture(*where)
    d.hold(1.5, "up")
    assert d.press("look") == "Looking from above"


def test_no_move_by_hand_takes_the_hand_low_over_a_table():
    """The way to the folded arm may pass 6 mm from everything, but by hand the grip point stays 5 cm up (H38)."""
    d = Driver(surface=DROP)
    pose, check = d.r.pose, d.kit.check
    q = d.r.arm.solve(Hand(0.45, 0.0, d.kit.house.surfaces[DROP].height + 0.045, 0.0, 0.0), READY)
    assert check.clash(pose, q) == DROP
    check.hand_over = 0.0
    assert check.clash(pose, q) is None
    d.m._hand_back("handed back")
    assert check.hand_over == 0.0


def test_it_keeps_its_distance_when_it_slips_past_a_corner():
    """The closest point then lies in the middle of the braking path, not at its end (H28)."""
    for k in range(8):
        d = Driver(start=(4.35, 4.10 + 0.012 * k, 1.554))
        d.press("speed", 1 + k % 2)
        d.hold(2.0, "back", "left")
        assert manual.KEEP_M + 0.0025 < d.referee.closest < 0.03


def test_up_works_when_the_other_keys_held_with_it_do_not(monkeypatch):
    """Round a block at the edge, back and turning are refused; held together with up, the hand goes up (H26)."""
    d = Driver(surface="kitchen_low_table")
    d.press("mode")
    d.view = float(d.r.pose[2]) + math.radians(1)
    d.hold(1.0, "down")
    d.hold(0.5)
    real, t = d.m._try, d.m.target
    monkeypatch.setattr(d.m, "_try", lambda go: "That would push the block off the table" if go[0] < -1e-6 or go[3] else real(go))
    d.hold(1.0, "back", "twist_left", "up")
    assert d.m.target.z > t.z + 0.04 and "push the block" in d.said[-1]


@pytest.mark.parametrize("n,speed", list(enumerate(manual.TWIST_SPEEDS)))
def test_twist_speeds(n, speed):
    """Slow is slow for turning the hand too: lining up by eye needs it (H18)."""
    d = Driver(surface="kitchen_low_table")
    d.press("mode")
    d.press("speed", n)
    d.hold(0.6, "twist_left")
    assert d.m.hand_v[3] == pytest.approx(speed)


def test_the_hand_stays_in_its_box():
    d = Driver(surface="kitchen_low_table")
    d.press("mode")
    d.m.speeds["arm"] = 2
    for keys in (("forward",), ("left",), ("up",), ("back", "right"), ("down", "right"), ("twist_left",), ("twist_right", "forward")):
        d.hold(3.0, *keys)
        t = d.m.target
        assert manual.BOX_X[0] <= t.x <= manual.BOX_X[1] and manual.BOX_Y[0] <= t.y <= manual.BOX_Y[1] and t.z <= manual.BOX_Z
        assert abs(t.yaw) <= manual.WRIST_MAX + 1e-9
    assert not d.m.ended


def careful(d, block, surface):
    s = operators.Session.__new__(operators.Session)
    s.b, s.rng, s.r, s.m, s.view, s.ref = d.b, np.random.default_rng(0), d.r, d.m, d.view, d.referee
    s.silent = s.longest_silence = 0.0
    s.said, s.refused, s.last = operators.Counter(), 0, ""
    p = next(p for p in d.blocks if p.block == block)
    assert not operators._line_up(s, surface, p.x, p.y)
    assert not operators._grip(s, block, surface)
    return s


@pytest.fixture
def holding():
    d = Driver(surface="kitchen_low_table")
    block = next(p.block for p in d.blocks if p.room == "KITCHEN")
    d.s = careful(d, block, d.kit.house.surfaces["kitchen_low_table"])
    d.block = block
    return d


def test_the_gripper_opens_only_just_above_a_surface(holding):
    d = holding
    assert d.press("gripper") == "Too high to let go: lower the block first"
    assert d.r.carrying == d.block
    d.hold(4.0, "down")
    assert d.press("gripper").startswith("Put down the")
    assert d.r.carrying is None and d.kit.world.block_upright(d.block)


def test_done_is_refused_while_holding(holding):
    d = holding
    assert d.press("done") == "Put the block down first, then press Done"
    assert not d.m.ended


def test_after_a_minute_of_nothing_the_block_is_put_down_and_the_robot_goes_home(holding, monkeypatch):
    d = holding
    d.hold(0.3, silent=True)
    monkeypatch.setattr(manual, "IDLE_S", 1.0)
    d.hold(60.0, silent=True)
    assert d.m.ended and d.m.ended.ok and "no input" in d.m.ended.reason
    assert d.r.carrying is None and d.b.commander.executor.at_home()
    assert abs(d.kit.world.block_pose(d.block)[0][2] - 0.52) < 0.003          # on the low table again


def test_ten_minutes_are_the_most(monkeypatch):
    d = Driver(start=(3.5, 2.0, 0.0))
    monkeypatch.setattr(manual, "TOTAL_S", 1.0)
    d.hold(40.0, "forward")
    assert d.m.ended and d.m.ended.ok and d.m.ended.reason == "time is up"


def test_go_to_drives_by_itself_and_any_movement_key_stops_it():
    d = Driver()
    d.tick(events=[("go", "KITCHEN")])
    d.hold(3.0)
    assert d.m.status().busy == "driving to the kitchen" and d.r.moving()
    d.hold(0.1, "left")
    assert d.m.auto is None and "Stopped. You are driving" in d.said
    assert d.press("go", "HALL") == "In the hall, at the drop table"


def test_contact_ends_manual_control_with_a_label():
    d = Driver(start=(2.5, 3.0, 0.0))
    w = d.kit.world
    i = w.block_q["RED_BLOCK"]
    w.data.qpos[i:i + 3] = 2.5, 3.0, 0.75                            # a block falls on the robot
    d.hold(2.0)
    assert d.m.ended and not d.m.ended.ok and d.m.ended.label == "navigation" and "contact" in d.m.ended.reason
    assert not d.r.moving()


def test_nonsense_is_ignored():
    d = Driver(start=(2.5, 3.0, 0.0))
    for e in operators.NONSENSE:
        d.tick("fly", events=[e])
    d.hold(0.5)
    assert not d.m.ended and np.allclose(d.r.pose[:2], (2.5, 3.0), atol=1e-3)


def test_blocks_must_be_where_typed_commands_look():
    d = Driver()
    ex, w = d.b.commander.executor, d.kit.world
    assert blocks_fault(ex) == ""
    p = d.blocks[0]
    i, s = w.block_q[p.block], w.house.surfaces[p.surface]
    home = w.data.qpos[i:i + 7].copy()

    def at(x, y, z, tip=0.0):
        w.data.qpos[i:i + 7] = x, y, z, math.cos(tip / 2), math.sin(tip / 2), 0, 0
        mujoco.mj_forward(w.model, w.data)
        return blocks_fault(ex)
    slot = w.house.drop_slots[1]
    assert at(slot[0], slot[1], 0.62) == "" and ex.slots == {1: p.block}
    assert "outside the marked areas" in at(slot[0], slot[1] + 0.12, 0.62)
    assert "does not lie flat" in at(p.x, p.y, s.height + 0.02, tip=0.5)
    q = d.blocks[1]
    other = w.house.surfaces[q.surface]
    assert "two blocks are in" in at(min(q.x + 0.05, other.spawn[2]), other.spawn[1], other.height + 0.02)
    w.data.qpos[i:i + 7] = home


@pytest.mark.timeout(120)
@pytest.mark.parametrize("seed", [13500, 13501, 13503, 12005, 13055, 13058, 13046, 21455, 21501, 39147, 46321, 48410, 48413, 151040])
def test_a_person_at_the_controls(seed):
    r = operators.session(seed, stages=(1,) if seed in (12005, 21455, 151040) else (1, 2))
    assert r.ok, r


@pytest.mark.timeout(120)
@pytest.mark.parametrize("seed", [21006, 21010, 21032, 21132, 21147, 135114, 135019, 135112, 135154, 38174, 40208, 48323, 36028, 45812])
def test_a_person_at_the_controls_with_slipping_wheels(seed):
    r = operators.session(seed, stages=(1, 2), search=True)
    assert r.ok, r


def test_unsure_of_its_place_the_robot_keeps_away_and_says_why():
    d = Driver(start=(2.5, 3.0, 0.0))
    d.kit.lose_position(1)
    assert d.m.keep == pytest.approx(manual.KEEP_M + manual.SPARE_M, abs=0.005)
    d.r.where.p[0, 0] = d.r.where.p[1, 1] = 0.03 ** 2
    assert d.m.keep > 0.10
    assert "I know my place only to 10 cm" in d.press("mode")
    assert d.m.mode == "drive" and d.r.tucked()
    d.hold(8, "left")
    assert "Turn left to the floor marker" in d.said[-1]


def test_a_little_unsure_is_enough_to_ask_for_a_marker():
    """In a narrow place even 5 cm of doubt stop the robot. "Wall ahead" alone did not help the person there (H48)."""
    d = Driver(start=(3.01, 6.70, math.radians(106)))
    d.kit.lose_position(1)
    d.r.where.p[0, 0] = d.r.where.p[1, 1] = 0.0145 ** 2
    d.view = math.pi / 2
    d.hold(3.0, "forward")
    assert 0.04 < d.r.unsure() < 0.05 and "I know my place only to 5 cm" in d.said[-1] and "floor marker" in d.said[-1]


@pytest.mark.parametrize("sure,off", [(0.5, 0.8), (1.5, 2.4), (2.8, 4.5), (2.8, -4.5)])
@pytest.mark.parametrize("y", [4.07, 4.03])
def test_along_a_wall_it_moves_away_as_it_gets_less_sure(monkeypatch, sure, off, y):
    """H41: heading and wheels as wrong as they can be, no marker in sight. It believed it drove along the wall, and drove into it."""
    monkeypatch.setattr(where, "read", lambda camera: [])
    d = Driver(start=(4.3, y, 0.0))
    d.kit.lose_position(1)
    w, x = d.r.where, d.kit.world.base_pose()[0]
    w.p[2, 2] = math.radians(sure) ** 2
    w.x[2] += math.radians(off)
    d.r.pose, d.view = w.x[:3].copy(), 0.0
    d.hold(8, "forward")                                             # the referee: never nearer than 2 cm to where it really is
    assert d.kit.world.base_pose()[0] - x > 1.2 and d.referee.closest > 0.025
    assert "Wall near, and I know my place only to" in d.said[-1]


@pytest.mark.parametrize("off,word", [(40, "right"), (-40, "left")])
def test_unsure_of_its_place_the_page_says_which_way_to_turn(off, word):
    """In the door of bedroom 2 the next marker is just outside the camera's picture (H20)."""
    d = Driver()
    k = next(k for k in d.kit.house.markers if k.name == "bedroom_2" and k.heading > math.pi)
    d.r.reset((k.x, k.y + 0.7, k.heading + math.radians(off)))
    d.kit.lose_position(1)
    d.r.where.p[0, 0] = d.r.where.p[1, 1] = 0.03 ** 2
    assert f"Turn {word} to the floor marker" in d.m._wall()


def test_every_room_can_be_fetched_from_by_hand():
    rooms = {FETCH_ROOMS[(seed // 3) % 3] for seed in range(110000, 110300) if seed % 3 == 0}
    assert rooms == set(FETCH_ROOMS)
