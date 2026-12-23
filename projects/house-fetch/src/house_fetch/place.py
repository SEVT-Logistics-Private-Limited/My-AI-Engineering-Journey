"""Placing on the drop table: line up with the slot, lower, open, rise, and look at the result. At most two repairs.

The hand keeps the tilt it gripped with, so the block comes down flat.
"""

from __future__ import annotations

import math

import numpy as np

from .arm import Hand
from .failures import Stop, Trouble
from .find import confirm, look_hand, shift, take
from .house import DROP, side_room, to_robot
from .kit import Kit, from_map
from .motion import fingers, line, reach, tuck
from .perception import Seen
from .pick import pick
from .robot import Skill, wait

ABOVE_M = 0.10
RELEASE_M = 0.005                       # the block is let go this far above the table
SLOT_TOL_M = 0.05
REPAIRS = 2
SPEED_DOWN = 0.10


def place(kit: Kit, slot: int) -> Skill:
    """Put the held block on a drop slot (0, 1, 2). The robot stands at the drop table's stop point, arm tucked."""
    r = kit.robot
    if not r.carrying:
        raise Stop("place", "no block in the hand")
    block = r.carrying
    for n in range(REPAIRS + 1):
        try:
            yield from _put_down(kit, slot)
            seen, why = yield from _inspect(kit, slot, block)
        except Trouble as e:
            raise Stop("place", str(e)) from e
        if not why:
            yield from _fold(kit)
            return seen
        if n == REPAIRS or seen is None:
            break
        kit.say("retry", f"placing again: {why}")
        table = kit.house.surfaces[DROP]
        yield from pick(kit, table, (yield from confirm(kit, table, seen)))
        yield from _fold(kit)
    raise Stop("place", why)


def _fold(kit: Kit) -> Skill:
    try:
        yield from tuck(kit)
    except Trouble as e:
        raise Stop("place", str(e)) from e


def release_hand(kit: Kit, slot: int) -> Hand:
    """The hand pose at which the held block is just above the slot, from where the robot stands now."""
    r, table = kit.robot, kit.house.surfaces[DROP]
    x, y = from_map(r.pose, *kit.house.drop_slots[slot])
    way = Hand(0, 0, 0, 0.0, r.grip_tilt)
    at = np.array([x, y, table.height + kit.house.block_size / 2 + RELEASE_M]) - way.rot @ r.grip[0]
    return Hand(*map(float, at), 0.0, r.grip_tilt)


def _put_down(kit: Kit, slot: int) -> Skill:
    table = kit.house.surfaces[DROP]
    left = to_robot(table, *kit.house.drop_slots[slot])[1]
    room = side_room(kit.house, table)
    yield from shift(kit, table, min(max(left, room[0]), room[1]))
    down = release_hand(kit, slot)
    yield from reach(kit, down.up(ABOVE_M))
    yield from line(kit, down, SPEED_DOWN, check=False)           # the block nearly touches the table on purpose
    yield from wait(0.1)
    kit.robot.carrying = None
    yield from fingers(kit, closed=False)
    yield from line(kit, down.up(ABOVE_M), check=False)


def _inspect(kit: Kit, slot: int, block: str) -> Skill:
    """Look at the slot twice. Returns what was seen and why it is not good ('' if it is)."""
    table = kit.house.surfaces[DROP]
    want = kit.house.drop_slots[slot]
    x, y = from_map(kit.robot.pose, *want)
    yield from line(kit, look_hand(table, x, x, y))
    seen: list[Seen] = []
    for _ in range(2):
        here = [s for s in (yield from take(kit, table)) if s.block == block]
        if not here:
            return None, "the block is not on the drop table"
        seen.append(here[0])
    last = seen[-1]
    if not all(s.whole for s in seen):
        return last, "the block does not lie flat"
    if math.hypot(last.x - want[0], last.y - want[1]) > SLOT_TOL_M:
        return last, "the block is not on its slot"
    if math.hypot(seen[0].x - last.x, seen[0].y - last.y) > 0.002:
        return last, "the block is still moving"
    return last, ""
