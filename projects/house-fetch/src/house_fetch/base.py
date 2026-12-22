"""Driving: follow a route with the arm tucked, then the last centimetres straight, square to the surface."""

from __future__ import annotations

import math

import numpy as np

from . import limits
from .failures import Stop
from .house import Surface
from .nav import ACCEL_ALONG, Map, NoRoute, Path
from .robot import Robot, Skill, wrap
from .where import FRESH_M

GAIN = 2.5                              # 1/s: how fast a position error is driven out
TURN_GAIN = 3.0
OFF_PATH_M = 0.05                       # further than this from the moving target: the target slows down and waits
TURN_IN_M = 0.8                         # start turning to the final heading this far before the end
ARRIVED_M, ARRIVED_TURN = 0.002, math.radians(0.2)
SETTLE_LIMIT_S = 12.0
LOOK_AHEAD_M = 0.25
SURE = 2 / 3                            # of three standard deviations: with every marker in place the gap is always larger
LOST_M, LOST_ROOM_M = 0.15, 0.30        # Stage 3: less sure than this it does not set off; more room than this is enough to turn
LOOK_AROUND = math.radians(40)          # per second


def steer(robot: Robot, x: float, y: float, heading: float, vx: float = 0.0, vy: float = 0.0, top: float = 1.0) -> float:
    """Ask for the velocity that follows a moving target. Returns the distance to it."""
    ex, ey = x - robot.pose[0], y - robot.pose[1]
    vx, vy = vx + GAIN * ex, vy + GAIN * ey
    speed = math.hypot(vx, vy)
    if speed > top:
        vx, vy = vx * top / speed, vy * top / speed
    turn = TURN_GAIN * wrap(heading - robot.pose[2])
    robot.drive(vx, vy, turn)
    return math.hypot(ex, ey)


def need_tucked(robot: Robot) -> None:
    if not robot.tucked():
        raise Stop("navigation", "the arm is not tucked")


def sure_enough(robot: Robot, house_map: Map) -> None:
    """Stage 3: never drive on where the robot may be further from its place than the nearest thing is from the robot."""
    if robot.where and (off := SURE * robot.where.unsure()) > float(house_map.gaps(robot.pose[None])[0]):
        robot.freeze()
        raise Stop("navigation", f"sure of its place only to {100 * off:.0f} cm here: no floor marker seen for {robot.where.blind:.0f} m")


def follow(robot: Robot, path: Path, heading: float, house_map: Map | None = None) -> Skill:
    """Drive along a path, facing the way it goes, and end at ``heading``. False if it made no progress for 3 s."""
    need_tucked(robot)
    s, best, still, face = 0.0, math.inf, 0.0, robot.pose[2]
    settle, v, dv, ending = 0.0, 0.0, ACCEL_ALONG * limits.TICK_S, False
    while True:
        p, _, allowed = path.at(s)
        behind = math.hypot(p[0] - robot.pose[0], p[1] - robot.pose[1])
        if s < path.length:                                        # the target keeps to the acceleration limit too
            v = max(v - dv, 0.0) if behind > OFF_PATH_M else min(max(allowed, 0.02), v + dv)
            s = min(path.length, s + v * limits.TICK_S)
        else:
            v = 0.0
        p, along, _ = path.at(s)
        if path.length - s < TURN_IN_M:
            face = heading
        elif np.any(ahead := path.at(s + LOOK_AHEAD_M)[0] - p):
            face = math.atan2(ahead[1], ahead[0])
        steer(robot, p[0], p[1], face, v * along[0], v * along[1])
        yield
        if house_map:
            sure_enough(robot, house_map)
        # Progress is measured along the route: on a good way out of a room the goal itself gets further away for a while.
        # The target waits for a robot that falls behind, so a blocked robot makes no progress here either.
        left = path.length - s
        if s >= path.length:
            if not ending:
                ending, best = True, math.inf
            left = math.hypot(path.xy[-1, 0] - robot.pose[0], path.xy[-1, 1] - robot.pose[1]) \
                + 0.2 * abs(wrap(heading - robot.pose[2]))
            if arrived(robot, path.xy[-1, 0], path.xy[-1, 1], heading):
                robot.halt()
                return True
            settle += limits.TICK_S
            if settle > SETTLE_LIMIT_S:
                robot.halt()
                return False
        still = 0.0 if left < best - 0.005 else still + limits.TICK_S
        best = min(best, left)
        if still >= limits.STUCK_S:
            robot.halt()
            return False


