"""R4 to R7: picking, placing, repairs, and whole commands with the messages the plan promises."""

import math

import mujoco
import numpy as np
import pytest

from house_fetch import find, gates, motion, place
from house_fetch import pick as picking
from house_fetch.command import AWAY, FULL
from house_fetch.data.checks import put_block
from house_fetch.executor import block_words
from house_fetch.failures import Stop, Touched
from house_fetch.house import FETCH_ROOMS
from house_fetch.kit import CLEARANCE_UNSURE_M, from_map
from house_fetch.manual import blocks_fault
from house_fetch.perception import Seen
from house_fetch.robot import Runner, run

ONE = ("kitchen_low_table", "bedside_1", "study_table")


@pytest.mark.parametrize("surface", [*ONE, "counter_south", "bed_1", "floor_pick"])
def test_pick_carry_place_from(surface):
    for r in (gates.grip(10300, surface=surface), gates.carry(10301, surface=surface), gates.put(10302, slot=1, surfaces=(surface,))):
        assert r.ok, r


@pytest.mark.parametrize("surface,stage", [(s, 1) for s in ONE] + [("counter_south", 2), ("bed_1", 2), ("floor_pick", 2)])
def test_whole_command(surface, stage):
    r = gates.fetch(10310, surface=surface, stage=stage)
    assert r.ok and r.numbers["s"] < 120, r


@pytest.mark.parametrize("seed", range(10320, 10336))
def test_refusals_move_nothing(seed):
    r = gates.refuse(seed)
    assert r.ok, r


@pytest.mark.parametrize("seed", range(10340, 10344))
def test_missing_or_other_colour(seed):
    r = gates.missing(seed, surfaces=ONE)
    assert r.ok, r


@pytest.mark.parametrize("room", FETCH_ROOMS)
def test_straight_to_the_block_wherever_it_lies(room):
    """Told only the room, the robot drives to the one surface with the block. The last of a room's places: a corner (H57)."""
    seed = next(s for s in range(10370, 10400) if s % 15 == 14)
    r = gates.anywhere(seed, room=room)
    assert r.ok and r.numbers["s"] < 90, r


def test_what_it_fetched_already_it_says_and_stays(bench):
    """Asked again without Reset, it drove to both places of the room and came back with nothing (H57). Then it stayed, but only
    said that there is no block (H62)."""
    lies = {p.room: block_words(p.block) for p in bench.reset(10380, slip=True)}
    mine, one, two = (lies[r] for r in ("KITCHEN", "BEDROOM_1", "BEDROOM_2"))
    c, r = bench.commander, bench.kit.robot
    c.executor.use_stage(3)
    assert c.say("bring the block from the kitchen").kind == "success"
    before, at = r.time, bench.kit.world.data.qpos.copy()
    for sentence, kind, answer in (
            ("bring the block from the kitchen", "nothing",
             f"You already fetched the {mine} from the kitchen. Choose bedroom 1 or bedroom 2, or press Reset for new blocks"),
            (f"bring the {one} from the kitchen", "nothing", f"You already fetched the {mine} from the kitchen. The {one} is in bedroom 1"),
            (f"bring the {two} from bedroom 1", "nothing",
             f"Bedroom 1 has the {one}, not the {two.split()[0]} one. The {two} is in bedroom 2"),
            (f"bring the {mine} from the kitchen", "refused",
             f"That block is already on the drop table. The {one} is in bedroom 1 and the {two} is in bedroom 2")):
        out = c.say(sentence)
        assert (out.kind, out.message, out.visited) == (kind, answer, [])
    assert r.time == before and np.array_equal(at, bench.kit.world.data.qpos)
    bench.kit.robot.where = None


