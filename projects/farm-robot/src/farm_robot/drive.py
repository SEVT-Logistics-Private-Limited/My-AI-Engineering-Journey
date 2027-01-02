"""Driving in the field: the robot with its own limits for a lane, its place from floor markers whose numbers repeat, and the way
through the lanes. Beside the field House Fetch's driving code and limits hold."""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from house_fetch import limits
from house_fetch.arm import TUCK
from house_fetch.base import arrived, steer, straight
from house_fetch.camera import Picture
from house_fetch.failures import CannotMove, Stop
from house_fetch.nav import ACCEL_ALONG
from house_fetch.robot import TUCK_TOL, Robot, Skill, labelled, wait, wrap
from house_fetch.where import BESIDE, LOOK_AGAIN_TURN, Where, read

from .camera import FieldCamera
from .field import Plant
from .lanes import Leg
from .world import FieldWorld

CONFIG = Path(__file__).resolve().parents[2] / "config" / "robot.yaml"
NOT_THIS_MARKER_M = 0.5                 # a marker that seems further away than this from where it lies is another one
TURN_LIMIT_S, SETTLE_LIMIT_S = 12.0, 8.0
ARM_STILL, ARM_THERE, ARM_LIMIT_S = math.radians(1.0), math.radians(0.25), 2.0


class FieldWhere(Where):
    """The robot's estimate of its place. Only 50 different floor markers exist, so a number alone does not say which one it is."""

    def __init__(self, robot: FieldRobot, pose: tuple[float, float, float], seed: int):
        super().__init__(robot.world.house, pose, lambda: robot.floor, seed)
        s, turn = robot.settings["start"]["place"], math.radians(robot.settings["start"]["turn_deg"])
        self.p[:3, :3] = np.diag([s * s, s * s, turn * turn])
        self.floor = robot.settings["floor"]
        self.markers = {}                                       # number -> the marker that is meant: set by ``look``
        self.same: dict[int, list] = {}
        for k in robot.world.field.markers:
            self.same.setdefault(k.id, []).append(k)

    def _expected(self) -> bool:
        """Is a marker where this camera can read it, and has the robot moved since its last picture?"""
        (near, far), every = (self.floor[k] for k in ("reads", "every"))
        d, (x, y, a) = self.spots - self.x[:2], self.x[:3] - self.last_look
        if math.hypot(x, y) < every and abs(a) < LOOK_AGAIN_TURN:
            return False
        c, s = math.cos(self.x[2]), math.sin(self.x[2])
        ahead, side = d @ (c, s), np.abs(d @ (-s, c))
        return bool(((ahead > near) & (ahead < far) & (side < BESIDE * ahead)).any())

    def look(self) -> int:
        """As in House Fetch, but of the markers with this number the one counts that lies nearest to where it was seen."""
        self.since, self.last_look = 0.0, self.x[:3].copy()
        n = 0
        for number, ahead, left, turned in read(self.eye()):
            x, y, a = self.x[:3]
            at = x + ahead * math.cos(a) - left * math.sin(a), y + ahead * math.sin(a) + left * math.cos(a)
            near = min(self.same.get(number, []), key=lambda k: math.hypot(k.x - at[0], k.y - at[1]), default=None)
            if near is None or math.hypot(near.x - at[0], near.y - at[1]) > NOT_THIS_MARKER_M:
                continue
            self.markers[number] = near
            n += self._correct(number, ahead, left, turned)
        if n:
            self.blind = self.alone = 0.0
            self.read += n
        return n


class FloorCamera(FieldCamera):
    """Looks at the ground ahead. Keeps its last picture: what stands in the way is looked for in the pictures taken for the floor
    markers."""

    def __init__(self, robot: FieldRobot):
        s, quality = robot.settings["floor"], robot.world.model.vis.quality
        usual = quality.shadowsize, quality.offsamples
        quality.shadowsize, quality.offsamples = s["shadows"], 0
        try:
            super().__init__(robot, "base", tuple(s["size"]), s["within"])
        finally:
            quality.shadowsize, quality.offsamples = usual
        self.last: Picture | None = None

    def take(self) -> Picture:
        self.last = super().take()
        return self.last