def arrived(robot: Robot, x: float, y: float, heading: float) -> bool:
    return bool(math.hypot(x - robot.pose[0], y - robot.pose[1]) < ARRIVED_M
                and abs(wrap(heading - robot.pose[2])) < ARRIVED_TURN
                and math.hypot(robot.velocity[0], robot.velocity[1]) < 0.01)


def straight(robot: Robot, x: float, y: float, heading: float, label: str = "alignment",
             top: float = limits.SPEED_FINAL) -> Skill:
    """A short straight move that keeps its heading, at most ``top`` fast. With the arm out the robot may not turn, so then
    the heading it has is the heading it keeps."""
    may_turn = robot.tucked()
    start = robot.pose[:2].copy()
    dx, dy = x - start[0], y - start[1]
    length, s = math.hypot(dx, dy), 0.0
    limit = 3.0 + length / top * 2 + 2.0
    v = 0.0
    waited = 0.0
    while True:
        v = min(top, v + ACCEL_ALONG * limits.TICK_S, math.sqrt(2 * ACCEL_ALONG * max(length - s, 0.0)))
        s = min(length, s + max(v, 0.002) * limits.TICK_S)
        k = s / length if length > 1e-9 else 1.0
        u = (dx / length, dy / length) if length > 1e-9 else (0.0, 0.0)
        go = v if s < length else 0.0
        if not may_turn:
            heading = float(robot.pose[2])
        steer(robot, start[0] + k * dx, start[1] + k * dy, heading, go * u[0], go * u[1], top)
        yield
        if s >= length and arrived(robot, x, y, heading if may_turn else float(robot.pose[2])):
            robot.halt()
            return
        waited += limits.TICK_S
        if waited > limit:
            robot.halt()
            raise Stop(label, f"did not reach ({x:.2f}, {y:.2f}) in {limit:.0f} s")


def go_to(robot: Robot, house_map: Map, goal: tuple[float, float], heading: float) -> Skill:
    """Drive to a free point of the map: plan, follow; if stuck, plan once more, then stop."""
    need_tucked(robot)
    top = limits.SPEED_CARRY if robot.carrying else limits.SPEED_EMPTY
    for _ in range(2):
        here = (float(robot.pose[0]), float(robot.pose[1]))
        try:
            for out in house_map.way_out(robot.pose):              # standing at a surface: first straight back out
                yield from straight(robot, *out, float(robot.pose[2]), "navigation")
                here = out
            path = house_map.route(here, goal, top)
        except NoRoute as e:
            raise Stop("navigation", str(e)) from e
        if (yield from follow(robot, path, heading, house_map)):
            return
    raise Stop("navigation", "no progress, also after planning again")


def look_around(robot: Robot, house_map: Map) -> Skill:
    """Stage 3, after a person has driven: too unsure of its place to drive alone, so turn on the spot until a floor marker
    is read. False: none in sight, or no room to turn."""
    w = robot.where
    if w is None or w.unsure() < LOST_M:
        return True
    need_tucked(robot)
    x, y, start = map(float, robot.pose)
    room = house_map.gaps(np.array([[x, y, start + a] for a in np.linspace(0, math.pi / 2, 12)])).min()
    if room < min(w.unsure(), LOST_ROOM_M):
        return False
    turned = 0.0
    while w.unsure() >= LOST_M and turned < 2 * math.pi:
        before = float(robot.pose[2])
        robot.drive(0.0, 0.0, LOOK_AROUND)
        yield
        turned += abs(wrap(float(robot.pose[2]) - before))
    robot.halt()
    while robot.moving():
        yield
    return w.unsure() < LOST_M


def dock(robot: Robot, surface: Surface) -> Skill:
    """The last centimetres to a surface's stop point: straight, square to it, slowly."""
    yield from straight(robot, *surface.approach, surface.heading)


def go_near(robot: Robot, house_map: Map, surface: Surface) -> Skill:
    """Drive to the free point next to a surface. In Stage 3 also: go in only with a position just read from a marker."""
    yield from go_to(robot, house_map, house_map.park(surface), surface.heading)
    w = robot.where
    if w is None or w.blind <= FRESH_M:
        return
    for x, y, heading in w.reading_poses(surface.name):
        if house_map.is_free(x, y):
            yield from go_to(robot, house_map, (x, y), heading)
            yield from go_to(robot, house_map, house_map.park(surface), surface.heading)
            break
    if w.blind > FRESH_M:
        raise Stop("navigation", f"the floor marker of the {surface.name.replace('_', ' ')} was not seen")


def go_to_surface(robot: Robot, house_map: Map, surface: Surface) -> Skill:
    yield from go_near(robot, house_map, surface)
    yield from dock(robot, surface)
