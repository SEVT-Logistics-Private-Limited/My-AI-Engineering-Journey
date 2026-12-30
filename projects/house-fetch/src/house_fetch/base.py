"""Driving: follow a route with the arm tucked, then the last centimetres straight, square to the surface."""

from __future__ import annotations

import math

import numpy as np

from . import limits
from .failures import Stop
from .house import Surface
from .nav import ACCEL_ALONG, Map, NoRoute, Path
from .robot import Robot, Skill, wrap
from .where import FRESH_M, SURELY, Where

GAIN = 2.5                              # 1/s: how fast a position error is driven out
TURN_GAIN = 3.0
OFF_PATH_M = 0.05                       # further than this from the moving target: the target slows down and waits
TURN_IN_M = 0.8                         # start turning to the final heading this far before the end
ARRIVED_M, ARRIVED_TURN = 0.002, math.radians(0.2)
SETTLE_LIMIT_S = 12.0
LOOK_AHEAD_M = 0.25
CREEP = 0.02                            # m/s: the least speed of the moving target
# How near something may be: this share of three standard deviations and 1 cm. With every marker in place there is always 9 mm more.
SURE, SPARE_M = 2 / 3, 0.01
# Stage 3. Less sure of its place than this, now or after one more metre, the robot does not set off; more room than this is enough
# to turn; how much less sure it can get while it looks for a marker; and how far it goes for one.
LOST_M, LOST_SOON_M, LOST_ROOM_M, UNSURE_GROWS_M, FAR_SPOT_M = 0.06, 0.10, 0.30, 0.03, 2.5
TURN_SPARE_M = 0.025                    # and what it keeps from things while it turns to find one
# Across its corners the robot is 20 cm wider than straight on: it turns where, all it is unsure of included, this much is left.
TURN_ROOM_M, TURN_STEP_M, TURN_LAG_S, TURN_LOOKS = 0.02, 0.03, 0.25, 9
SPEED_UNTURNED = 0.2                    # while it drives out of a corner as it stands
# The plan's speeds, without and with a block: no faster until it faces the way it goes. Turned to the side it is wider, and its camera
# passes the floor markers without seeing them (H59).
TURNED, SPEED_TURNING = math.radians(30), (0.5, 0.3)
# This unsure, it stays where a person could turn it round to find a marker: with this much more room than what it is unsure of.
VERY_LOST_M, BY_HAND_M = 0.15, 0.025
NO_MARKER = "I lost my place and see no floor marker from here"
LOOK_AROUND = math.radians(40)          # per second
MARKER_SIDE_M = 0.25                    # driving up no further beside a surface's middle than this, the robot reads its marker on the way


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


def facing(path: Path, s: float, heading: float, now: float) -> float:
    """Which way the robot faces at this point of its route: the way it goes, and near the end the final heading."""
    if path.length - s < TURN_IN_M:
        return heading
    ahead = path.at(s + LOOK_AHEAD_M)[0] - path.at(s)[0]
    return math.atan2(ahead[1], ahead[0]) if np.any(ahead) else now


def coming(robot: Robot, path: Path, s: float, v: float, heading: float, far: np.ndarray, later: bool = False,
           ) -> tuple[np.ndarray, np.ndarray]:
    """The robot's poses when it has gone this much further at this speed: as it will be turned by then, and as it should be.
    ``later``: it does not turn yet."""
    a, top = float(robot.pose[2]), limits.TURN_CARRY if robot.carrying else limits.TURN_EMPTY
    at, face = np.array([path.at(s + f)[0] for f in far]), np.array([facing(path, s + f, heading, a) for f in far])
    left = (face - a + math.pi) % (2 * math.pi) - math.pi
    # It turns at full speed until its aim is near, then ever slower (``steer``).
    time, near = np.maximum(far / max(v, CREEP) - TURN_LAG_S, 0.0), top / TURN_GAIN
    slow = np.maximum(np.abs(left) - near, 0.0) / top
    ending = np.minimum(np.abs(left), near) * np.exp(-TURN_GAIN * np.maximum(time - slow, 0.0))
    still = np.where(time < slow, np.abs(left) - top * time, ending)
    return np.column_stack([at, face - (left if later else np.sign(left) * still)]), np.column_stack([at, face])


def turn_later(robot: Robot, house_map: Map | None, path: Path, s: float, face: float) -> bool:
    """Stage 3: is there no room to turn here, but more a little further on? Then the robot first drives there as it stands (H44)."""
    w, (x, y, a) = robot.where, robot.pose
    if w is None or house_map is None or abs(wrap(face - a)) < 0.02:
        return False
    at = np.array([(x, y), *(path.at(s + far)[0] for far in (0.1, 0.2, 0.3))])
    turns = a + np.linspace(0.0, wrap(face - a), TURN_LOOKS)
    room = house_map.gaps(np.column_stack([np.repeat(at, TURN_LOOKS, axis=0), np.tile(turns, len(at))])).reshape(len(at), -1).min(axis=1)
    return bool(room[0] < TURN_ROOM_M + w.unsure() and room[1:].max() > room[0] + 0.01)