class FieldRobot(Robot):
    """House Fetch's robot with a floor camera and with limits of its own in a lane."""

    world: FieldWorld

    def __init__(self, world: FieldWorld, settings: dict[str, Any] | None = None):
        self.settings = settings or yaml.safe_load(CONFIG.read_text())
        self.photo_arm = {side: {k: np.array(q) for k, q in poses.items()} for side, poses in self.settings["photo_arm"].items()}
        self.lane: int | None = None                            # the lane it is in, with the way up to it at both ends
        super().__init__(world)
        self.floor = FloorCamera(self)

    def start(self, seed: int) -> None:
        """Call after ``world.reset``. The robot believes that it stands at its start place; exactly it does not know."""
        home = self.world.field.home
        self.reset(home)
        self.lane, self.floor.last = None, None
        self.where = FieldWhere(self, home, seed)

    def arm_at(self, q: np.ndarray) -> bool:
        return bool(np.abs(self.joints() - q).max() < TUCK_TOL and np.abs(self.q - q).max() < 1e-6)

    def ready_for_lane(self) -> bool:
        """Is the arm where nothing of it stands out: folded, or in a photo position?"""
        return self.tucked() or any(self.arm_at(q) for poses in self.photo_arm.values() for q in poses.values())

    def limited(self, want: np.ndarray, dt: float = limits.TICK_S) -> np.ndarray:
        if self.lane is None:
            return super().limited(want, dt)
        s, go = self.settings["lane"], self.ready_for_lane()
        top, turn = (s["speed"], math.radians(s["turn_deg"])) if go else (0.0, 0.0)
        want = np.array(want, float)
        speed = math.hypot(want[0], want[1])
        if speed > top:
            want[:2] *= top / speed
        want[2] = min(max(want[2], -turn), turn)
        change = want - self.velocity
        size = float(np.linalg.norm(change[:2]))
        if size > limits.ACCEL * dt:
            change[:2] *= limits.ACCEL * dt / size
        change[2] = min(max(change[2], -limits.TURN_ACCEL * dt), limits.TURN_ACCEL * dt)
        return self.velocity + change

    def in_the_way(self) -> float | None:
        """How far in front of the robot something stands on its way through the lane, in the last picture of the floor camera. What
        may as well stand beside the lane, as unsure as it is of its own place, does not count until it is nearer."""
        shot = self.floor.last
        if shot is None or self.lane is None:
            return None
        rows, cols = (v.ravel() for v in np.mgrid[0:shot.depth.shape[0]:2, 0:shot.depth.shape[1]:2])
        x, y, z = shot.points(rows, cols).T
        way = math.copysign(1.0, math.cos(self.pose[2]))
        ahead = way * (x - self.pose[0]) - limits.BASE_HALF_M
        far, p = x - self.pose[0], self.where.p
        unsure = 3 * np.sqrt(np.maximum(p[1, 1] + 2 * far * p[1, 2] + far * far * p[2, 2], 0))      # three standard deviations
        bad = (z > self.settings["in_the_way"]["higher_than"]) & (ahead > 0) & (
            np.abs(y - self.world.field.lane_y(self.lane)) < limits.BASE_HALF_M - unsure)
        return float(ahead[bad].min()) if bad.any() else None


# -- single movements ----------------------------------------------------------------------------------------------------


def stand_still(robot: Robot) -> Skill:
    robot.halt()
    while robot.moving():
        yield


def move_arm(robot: FieldRobot, goal: np.ndarray) -> Skill:
    """Straight in the joints, softly started and ended. Only between positions whose way was checked (tests/test_drive.py)."""
    yield from stand_still(robot)
    start = robot.q.copy()
    far = float(np.abs(goal - start).max())
    total = max(1.5 * far / limits.JOINT_SPEED, math.sqrt(6 * far / limits.JOINT_ACCEL))
    for i in range(1, math.ceil(total / limits.TICK_S) + 1):
        u = min(i * limits.TICK_S / total, 1.0)
        robot.arm_to(start + (3 * u * u - 2 * u ** 3) * (goal - start))
        yield
    for _ in range(round(ARM_LIMIT_S / limits.TICK_S)):
        yield
        slow = np.abs(robot.world.data.qvel[robot.world.arm_v]).max() < ARM_STILL
        if slow and np.abs(robot.joints() - goal).max() < ARM_THERE and np.abs(robot.q - goal).max() < 1e-9:
            return
    raise CannotMove("the arm did not arrive")


def turn(robot: FieldRobot, x: float, y: float, heading: float, over: float) -> Skill:
    """Half a turn on the spot with the arm folded, over the direction ``over``."""
    aim, waited = over, 0.0
    while not arrived(robot, x, y, heading):
        if abs(wrap(aim - robot.pose[2])) < math.radians(45):
            aim = heading
        steer(robot, x, y, aim)
        yield
        if (waited := waited + limits.TICK_S) > TURN_LIMIT_S:
            raise Stop("navigation", "did not finish its turn")
    yield from stand_still(robot)


