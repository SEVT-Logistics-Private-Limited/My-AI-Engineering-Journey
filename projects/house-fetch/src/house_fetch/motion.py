"""Moving the arm: every movement is worked out and checked against the known house before it starts."""

from __future__ import annotations

import math
from dataclasses import replace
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
CATCH_UP = math.radians(8)              # per point of a hand line (H38)
ARRIVED_RAD, ARRIVED_SPEED = math.radians(0.25), math.radians(1.0)
ARRIVE_LIMIT_S = 2.0
REST_TICKS, REST_M = 10, 0.0002           # fingers that move less than this in 0.2 s have stopped; on a block they tremble by 0.1 mm (H22)
REST_LIMIT_S = 5.0                      # they slowly turn a block that stands askew into line: up to 4 s (H49)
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


def free(kit: Kit, path: np.ndarray, base: np.ndarray | None = None, closed: bool = False) -> str | None:
    """The first thing a joint path would touch, or None. ``closed``: the fingers will be closed on a block by then."""
    base, block = kit.robot.pose if base is None else base, held(kit)
    return next((c for q in path if (c := kit.check.clash(base, q, block, closed))), None)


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
              check: bool = True, closed: bool = False) -> np.ndarray:
    """Joints along a straight line of the hand, from joints ``start`` at pose ``a``. Raises ``CannotMove``."""
    n = max(2, math.ceil(float(np.linalg.norm(b.pos - a.pos)) / STEP_M),
            math.ceil(abs(b.yaw - a.yaw) / math.radians(5)), math.ceil(abs(b.tilt - a.tilt) / math.radians(5)))
    path = [np.asarray(start, float)]
    for i in range(1, n + 1):
        there = a.toward(b, i / n)
        q = kit.robot.arm.descend(there, path[-1])
        if q is None:
            raise CannotMove(f"out of the arm's reach at ({b.x:.2f}, {b.y:.2f}, {b.z:.2f})")
        if np.abs(q - path[-1]).max() > JOINT_JUMP:                # moved by hand, the elbow may lag behind: it catches up slowly
            q = kit.robot.arm.descend(there, path[-1], drift=CATCH_UP)
        if q is None or np.abs(q - path[-1]).max() > JOINT_JUMP:
            raise CannotMove("the arm would have to flip over")
        path.append(q)
    out = np.array(path)
    if check and (touch := free(kit, out[1:], base, closed)):
        raise CannotMove(f"the arm would touch {touch}")
    return out


def timed(kit: Kit, path: np.ndarray, speed: float) -> tuple[np.ndarray, np.ndarray]:
    """(time at top speed, allowed share of top speed) at every point of a joint path: slower where it bends."""
    hands = np.array([kit.robot.arm.fk(q)[0] for q in path])
    need = np.array([max(float(np.linalg.norm(p1 - p0)) / speed, float(np.abs(q1 - q0).max()) / limits.JOINT_SPEED, 1e-6)
                     for (p0, p1), (q0, q1) in zip(pairwise(hands), pairwise(path), strict=True)]) * 1.01
    when = np.r_[0.0, np.cumsum(need)]
    bend = np.abs(np.diff(np.diff(path, axis=0) / need[:, None], axis=0)).max(axis=1)
    rate = np.ones(len(path))
    rate[1:-1] = np.minimum(1.0, np.sqrt(limits.JOINT_ACCEL * (need[1:] + need[:-1]) / 2 / np.maximum(bend, 1e-9)))
    rate[0] = rate[-1] = 0.0
    for i in range(1, len(rate)):
        rate[i] = min(rate[i], math.sqrt(rate[i - 1] ** 2 + 2 * need[i - 1] / RAMP_S))
    for i in range(len(rate) - 2, -1, -1):
        rate[i] = min(rate[i], math.sqrt(rate[i + 1] ** 2 + 2 * need[i] / RAMP_S))
    return when, rate


def play(kit: Kit, path: np.ndarray, speed: float = limits.HAND_SPEED) -> Skill:
    """Move along a joint path: hand at most ``speed``, joints within their speed and acceleration limits."""
    r = kit.robot
    r.halt()
    while r.moving():                                             # ends: the brakes always win
        yield
    if len(path) > 1:
        when, rate = timed(kit, path, speed)
        total, t = when[-1], 0.0
        while t < total:
            i = min(int(np.searchsorted(when, t, side="right")) - 1, len(path) - 2)
            u = (t - when[i]) / (when[i + 1] - when[i])
            t = min(total, t + max(0.05, math.sqrt((1 - u) * rate[i] ** 2 + u * rate[i + 1] ** 2)) * limits.TICK_S)
            i = min(int(np.searchsorted(when, t, side="right")) - 1, len(path) - 2)
            u = (t - when[i]) / (when[i + 1] - when[i])
            r.arm_to(path[i] + min(u, 1.0) * (path[i + 1] - path[i]))
            yield
    r.arm_to(path[-1])
    for _ in range(round(ARRIVE_LIMIT_S / limits.TICK_S)):
        yield
        slow = np.abs(kit.world.data.qvel[kit.world.arm_v]).max() < ARRIVED_SPEED
        if slow and np.abs(r.joints() - path[-1]).max() < ARRIVED_RAD and np.abs(r.q - path[-1]).max() < 1e-9:
            return
    raise CannotMove("the arm did not arrive")


def reach(kit: Kit, hand: Hand) -> Skill:
    """Go to a hand pose by the shortest joint path that touches nothing."""
    r = kit.robot
    q = r.arm.solve(hand, r.q)
    if q is None:
        raise CannotMove(f"out of the arm's reach at ({hand.x:.2f}, {hand.y:.2f}, {hand.z:.2f})")
    yield from play(kit, joint_path(kit, r.q, q), kit.free_speed)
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
    yield from play(kit, _to_tuck(kit), kit.free_speed)
    r.arm_to(TUCK)
    r.hand = None
    yield
    if not r.tucked():
        raise CannotMove("the arm did not fold")


def _to_tuck(kit: Kit) -> np.ndarray:
    """A checked way to the folded arm. Behind a high edge: first straight back over it. Turning the hand on the way could flip
    the arm over: then with another tilt, or without turning (H38)."""
    try:
        return joint_path(kit, kit.robot.q, TUCK)
    except CannotMove as e:
        now, why = hand_now(kit), e
    if now is None:
        raise why
    near = Hand(RETREAT_X, 0.0, now.z, 0.0, max(now.tilt, RETREAT_TILT))
    for there in (near, replace(near, tilt=RETREAT_TILT), replace(near, yaw=now.yaw)):
        try:
            back = hand_line(kit, kit.robot.q, now, there)
            return np.vstack([back, joint_path(kit, back[-1], TUCK)[1:]])
        except CannotMove as e:
            why = e
    raise why


def fingers(kit: Kit, closed: bool) -> Skill:
    """Open or close, and wait until the fingers have stopped."""
    r = kit.robot
    r.fingers(1.0 if closed else 0.0)
    gaps: list[float] = []
    for _ in range(round(REST_LIMIT_S / limits.TICK_S)):
        yield
        gaps.append(r.finger_gap())
        last = gaps[-REST_TICKS:]
        if abs(r.finger - r.finger_want) < 1e-9 and len(last) == REST_TICKS and max(last) - min(last) < REST_M:
            return
    raise CannotMove("the fingers did not come to rest")