def test_only_a_block_on_the_drop_table_counts_as_fetched(bench, kit):
    """A person may also carry a block to another room, take one off the table, or bring one there by hand."""
    ex, h, say = bench.commander.executor, kit.house, bench.commander.say
    mine, other, third = (next(p for p in kit.world.placements if p.room == room) for room in ("KITCHEN", "BEDROOM_1", "BEDROOM_2"))
    table = h.surfaces["drop_table"].height
    put_block(bench, third.block, *h.drop_slots[0], table)
    put_block(bench, mine.block, third.x, third.y, h.surfaces[third.surface].height)
    assert blocks_fault(ex) == "" and ex.fetched() == {}                                           # bedroom 2 has one again
    assert say("bring the block from the kitchen").message == (
        "No block found in the kitchen. There is one in bedroom 1 and one in bedroom 2")
    put_block(bench, third.block, mine.x, mine.y, h.surfaces[mine.surface].height)
    assert blocks_fault(ex) == "" and ex.fetched() == {}
    assert say("bring the block from the kitchen").block == third.block and ex.fetched() == {"KITCHEN": third.block}
    put_block(bench, mine.block, *h.drop_slots[1], table)                                          # it lay in bedroom 2 before
    assert blocks_fault(ex) == "" and ex.fetched() == {"KITCHEN": third.block, "BEDROOM_2": mine.block}
    assert say("bring the block from bedroom 2").message == (
        f"You already fetched the {block_words(mine.block)} from bedroom 2. Choose bedroom 1, or press Reset for new blocks")
    assert say(f"bring the {block_words(mine.block)} from bedroom 2").message == (
        f"That block is already on the drop table. The {block_words(other.block)} is in bedroom 1")


def while_it_drives(bench, act):
    """``act`` happens once, 3 s after the start of the command."""
    r = bench.kit.robot
    start = r.time

    def later(robot):
        if robot.time - start > 3 and later in r.watch:
            r.watch.remove(later)
            act()
    r.watch.append(later)


def test_a_block_moved_while_it_drives_is_fetched_from_its_new_place(bench, kit):
    p = next(p for p in kit.world.placements if p.room == "KITCHEN")
    bench.commander.executor.use_stage(3)
    while_it_drives(bench, lambda: put_block(bench, p.block, 7.2, 1.7, kit.house.surfaces["counter_south"].height, 0.3))
    out = bench.commander.say("bring the block from the kitchen")
    assert (out.kind, out.block, out.visited) == ("recovered", p.block, ["kitchen_low_table", "counter_south"])
    assert not gates.judge_slot(bench, p.block, out.slot)[0] and not gates.judge_home(bench)


def test_a_block_taken_away_while_it_drives(bench, kit):
    p = next(p for p in kit.world.placements if p.room == "KITCHEN")
    while_it_drives(bench, lambda: put_block(bench, p.block, -1.0, 0.0, 0.0))
    out = bench.commander.say(f"bring the {gates.block_words(p.block)} from the kitchen")
    assert (out.kind, out.message, out.visited) == ("nothing", "No block found in the kitchen", ["kitchen_low_table"])
    assert not gates.judge_home(bench)


def test_a_block_only_the_camera_above_sees_is_a_safe_stop(bench, monkeypatch):
    bench.reset(10381)

    def sees_nothing(kit, surface):
        yield
        return []
    monkeypatch.setattr(find, "take", sees_nothing)
    out = bench.commander.fetch("ANY_BLOCK", "KITCHEN")
    assert (out.kind, out.label) == ("stopped", "perception") and "not where the camera above sees it" in out.message
    assert out.message.startswith("Stopped safely: the ")


def test_a_row_of_commands_in_one_world():
    r = gates.mixed(10350, stages=(1, 2))
    assert r.ok, r


def test_messages_when_nothing_can_start(bench, kit):
    c, ex = bench.commander, bench.commander.executor
    ex.slots.update(enumerate(gates.BLOCKS))
    assert c.say("bring the red block from the kitchen").message == FULL
    ex.slots.clear()
    kit.robot.pose[0] -= 0.5
    assert c.say("bring the red block from the kitchen").message == AWAY


def bump(seconds):
    """Standing still for a moment, and something touches the robot."""
    yield
    raise Touched("wall and gripper")


def test_a_contact_while_standing_still_is_a_safe_stop(bench, monkeypatch):
    """Not only the movements: every moment of a command ends in a labelled stop, never in an error of the program."""
    bench.reset(11112, gates.in_use(bench))
    monkeypatch.setattr(find, "wait", bump)
    out = bench.commander.fetch("ANY_BLOCK", "KITCHEN")
    assert (out.kind, out.label, out.message) == ("stopped", "perception", "Stopped safely: contact: wall and gripper")