def glide(robot: FieldRobot, leg: Leg, x: float) -> Skill:
    """Along the middle of the lane to ``x``, in the direction the robot faces or back from there."""
    f, s = robot.world.field, robot.settings["lane"]
    y, heading, start = f.lane_y(leg.row), 0.0 if leg.way > 0 else math.pi, float(robot.pose[0])
    way, length = math.copysign(1.0, x - start), abs(x - start)
    reach = leaves_from(robot)
    gone, v, over = 0.0, 0.0, 0.0
    seen = robot.floor.last
    while True:
        v = min(s["speed"], v + ACCEL_ALONG * limits.TICK_S, math.sqrt(2 * ACCEL_ALONG * max(length - gone, 0.0)))
        gone = min(length, gone + max(v, 0.002) * limits.TICK_S)
        steer(robot, start + way * gone, y, heading, way * v if gone < length else 0.0, 0.0, s["speed"])
        yield
        if gone >= length:
            if arrived(robot, x, y, heading):
                robot.halt()
                return
            if (over := over + limits.TICK_S) > SETTLE_LIMIT_S:
                raise Stop("navigation", f"did not reach {x:.2f} in lane {leg.row}")
        brake = v * v / (2 * limits.ACCEL) + 2 * v * limits.TICK_S       # the wheels may report 2% too much
        if -reach < robot.pose[0] < f.length + reach and robot.where.blind + brake >= s["blind"]:
            raise Stop("navigation", f"no floor marker seen for {s['blind']:g} m in lane {leg.row}")
        if robot.floor.last is not seen:
            seen = robot.floor.last
            if robot.in_the_way() is not None:
                yield from make_way(robot, leg)
                start, length, gone, v = float(robot.pose[0]), abs(x - float(robot.pose[0])), 0.0, 0.0
                way, seen = math.copysign(1.0, x - start), robot.floor.last


def make_way(robot: FieldRobot, leg: Leg) -> Skill:
    """Something stands in the lane that is not on the map: brake, wait, look again. It may have gone."""
    yield from stand_still(robot)
    yield from wait(robot.settings["in_the_way"]["wait"])
    robot.where.look()
    if (far := robot.in_the_way()) is not None:
        raise Stop("navigation", f"something stands in lane {leg.row}, {100 * far:.0f} cm in front of the robot")


# -- the way through the field -------------------------------------------------------------------------------------------


def check_wheels(robot: FieldRobot) -> Skill:
    """In front of the first lane, arm folded: up to the leaves, back, once around, and up to the leaves again. Of its first two
    floor markers one may be covered. Afterwards the robot knows how much its wheels are off. Unchecked it stood 4 cm beside its
    place at the third plant, and 3.6 degrees askew after its first half turn (docs/failures.md, A2 and A7)."""
    f, s = robot.world.field, robot.settings["lane"]
    _, y, heading = f.home
    yield from ahead(robot, up_to_leaves(robot))
    yield from ahead(robot, s["back_to"])
    if robot.where.read:                                        # without a marker to compare, a turn only makes it less sure
        yield from turn(robot, -s["back_to"], y, math.pi, math.pi / 2)
        yield from turn(robot, -s["back_to"], y, heading, -math.pi / 2)
        yield from ahead(robot, up_to_leaves(robot))
    yield from ahead(robot, s["turn_at"])


def ahead(robot: FieldRobot, before: float) -> Skill:
    """Straight to this far before the first plant of the first lane, arm folded."""
    _, y, heading = robot.world.field.home
    yield from straight(robot, -before, y, heading, "navigation", robot.settings["between_lanes"])


def up_to_leaves(robot: FieldRobot) -> float:
    """So far before the first plant it stops: in front of the leaves, wherever in its estimate it really stands."""
    return max(robot.settings["lane"]["enter_at"], leaves_from(robot) + robot.where.unsure())


def leaves_from(robot: FieldRobot) -> float:
    """Nearer to the first or last plant than this, its front or back is between leaves."""
    return float(robot.world.field.settings["plant"]["leaf_reach"] + limits.BASE_HALF_M)


def knows_its_place(robot: FieldRobot) -> bool:
    s = robot.settings["lane"]
    return robot.where.blind <= s["marker_ago"] and robot.where.unsure() <= s["sure_to"]


def enter(robot: FieldRobot, leg: Leg) -> Skill:
    """Up to the first leaves, and only on from there if the robot knows its place well."""
    f, s = robot.world.field, robot.settings["lane"]
    for i in range(s["tries"]):
        if i:
            yield from glide(robot, leg, leg.end(f, s["back_to"], far=False))
        yield from glide(robot, leg, leg.end(f, up_to_leaves(robot), far=False))
        if knows_its_place(robot):
            return
    raise Stop("navigation", f"no floor marker seen before lane {leg.row}")


