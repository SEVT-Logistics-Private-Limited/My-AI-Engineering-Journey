"""Picking: stand back, move in, close, lift, and check the grip three ways. At most three tries, each with a fresh look."""

from __future__ import annotations

import numpy as np

from . import limits
from .arm import Hand
from .failures import Lost, Stop, Touched, Trouble
from .find import confirm, grip_paths
from .house import HALF_M, Surface
from .kit import Kit
from .motion import fingers, hand_now, line, play
from .perception import Seen, held_block
from .robot import Skill, wait

TRIES = 3
SPEED_IN = 0.10
SPEED_LIFT = 0.15


def pick(kit: Kit, surface: Surface, seen: Seen) -> Skill:
    """Pick the block that ``find`` measured. Afterwards ``robot.carrying`` names it. Raises ``Stop('grasp')``."""
    why = ""
    for n in range(TRIES):
        if n:
            kit.say("retry", f"grip {n} failed ({why}), looking again")
            seen = yield from confirm(kit, surface, seen)
        try:
            why = yield from _once(kit, surface, seen)
        except Touched as e:
            raise Stop("grasp", f"contact: {e}") from e
        except Trouble as e:
            raise Stop("grasp", str(e)) from e
        if not why:
            return
    raise Stop("grasp", f"{TRIES} tries failed: {why}")


def _once(kit: Kit, surface: Surface, seen: Seen) -> Skill:
    """One try. Returns why it failed, or '' with the block held."""
    r = kit.robot
    plan = grip_paths(kit, surface, r.pose.copy(), seen, r.q)
    if plan is None:
        return "the arm cannot reach the block safely from here"      # the next look lines up again first
    grip, there, into, lift, up = plan
    look = r.hand
    yield from fingers(kit, closed=False)
    yield from play(kit, there)
    yield from play(kit, into, SPEED_IN)
    r.hand = grip
    yield from fingers(kit, closed=True)
    if not r.gripping():
        gap = 1000 * r.finger_gap()
        yield from _let_go(kit, grip, look)
        return f"finger gap {gap:.0f} mm"
    r.grip = grip_in_hand(surface, seen, grip)
    r.grip_tilt = grip.tilt
    r.carrying = seen.block
    try:
        yield from play(kit, up, SPEED_LIFT)
        r.hand = lift
        yield from wait(0.1)
    except Lost as e:
        r.hand = hand_now(kit)
        yield from _let_go(kit, r.hand, look)
        return str(e)
    if held_block(kit.camera.take()) != seen.block:
        r.carrying = None
        yield from _let_go(kit, lift, look)
        return "the block is not seen between the fingers"
    return ""


def grip_in_hand(surface: Surface, seen: Seen, grip: Hand) -> tuple[np.ndarray, np.ndarray]:
    """The block relative to the grip point when it was gripped lying flat."""
    down = np.array([0.0, 0.0, surface.height + HALF_M - grip.z])
    return grip.rot.T @ down, grip.rot.T @ Hand(0, 0, 0, grip.yaw).rot


def _let_go(kit: Kit, hand: Hand, look: Hand | None) -> Skill:
    """Open the fingers and go back up to the look pose."""
    yield from fingers(kit, closed=False)
    kit.robot.hand = hand
    if look is not None:
        yield from line(kit, look, limits.HAND_SPEED)
