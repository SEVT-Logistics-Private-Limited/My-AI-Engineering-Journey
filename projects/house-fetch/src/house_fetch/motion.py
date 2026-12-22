"""Moving the arm: every movement is worked out and checked against the known house before it starts."""

from __future__ import annotations

import math
from itertools import pairwise

import numpy as np

from . import limits
from .arm import READY, TUCK, Hand
from .failures import CannotMove
from .kit import Held, Kit
from .robot import Skill

STEP_RAD = math.radians(1.5)            # joint paths are checked this finely
STEP_M = 0.01                           # hand lines too
RAMP_S = 0.2
JOINT_JUMP = math.radians(15)           # more than this between two points 1 cm apart is a flip, not a line
ARRIVED_RAD, ARRIVED_SPEED = math.radians(0.25), math.radians(1.0)
ARRIVE_LIMIT_S = 2.0
# Ways round when the straight joint path would touch something, tried in this order.
VIA = (READY, READY + [0, -0.45, 0, -0.35, 0, 0.0, 0], READY + [0, -0.8, 0, -0.9, 0, 0.3, 0])

RETREAT_X, RETREAT_TILT = 0.26, math.radians(30)      # close to the body and clear of a counter edge: tests/test_arm.py


def hand_now(kit: Kit) -> Hand | None:
    """The hand pose of the commanded joints, if the fingers close level; None in any other posture."""
    p, rot = kit.robot.arm.fk(kit.robot.q)
    if abs(rot[2, 0]) > 0.02:
        return None
    return Hand(*map(float, p), math.atan2(-rot[0, 0], rot[1, 0]), math.acos(min(1.0, max(-1.0, -rot[2, 2]))))


def held(kit: Kit) -> Held | None:
    """The carried block as the robot remembers gripping it."""
    r = kit.robot
    return (r.carrying, *r.grip) if r.carrying else None