def test_fingers_trembling_on_a_block_are_at_rest(bench, kit, monkeypatch):
    """In the simulator the gap trembles by up to 0.1 mm when the fingers hold a block: they are at rest all the same (H22)."""
    bench.reset(11111, gates.in_use(bench))
    gap, n = kit.robot.finger_gap, iter(range(10_000))
    monkeypatch.setattr(kit.robot, "finger_gap", lambda: gap() + (6e-5 if next(n) % 2 else -6e-5))
    run(kit.robot, motion.fingers(kit, closed=True))
    monkeypatch.setattr(kit.robot, "finger_gap", lambda: 0.04 + 0.0001 * (next(n) % 20))                      # moving 5 mm/s
    with pytest.raises(motion.CannotMove, match="did not come to rest"):
        run(kit.robot, motion.fingers(kit, closed=False))


def test_a_missed_grip_looks_again_and_is_reported(bench, kit, monkeypatch):
    p = gates.at_surface(bench, 10360, "kitchen_low_table")
    real, closings = picking.fingers, []

    def slippery(k, closed):
        yield from real(k, closed)
        closings.append(closed)
        if closed and sum(closings) == 1:                            # the first grip opens again
            yield from real(k, False)
    monkeypatch.setattr(picking, "fingers", slippery)
    s = kit.house.surfaces["kitchen_low_table"]
    seen = run(kit.robot, find.find(kit, s))
    run(kit.robot, picking.pick(kit, s, seen))
    assert kit.robot.carrying == p.block and len(bench.commander.executor.retries) == 1


@pytest.mark.parametrize("surface", ["floor_pick", "bedside_1", "study_table"])
def test_where_to_stand_leaves_room_to_spare(kit, surface):
    """Blocks on the border of the area, the robot a few millimetres off its place: the pick still works (H27)."""
    s, rng = kit.house.surfaces[surface], np.random.default_rng(27)
    x0, y0, x1, y1 = s.spawn
    with kit.check.keeping(CLEARANCE_UNSURE_M):
        for x, y in ((x0, y0), (x0, y1), (x1, y0), (x1, y1), (x1, (y0 + y1) / 2), (x0, (y0 + y1) / 2)):
            for yaw in rng.uniform(-math.pi / 4, math.pi / 4, 3):
                seen = Seen("RED_BLOCK", x, y, s.height + 0.04, yaw, True, 999)
                at = np.array(find.stand(s, *find.stance(kit, s, seen)))
                for dx, dy in ((0.004, 0), (-0.004, 0), (0, 0.004), (0, -0.004)):
                    pose = at + (dx, dy, math.radians(rng.uniform(-0.3, 0.3)))
                    ahead, left = from_map(pose, x, y)
                    q = kit.robot.arm.solve(find.look_hand(s, ahead, ahead, left))
                    assert find.grip_paths(kit, s, pose, seen, q), (x, y, yaw, dx, dy)


def test_a_block_that_seems_to_lie_outside_its_area_is_picked_too(bench, kit):
    """The robot is up to a centimetre wrong about its own place, and so about the block's. For a block at the corner of the
    bedside table there was then no place to stand (H60)."""
    bench.reset(10363, slip=True)
    for s in (s for room in FETCH_ROOMS for s in kit.house.fetch_surfaces(room)):
        x0, y0, x1, y1 = s.spawn
        for x, y, out_x, out_y in ((x0, y0, -1, -1), (x0, y1, -1, 1), (x1, y0, 1, -1), (x1, y1, 1, 1)):
            for dx, dy, yaw in ((0.012 * out_x, 0, -0.6), (0.012 * out_x, 0, 0.6), (0, 0.012 * out_y, -0.6), (0, 0.012 * out_y, 0.6)):
                find.stance(kit, s, Seen("RED_BLOCK", x + dx, y + dy, s.height + 0.04, s.heading + yaw, True, 999))


