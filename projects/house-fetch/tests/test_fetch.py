"""R4 to R7: picking, placing, repairs, and whole commands with the messages the plan promises."""

import numpy as np
import pytest

from house_fetch import gates, motion, place
from house_fetch import pick as picking
from house_fetch.command import AWAY, FULL
from house_fetch.failures import Stop
from house_fetch.robot import run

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
    from house_fetch.find import find
    seen = run(kit.robot, find(kit, s))
    run(kit.robot, picking.pick(kit, s, seen))
    assert kit.robot.carrying == p.block and len(bench.commander.executor.retries) == 1


def test_three_missed_grips_stop_with_grasp(bench, kit, monkeypatch):
    gates.at_surface(bench, 10361, "bedside_1")
    real = picking.fingers
    monkeypatch.setattr(picking, "fingers", lambda k, closed: real(k, False))
    s = kit.house.surfaces["bedside_1"]
    from house_fetch.find import find
    seen = run(kit.robot, find(kit, s))
    with pytest.raises(Stop, match="3 tries failed") as e:
        run(kit.robot, picking.pick(kit, s, seen))
    assert e.value.label == "grasp" and kit.robot.carrying is None


def test_a_block_beside_its_slot_is_placed_again(bench, kit, monkeypatch):
    p = gates.hold(bench, 10362, "kitchen_low_table")
    from house_fetch.find import stand
    from house_fetch.motion import tuck
    run(kit.robot, tuck(kit))
    gates.teleport(bench, stand(kit.house.surfaces["drop_table"], 0.0), p.block)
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


def test_the_referee_sees_broken_limits(bench, kit):
    r = kit.robot
    bench.referee.start()
    r.velocity[:] = [0.9, 0, 0]
    bench.referee(r)
    with pytest.raises(gates.Broken, match="too fast"):
        bench.referee.check()
    assert not np.any(kit.world.is_robot & kit.world.is_block)