def joint_line(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    n = max(1, math.ceil(float(np.abs(b - a).max()) / STEP_RAD))
    return a + (b - a) * np.linspace(0, 1, n + 1)[:, None]


def free(kit: Kit, path: np.ndarray, base: np.ndarray | None = None) -> str | None:
    """The first thing a joint path would touch, or None."""
    base, block = kit.robot.pose if base is None else base, held(kit)
    return next((c for q in path if (c := kit.check.clash(base, q, block))), None)


def joint_path(kit: Kit, start: np.ndarray, goal: np.ndarray, base: np.ndarray | None = None) -> np.ndarray:
    """A checked joint path, straight if possible. Raises ``CannotMove``."""
    reason = free(kit, path := joint_line(start, goal), base)
    if reason is None:
        return path
    for via in VIA:
        path = np.vstack([joint_line(start, via), joint_line(via, goal)[1:]])
        if free(kit, path, base) is None:
            return path
    raise CannotMove(f"the arm would touch {reason}")


def hand_line(kit: Kit, start: np.ndarray, a: Hand, b: Hand, base: np.ndarray | None = None,
              check: bool = True) -> np.ndarray:
    """Joints along a straight line of the hand, from joints ``start`` at pose ``a``. Raises ``CannotMove``."""
    n = max(2, math.ceil(float(np.linalg.norm(b.pos - a.pos)) / STEP_M),
            math.ceil(abs(b.yaw - a.yaw) / math.radians(5)), math.ceil(abs(b.tilt - a.tilt) / math.radians(5)))
    path = [np.asarray(start, float)]
    for i in range(1, n + 1):
        q = kit.robot.arm.descend(a.toward(b, i / n), path[-1])
        if q is None:
            raise CannotMove(f"out of the arm's reach at ({b.x:.2f}, {b.y:.2f}, {b.z:.2f})")
        if np.abs(q - path[-1]).max() > JOINT_JUMP:
            raise CannotMove("the arm would have to flip over")
        path.append(q)
    out = np.array(path)
    if check and (touch := free(kit, out[1:], base)):
        raise CannotMove(f"the arm would touch {touch}")
    return out


def play(kit: Kit, path: np.ndarray, speed: float = limits.HAND_SPEED) -> Skill:
    """Move along a joint path: hand at most ``speed``, joints within their limit, soft at both ends."""
    r = kit.robot
    r.halt()
    while r.moving():                                             # ends: the brakes always win
        yield
    if len(path) > 1:
        hands = np.array([r.arm.fk(q)[0] for q in path])
        need = [max(float(np.linalg.norm(p1 - p0)) / speed, float(np.abs(q1 - q0).max()) / limits.JOINT_SPEED)
                for (p0, p1), (q0, q1) in zip(pairwise(hands), pairwise(path), strict=True)]
        when = np.r_[0.0, np.cumsum(need)] * 1.01
        total, t, rate = when[-1], 0.0, 0.0
        while t < total:
            rate = min(1.0, rate + limits.TICK_S / RAMP_S, max(0.1, math.sqrt(2 * (total - t) / RAMP_S)))
            t = min(total, t + rate * limits.TICK_S)
            i = min(int(np.searchsorted(when, t, side="right")) - 1, len(path) - 2)
            span = when[i + 1] - when[i]
            u = (t - when[i]) / span if span > 1e-9 else 1.0
            r.arm_to(path[i] + min(u, 1.0) * (path[i + 1] - path[i]))
            yield
    r.arm_to(path[-1])
    for _ in range(round(ARRIVE_LIMIT_S / limits.TICK_S)):
        yield
        slow = np.abs(kit.world.data.qvel[kit.world.arm_v]).max() < ARRIVED_SPEED
        if slow and np.abs(r.joints() - path[-1]).max() < ARRIVED_RAD and np.abs(r.q - path[-1]).max() < 1e-9:
            return
    raise CannotMove("the arm did not arrive")


def reach(kit: Kit, hand: Hand, speed: float = 2 * limits.HAND_SPEED) -> Skill:
    """Go to a hand pose by the shortest joint path that touches nothing."""
    r = kit.robot
    q = r.arm.solve(hand, r.q)
    if q is None:
        raise CannotMove(f"out of the arm's reach at ({hand.x:.2f}, {hand.y:.2f}, {hand.z:.2f})")
    yield from play(kit, joint_path(kit, r.q, q), speed)
    r.hand = hand


def line(kit: Kit, hand: Hand, speed: float = limits.HAND_SPEED, check: bool = True) -> Skill:
    """Move the hand in a straight line from where it was last told to be."""
    r = kit.robot
    if r.hand is None:
        raise CannotMove("the hand has no starting pose")
    path = hand_line(kit, r.q, r.hand, hand, check=check)
    yield from play(kit, path, speed)
    r.hand = hand


def tuck(kit: Kit) -> Skill:
    """Fold the arm over the base, ready to drive."""
    r = kit.robot
    if r.tucked():
        return
    try:
        path = joint_path(kit, r.q, TUCK)
    except CannotMove:                                             # behind a high edge: first straight back over it
        now = hand_now(kit)
        if now is None:
            raise
        near = Hand(RETREAT_X, 0.0, now.z, 0.0, max(now.tilt, RETREAT_TILT))
        back = hand_line(kit, r.q, now, near)
        path = np.vstack([back, joint_path(kit, back[-1], TUCK)[1:]])
    yield from play(kit, path, 2 * limits.HAND_SPEED)
    r.arm_to(TUCK)
    r.hand = None
    yield
    if not r.tucked():
        raise CannotMove("the arm did not fold")


def fingers(kit: Kit, closed: bool) -> Skill:
    """Open or close, and wait until the fingers have stopped."""
    r = kit.robot
    r.fingers(1.0 if closed else 0.0)
    last, still = None, 0
    for _ in range(100):
        yield
        gap = r.finger_gap()
        still = still + 1 if last is not None and abs(gap - last) < 2e-5 and abs(r.finger - r.finger_want) < 1e-9 else 0
        last = gap
        if still >= 5:
            return
    raise CannotMove("the fingers did not come to rest")