def test_a_block_close_to_the_bed_is_fetched():
    r = gates.fetch(23714, surface="floor_pick", stage=3)
    assert r.ok, r


def test_lining_up_beside_the_bed_keeps_the_hand_away_from_it(bench, kit):
    """A block at the edge beside the bed: the robot rolls closer, and the hand was still far out from the first look (H46)."""
    s = kit.house.surfaces["floor_pick"]
    p = gates.at_surface(bench, 10362, "floor_pick")
    put_block(bench, p.block, 6.95, 7.14, 0.0, math.radians(28))
    r, w = Runner(kit.robot, find.find(kit, s)), kit.world
    bed, near = w.model.geom("bed_2").id, 1.0
    hand = [g for g in range(w.model.ngeom) if w.is_hand[g] and w.model.geom_contype[g]]
    while not r.done:
        r.step()
        near = min(near, *(mujoco.mj_geomDistance(w.model, w.data, g, bed, 1.0, None) for g in hand))
    assert r.result.block == p.block and near > 0.03


def test_out_of_reach_it_lines_up_again(bench, kit, monkeypatch):
    p = gates.at_surface(bench, 10360, "kitchen_low_table")
    s, real, tries = kit.house.surfaces["kitchen_low_table"], picking.grip_paths, []
    monkeypatch.setattr(picking, "grip_paths", lambda *a: tries.append(1) or (real(*a) if len(tries) > 1 else None))
    run(kit.robot, picking.pick(kit, s, run(kit.robot, find.find(kit, s))))
    assert kit.robot.carrying == p.block and len(bench.commander.executor.retries) == 1


def test_three_missed_grips_stop_with_grasp(bench, kit, monkeypatch):
    gates.at_surface(bench, 10361, "bedside_1")
    real = picking.fingers
    monkeypatch.setattr(picking, "fingers", lambda k, closed: real(k, False))
    s = kit.house.surfaces["bedside_1"]
    seen = run(kit.robot, find.find(kit, s))
    with pytest.raises(Stop, match="3 tries failed") as e:
        run(kit.robot, picking.pick(kit, s, seen))
    assert e.value.label == "grasp" and kit.robot.carrying is None


def test_a_block_beside_its_slot_is_placed_again(bench, kit, monkeypatch):
    p = gates.hold(bench, 10362, "kitchen_low_table")
    from house_fetch.motion import tuck
    run(kit.robot, tuck(kit))
    gates.teleport(bench, find.stand(kit.house.surfaces["drop_table"], 0.0), p.block)
    real, n = place.release_hand, [0]

    def off(k, slot):
        n[0] += 1
        h = real(k, slot)
        return h if n[0] > 1 else type(h)(h.x, h.y + 0.07, h.z, h.yaw, h.tilt)
    monkeypatch.setattr(place, "release_hand", off)
    run(kit.robot, place.place(kit, 1))
    why, mm = gates.judge_slot(bench, p.block, 1)
    assert not why and mm < 10 and n[0] == 2
    assert any("not on its slot" in x for x in bench.commander.executor.retries)


def test_the_referee_knows_where_a_person_left_the_blocks(bench, kit):
    bench.reset(10390, start=kit.house.home)
    ref, block = bench.referee, kit.world.placements[0].block

    def on(surface, moved):
        """The block lies on this surface for half a second. What does the referee say?"""
        x, y = kit.house.surfaces[surface].spawn[:2]
        put_block(bench, block, x, y, kit.house.surfaces[surface].height)
        for i in range(30):
            kit.robot.tick()
            if i == 5 and moved:
                ref.start(moved=True)
        return ref.faults[:1]

    assert on("counter_south", moved=True) == []                    # a person put it there
    assert on("bedside_1", moved=False) == [f"{block} touched bedside_1"]
    assert on("floor_pick", moved=True) == []


def test_the_referee_sees_broken_limits(bench, kit):
    r = kit.robot
    bench.referee.start()
    r.velocity[:] = [0.9, 0, 0]
    bench.referee(r)
    with pytest.raises(gates.Broken, match="too fast"):
        bench.referee.check()
    assert not np.any(kit.world.is_robot & kit.world.is_block)
