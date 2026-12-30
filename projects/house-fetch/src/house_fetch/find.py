"""Finding a block. The camera on the ceiling of a room says on which surface it lies, and where. There the robot looks with the
camera on its wrist, lines the base up with what it sees, and looks three times more.

Base moves here are short and straight at 0.1 m/s without turning, with the arm held high in its look pose.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass, replace
from functools import cache
from itertools import product

import numpy as np

from . import base, limits
from .arm import Hand
from .failures import CannotMove, Stop
from .house import BLOCK_M, HALF_M, House, Surface, side_room, to_robot
from .kit import Kit, from_map, to_map
from .motion import free, hand_line, joint_path, line, reach
from .perception import MIN_PIXELS_ABOVE, Seen, agree, detect
from .robot import Skill, labelled, wait
from .world import fold_quarter

# The wrist camera in the hand's own axes (closing, second, pointing): where it sits, from the robot model.
EYE = np.array([0.0, 0.0564, -0.1230])
HALF_FOV = math.radians(41.838 / 2)
MARGIN_M = 0.03                         # a turned block reaches 2.8 cm from its centre
ROWS = (10, 205)                        # picture rows used: below them are the fingers
COLS = 150                              # columns used on each side of the middle
SETTLE_S = 0.2
BEST_AHEAD_M = 0.38                     # where the hand likes to be when looking
LIFT_M = 0.10
BACK_M = 0.12, 0.08                     # stand back this far before moving in; less where the arm reaches no higher
SPARE_M = 0.01                          # extra clearance when choosing where to stand
WRONG_M = 0.03                          # a block may seem to lie this far outside its area: the robot is a little wrong about its own place
AIM_FLOOR_M = 0.60                      # nothing stands between robot and block on the floor: roll closer than the stop point


@cache
def footprint(surface: Surface) -> tuple[float, float, float]:
    """What a look sees at block-top height: nearest and furthest distance ahead of the hand, and half the width."""
    hand = Hand(0.0, 0.0, surface.height + HALF_M + surface.look_height, 0.0, surface.look_tilt)
    rot, f = hand.rot, 120 / math.tan(HALF_FOV)
    eye = hand.pos + rot @ EYE
    # camera axes in the hand: right = -closing, up = second, backwards = -pointing
    axes = rot @ np.diag([-1.0, 1.0, -1.0])
    ahead, width = [], []
    for row in ROWS:
        ray = axes @ np.array([COLS / f, -(row + 0.5 - 120) / f, -1.0])
        t = (surface.height + BLOCK_M - eye[2]) / ray[2]
        ahead.append(float(eye[0] + t * ray[0]))
        width.append(float(abs(t * ray[1])))
    return ahead[1], ahead[0], min(width)


@dataclass(frozen=True)
class Look:
    slide: float                        # base, left of the stop point
    left: float                         # hand, left of the robot's middle


def looks(kit: Kit, surface: Surface) -> list[Look]:
    """Where to stand to see every allowed block position, as few times as possible."""
    side = [to_robot(surface, x, y)[1] for x in surface.spawn[::2] for y in surface.spawn[1::2]]
    lo, hi = min(side), max(side)
    half = footprint(surface)[2] - MARGIN_M
    n = max(1, math.ceil((hi - lo) / (2 * half) - 1e-9))
    middles = [lo + (hi - lo) * (2 * i + 1) / (2 * n) for i in range(n)]
    return [in_front_of(kit.house, surface, m) for m in middles]


def in_front_of(house: House, surface: Surface, left: float) -> Look:
    """Stand right in front of what is this far left of the stop point. The hand reaches over where something is in the way."""
    room = side_room(house, surface)
    slide = min(max(left, room[0]), room[1])
    return Look(slide, left - slide)


def look_hand(surface: Surface, near: float, far: float, left: float) -> Hand:
    """The look pose that sees everything from ``near`` to ``far`` ahead of the robot."""
    f0, f1, _ = footprint(surface)
    x = min(max(BEST_AHEAD_M, far + MARGIN_M - f1), near - MARGIN_M - f0)
    return Hand(x, left, surface.height + HALF_M + surface.look_height, 0.0, surface.look_tilt)


def stand(surface: Surface, slide: float, ahead: float = 0.0) -> tuple[float, float, float]:
    """The base pose this far left of and beyond a surface's stop point."""
    x, y = to_map(np.array([*surface.approach, surface.heading]), ahead, slide)
    return x, y, surface.heading