def change_lane(robot: FieldRobot, before: Leg, leg: Leg) -> Skill:
    """Beside the field, arm folded: into the next lane, turn there, and if need be on sideways. Facing the field it sees the first
    floor marker of every lane it passes."""
    f, top = robot.world.field, robot.settings["between_lanes"]
    x, heading = before.end(f, robot.settings["lane"]["turn_at"], far=True), float(0.0 if leg.way > 0 else math.pi)
    y = f.lane_y(min(before.row + 1, leg.row))
    if y != f.lane_y(before.row):
        yield from straight(robot, x, y, heading + math.pi, "navigation", top)
    yield from turn(robot, x, y, heading, math.pi / 2)          # over the side of the lane it came from: it sees a marker there too
    yield from sideways(robot, x, leg.row, heading)


def sideways(robot: FieldRobot, x: float, row: int, heading: float, known: int | None = None) -> Skill:
    """Past the lanes to this one. Where the first floor markers of several lanes in a row are covered, it goes up to the second one
    of a lane, before it has driven too far without any. ``known``: the lane whose markers it has just tried to read."""
    y, top, tried = robot.world.field.lane_y(row), robot.settings["between_lanes"], {known}
    while abs(y - robot.pose[1]) > 0.01:
        for _ in straight(robot, x, y, heading, "navigation", top):
            yield
            if (lane := lane_to_look(robot, row)) is not None and lane not in tried:
                break
        else:
            return
        yield from stand_still(robot)
        yield from straight(robot, x, robot.world.field.lane_y(lane), heading, "navigation", top)
        if robot.where.blind > robot.settings["lane"]["marker_ago"]:
            nearer = robot.settings["lane"]["turn_at"] - up_to_leaves(robot)
            yield from straight(robot, x + math.copysign(nearer, math.cos(heading)), robot.world.field.lane_y(lane), heading,
                                "navigation", top)
            yield from straight(robot, x, robot.world.field.lane_y(lane), heading, "navigation", top)
        tried.add(lane)


def lane_to_look(robot: FieldRobot, row: int) -> int | None:
    """On the way sideways to ``row``: the lane it is just coming to, if it would be too far without a marker at the one after."""
    f, s, y = robot.world.field, robot.settings["lane"], float(robot.pose[1])
    brake = abs(float(robot.velocity[1])) ** 2 / (2 * ACCEL_ALONG) + 0.05
    lane = min(range(1, f.rows + 1), key=lambda r: abs(f.lane_y(r) - y))
    far = abs(f.lane_y(lane) - y)
    return lane if lane != row and far <= brake and robot.where.blind + far + f.row_spacing > s["blind_beside"] else None


def through(robot: FieldRobot, legs: list[Leg], at: Callable[[Plant, Leg], Skill]) -> Skill:
    """Drive a route of ``lanes.route`` from home and back. ``at`` is what the robot does beside each plant."""
    f, s = robot.world.field, robot.settings["lane"]
    for i, leg in enumerate(legs):
        if i:
            yield from change_lane(robot, legs[i - 1], leg)
        else:
            yield from check_wheels(robot)
            yield from sideways(robot, -s["turn_at"], leg.row, 0.0, known=1)
        robot.lane = leg.row
        if leg.plants:
            yield from move_arm(robot, robot.photo_arm[leg.side]["low"])
        yield from enter(robot, leg)
        for p in leg.plants:
            yield from glide(robot, leg, p.x)
            yield from at(p, leg)
        yield from glide(robot, leg, leg.end(f, s["turn_at"], far=True))
        yield from move_arm(robot, TUCK)
        robot.lane = None
    if legs:
        x, _, heading = f.home
        yield from turn(robot, x, f.lane_y(legs[-1].row), heading, math.pi / 2)
        yield from sideways(robot, x, 1, heading, known=legs[-1].row)
        if not knows_its_place(robot):                          # its marker is covered: it reads the next one, and comes back
            yield from ahead(robot, up_to_leaves(robot))
            yield from ahead(robot, -x)


def survey(robot: FieldRobot, legs: list[Leg], at: Callable[[Plant, Leg], Skill]) -> Skill:
    """``through``, where a touch or an arm that cannot move ends in a safe stop. After every stop the robot stands still."""
    try:
        yield from labelled("navigation", through(robot, legs, at))
    except Stop:
        yield from stand_still(robot)
        raise