def turned_first(robot: Robot, house_map: Map | None, path: Path, s: float, v: float, heading: float) -> float:
    """Stage 3: how fast the robot may go on, so that it has finished turning before it passes something closely (H43)."""
    w = robot.where
    if w is None or house_map is None:
        return math.inf
    far = np.arange(TURN_STEP_M, v * v / (2 * ACCEL_ALONG) + 4 * TURN_STEP_M, TURN_STEP_M)
    far = far[far < path.length - s + TURN_STEP_M]
    turning, turned = coming(robot, path, s, v, heading, far)
    rest = np.linspace(turning, turned, TURN_LOOKS)                 # half a turn puts a corner forward twice
    room, best = house_map.gaps(rest.reshape(-1, 3)).reshape(TURN_LOOKS, -1).min(axis=0), house_map.gaps(turned)
    close = (room < TURN_ROOM_M + w.unsure_then(turned)) & (best > room + 0.005)
    if not close.any():
        return math.inf
    return max(math.sqrt(2 * ACCEL_ALONG * max(far[np.argmax(close)] - 2 * TURN_STEP_M, 0.0)), CREEP / 4)


def must_stop(robot: Robot, house_map: Map, path: Path, s: float, v: float, heading: float, later: bool = False) -> str:
    """Stage 3: why the robot has to brake now, or ''. It never drives on to where it may be further from its place than the
    nearest thing is from the robot. Braking takes a while, so it looks that far ahead (H24), and at how unsure it will be there
    (H41). Very unsure, it does not go where there is no room to turn round (H44)."""
    w = robot.where
    if w is None:
        return ""
    brake, turn = v * v / (2 * ACCEL_ALONG), robot.velocity[2]
    x, y, a = robot.pose
    poses = [(x, y, a), (x, y, a + turn * abs(turn) / (2 * limits.TURN_ACCEL))]
    if brake > 0.01:
        poses += [*coming(robot, path, s, v, heading, np.array([brake / 2, brake]), later)[0]]
    off = SURE * w.unsure_then(np.array(poses)) + SPARE_M
    near = off > house_map.gaps(np.array(poses))
    if not near.any() and w.unsure() > VERY_LOST_M:
        x, y = path.at(s + brake)[0]
        off = w.room(w.unsure_then([(x, y, a)])) + BY_HAND_M
        near = off > _room_to_turn(house_map, x, y)
    return f"sure of its place only to {100 * off[near].max():.0f} cm here: no floor marker seen for {w.blind:.0f} m" if near.any() else ""


def follow(robot: Robot, path: Path, heading: float, house_map: Map | None = None) -> Skill:
    """Drive along a path, facing the way it goes, and end at ``heading``. False if it made no progress for 3 s."""
    need_tucked(robot)
    s, best, still, face = 0.0, math.inf, 0.0, robot.pose[2]
    settle, v, dv, ending, why = 0.0, 0.0, ACCEL_ALONG * limits.TICK_S, False, ""
    while True:
        p, _, allowed = path.at(s)
        behind = math.hypot(p[0] - robot.pose[0], p[1] - robot.pose[1])
        later = turn_later(robot, house_map, path, s, facing(path, s, heading, face))
        if s < path.length:                                        # the target keeps to the acceleration limit too
            if behind > OFF_PATH_M or why:
                v = max(v - dv, 0.0)
            else:
                go = min(max(allowed, CREEP), v + dv)
                most = SPEED_UNTURNED if later else turned_first(robot, house_map, path, s, v, heading)
                if abs(wrap(face - robot.pose[2])) > TURNED:
                    most = min(most, SPEED_TURNING[robot.carrying is not None])
                v = max(min(go, most), min(go, v - dv))
            s = min(path.length, s + v * limits.TICK_S)
        else:
            v = 0.0
        p, along, _ = path.at(s)
        face = facing(path, s, heading, face)
        steer(robot, p[0], p[1], float(robot.pose[2]) if later else face, v * along[0], v * along[1])
        yield
        if house_map:                                              # also while it brakes: slower may do, or it reads a marker (H58)
            why = must_stop(robot, house_map, path, s, v, heading, later)
        if why and v == 0.0:
            robot.halt()
            while robot.moving():
                yield
            raise Stop("navigation", why)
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
            path = house_map.route(here, goal, top, roomy=robot.where is not None)
        except NoRoute as e:
            raise Stop("navigation", str(e)) from e
        if (yield from follow(robot, path, heading, house_map)):
            return
    raise Stop("navigation", "no progress, also after planning again")