def shift(kit: Kit, surface: Surface, slide: float, ahead: float = 0.0) -> Skill:
    x, y, th = stand(surface, slide, ahead)
    if math.hypot(x - kit.robot.pose[0], y - kit.robot.pose[1]) > 0.003:
        yield from base.straight(kit.robot, x, y, th if kit.robot.tucked() else float(kit.robot.pose[2]))


def take(kit: Kit, surface: Surface) -> Skill:
    yield from wait(SETTLE_S)
    return detect(kit.camera.take(), surface.height)


def on_surface(surface: Surface, seen: Seen) -> bool:
    b = surface.box
    return b[0] - WRONG_M < seen.x < b[2] + WRONG_M and b[1] - WRONG_M < seen.y < b[3] + WRONG_M


def from_above(kit: Kit, room: str, surfaces: list[Surface]) -> list[tuple[Surface, Seen]]:
    """What the camera on the ceiling sees: the blocks on these surfaces of a room. The robot does not move for it."""
    picture = kit.ceiling.look(room)
    return [(s, seen) for s in surfaces for seen in detect(picture, s.height, MIN_PIXELS_ABOVE) if on_surface(s, seen)]


def find(kit: Kit, surface: Surface, above: Seen | None = None) -> Skill:
    """Look along the surface, first where the camera above saw a block. Returns the block that is there (``Seen``, agreed by
    three looks), or None."""
    r = kit.robot
    ahead = [to_robot(surface, x, y)[0] for x in surface.spawn[::2] for y in surface.spawn[1::2]]
    plan = looks(kit, surface)
    now = from_map(np.array([*surface.approach, surface.heading]), r.pose[0], r.pose[1])[1]
    if abs(plan[-1].slide - now) < abs(plan[0].slide - now):
        plan = plan[::-1]
    if above:
        plan = [in_front_of(kit.house, surface, to_robot(surface, above.x, above.y)[1]), *plan]
    if not r.tucked() and r.hand is None:
        raise Stop("perception", "the arm is neither folded nor in a known place")
    first = None
    for i, look in enumerate(plan):
        yield from labelled("alignment", shift(kit, surface, look.slide))
        go = reach if i == 0 else line
        yield from labelled("perception", go(kit, look_hand(surface, min(ahead), max(ahead), look.left)))
        seen = [s for s in (yield from take(kit, surface)) if on_surface(surface, s)]
        if seen:
            first = max(seen, key=lambda s: (s.whole, s.pixels))
            break
    if first is None:
        return None
    return (yield from confirm(kit, surface, first))


def confirm(kit: Kit, surface: Surface, guess: Seen) -> Skill:
    """Line up with a block seen once and measure it: three looks that agree. Two tries."""
    for _ in range(2):
        place = stance(kit, surface, guess)
        yield from labelled("perception", _draw_in(kit, surface, np.array(stand(surface, *place)), guess))
        yield from labelled("alignment", shift(kit, surface, *place))
        x, y = from_map(kit.robot.pose, guess.x, guess.y)
        got = []
        for d in (0.02, -0.02, 0.0):                               # the last one right above it: the pick starts there
            yield from labelled("perception", line(kit, look_hand(surface, x, x, y + d)))
            same = [s for s in (yield from take(kit, surface)) if s.block == guess.block]
            got += same[:1]
        if len(got) == 3 and (seen := agree(got)):
            return seen
        whole = [s for s in got if s.whole]
        kit.say("retry", "the looks do not agree, looking again")
        guess = whole[0] if whole else guess
    raise Stop("perception", "three looks at the block do not agree")


def _draw_in(kit: Kit, surface: Surface, pose: np.ndarray, guess: Seen) -> Skill:
    """The base moves with the arm out. If the hand, as it is now, would come close to something at the next base pose, it first
    goes to where it will look from there: beside a bed it was still far out from the first look (H46)."""
    with kit.check.keeping(kit.check.clearance + SPARE_M):
        close = free(kit, kit.robot.q[None], pose)
    if close:
        x, y = from_map(pose, guess.x, guess.y)
        yield from line(kit, look_hand(surface, x, x, y))


# -- how to stand and grip ---------------------------------------------------------------------------------------------

def grips(surface: Surface, pose: np.ndarray, seen: Seen) -> Iterator[Hand]:
    """Hand poses that would grip the block from a base pose, the least turned one first. A cube can be held four ways: the
    camera on the wrist then points another way, which matters beside a bed (H27)."""
    x, y = from_map(pose, seen.x, seen.y)
    yaw = fold_quarter(seen.yaw - pose[2])
    straight = Hand(x, y, surface.height + surface.grip_height, yaw, surface.tilt)
    for turns in (0, -1, 1, 2):
        yield replace(straight, yaw=yaw + turns * math.copysign(math.pi / 2, yaw))


def lifts(grip: Hand) -> Iterator[Hand]:
    """Straight up; at the edge of the arm's reach also a little toward the robot."""
    for back in (0.0, 0.03, 0.06):
        yield replace(grip.up(LIFT_M), x=grip.x - back)


def grip_paths(kit: Kit, surface: Surface, pose: np.ndarray, seen: Seen, q: np.ndarray,
               check: bool = True) -> tuple[Hand, np.ndarray, np.ndarray, Hand, np.ndarray] | None:
    """A complete way to pick from this base pose: (grip, joints to stand back, joints in, lift, joints up), or None."""
    for grip, far in product(grips(surface, pose, seen), BACK_M):
        back = grip.back(far)
        q0 = kit.robot.arm.solve(back, q)
        if q0 is None:
            continue
        try:
            there = joint_path(kit, q, q0, pose) if check else np.array([q0])
            into = hand_line(kit, q0, back, grip, pose, check=check)
        except CannotMove:
            continue
        for lift in lifts(grip):
            try:
                return grip, there, into, lift, hand_line(kit, into[-1], grip, lift, pose, check, closed=True)
            except CannotMove:
                continue
    return None


def stance(kit: Kit, surface: Surface, seen: Seen) -> tuple[float, float]:
    """Where to stand for picking a block: (slide, ahead) of the stop point.

    Square in front of it if the arm can do it from there; up to 12 cm beside it when it lies turned at the edge of the
    arm's reach. The pick must work with room to spare: the robot will stand a little differently (H27)."""
    f, left = to_robot(surface, seen.x, seen.y)
    ahead = max(0.0, f - AIM_FLOOR_M) if surface.height == 0 else 0.0
    room = side_room(kit.house, surface)
    yaw = fold_quarter(seen.yaw - surface.heading)
    side = math.copysign(1.0, yaw) if yaw else 1.0
    for spare in (SPARE_M, 0.0):
        with kit.check.keeping(kit.check.clearance + spare):
            for offset in (0.0, 0.05 * side, 0.10 * side, -0.05 * side, -0.10 * side):
                slide = min(max(left - offset, room[0]), room[1])
                if abs(left - slide) > limits.ARM_SIDE_M + WRONG_M:     # H60
                    continue
                pose = np.array(stand(surface, slide, ahead))
                x, y = from_map(pose, seen.x, seen.y)
                q = kit.robot.arm.solve(look_hand(surface, x, x, y))
                if q is not None and free(kit, q[None], pose) is None and grip_paths(kit, surface, pose, seen, q):
                    return slide, ahead
    raise Stop("alignment", f"no place to stand from which the block at ({seen.x:.2f}, {seen.y:.2f}) can be picked")