def find_place(robot: Robot, house_map: Map) -> Skill:
    """Stage 3, after a person has driven: too unsure of its place to set off alone. First it reads a floor marker: it turns on
    the spot until it sees one, or goes to where one is in sight (H24). Returns "" when sure, else why not."""
    w = robot.where
    if w is None or _sure_enough(w):
        return ""
    need_tucked(robot)
    if (yield from _look_around(robot, house_map)):
        return ""
    for x, y in _in_sight_of_markers(robot, house_map):            # sideways or back, without turning: there may be no room to
        yield from straight(robot, x, y, float(robot.pose[2]), "navigation", limits.SPEED_BLIND)
        if (yield from _look_around(robot, house_map)):
            return ""
    return NO_MARKER


def _sure_enough(w: Where) -> bool:
    x, y, a = w.x[:3]
    return w.unsure() < LOST_M and float(w.unsure_then([[x + math.cos(a), y + math.sin(a), a]])[0]) < LOST_SOON_M


def _room_to_turn(house_map: Map, x: float, y: float) -> float:
    return float(house_map.gaps(np.array([[x, y, a] for a in np.linspace(0, math.pi / 2, 12)])).min())


def _look_around(robot: Robot, house_map: Map) -> Skill:
    """Turn on the spot, toward the nearest marker, until one is read. False: none in sight, or no room to turn."""
    w, room = robot.where, _room_to_turn(house_map, *map(float, robot.pose[:2]))
    if (way := w.nearest()) is None or room < min(w.room(w.unsure()) + UNSURE_GROWS_M, LOST_ROOM_M):
        return False
    turned = 0.0
    while not _sure_enough(w) and turned < 2 * math.pi and SURELY * w.unsure() + TURN_SPARE_M <= room:    # turning costs, too (H41)
        before = float(robot.pose[2])
        robot.drive(0.0, 0.0, math.copysign(LOOK_AROUND, way))
        yield
        turned += abs(wrap(float(robot.pose[2]) - before))
    robot.halt()
    while robot.moving():
        yield
    return _sure_enough(w)


def _in_sight_of_markers(robot: Robot, house_map: Map) -> list[tuple[float, float]]:
    """The nearest spots, straight from here and clear of everything, from where a marker can be read. At most three, one for
    each marker."""
    w, (x0, y0, a), out = robot.where, map(float, robot.pose), []
    here = float(house_map.gaps(robot.pose[None])[0])              # it may stand closer to something than it should already
    for name in sorted({k.name for k in w.markers.values()}):
        spots = {(x, y) for x, y, _ in w.reading_poses(name)}
        for x, y in sorted(spots, key=lambda p: math.hypot(p[0] - x0, p[1] - y0)):
            if (far := math.hypot(x - x0, y - y0)) > FAR_SPOT_M:
                break
            way = np.array([(x0 + k * (x - x0), y0 + k * (y - y0), a) for k in np.linspace(0, 1, 2 + int(far / 0.05))[1:]])
            if (_room_to_turn(house_map, x, y) >= float(w.room(w.unsure_then(way[-1:]))[0]) + UNSURE_GROWS_M
                    and w.may_go(way, house_map.gaps(way), here, SPARE_M).all()):
                out.append((far, x, y))
                break
    return [(x, y) for _, x, y in sorted(out)[:3]]


def dock(robot: Robot, surface: Surface, slide: float = 0.0) -> Skill:
    """The last centimetres to a surface's stop point, or this far left of it: straight, square to the surface, slowly."""
    yield from straight(robot, *surface.stop(slide), surface.heading)


def go_near(robot: Robot, house_map: Map, surface: Surface, slide: float = 0.0) -> Skill:
    """Drive to the free point next to a surface, or to the left of there. In Stage 3 also: go in only with a position just read
    from a marker. The marker lies before the surface's middle, so it does not drive up too far beside that."""
    park = house_map.park(surface, min(max(slide, -MARKER_SIDE_M), MARKER_SIDE_M))
    yield from go_to(robot, house_map, park, surface.heading)
    w = robot.where
    if w is None or w.blind <= FRESH_M:
        return
    for x, y, heading in w.reading_poses(surface.name):
        if house_map.is_free(x, y):
            yield from go_to(robot, house_map, (x, y), heading)
            yield from go_to(robot, house_map, park, surface.heading)
            break
    if w.blind > FRESH_M:
        raise Stop("navigation", f"the floor marker of the {surface.name.replace('_', ' ')} was not seen")


def go_to_surface(robot: Robot, house_map: Map, surface: Surface) -> Skill:
    yield from go_near(robot, house_map, surface)
    yield from dock(robot, surface)
