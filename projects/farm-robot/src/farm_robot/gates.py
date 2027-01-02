"""The release tests, one function per test. ``scripts/verify_lanes.py`` runs them in parallel with House Fetch's runner.

A test gets a seed and returns a ``Result``. It may use the simulator's truth to judge; the robot never does. It knows which faults it
put in, and so how the run must end: every other ending is a failure (docs/design.md, T1).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from functools import partial

import numpy as np
from house_fetch import limits
from house_fetch.arm import TUCK
from house_fetch.failures import Stop
from house_fetch.gates import CLAIM_MOST, Broken, Condition, Result, gap, guarded
from house_fetch.robot import Skill, run, wait

from .drive import FieldRobot, move_arm, survey
from .field import Field, Plant
from .lanes import Leg, route
from .world import PARK, FieldWorld

# How far off the robot may really stand beside a plant: with every floor marker in place, and with some covered. Then it drives up to
# 1.75 m after the last one, and wheels that it believes 0.5% wrong make 15 mm of that. The label is looked for 30 mm around (plan, R4).
AT_PLANT_M, AT_PLANT_COVERED_M, AT_PLANT_RAD = 0.010, 0.025, math.radians(1)
AT_HOME_M, AT_HOME_RAD = 0.025, math.radians(2)         # the next drive may start 5 cm and 4 degrees off
STRAIGHT = math.radians(3)                              # between plants it never turns away from the lane by more than this
COVER = (0.55, 0.47, 0.25, 1)                           # straw on a floor marker
ARRIVE, STOP, EITHER = "arrive", "stop", "either"
NO_MARKER, IN_THE_WAY = "no floor marker", "something stands"


class Referee:
    """Watches every control step: speeds, arm, direction in the lane, distance to the leaves, and what the robot believes."""

    def __init__(self, robot: FieldRobot):
        self.r, self.f = robot, robot.world.field
        self.faults: list[str] = []
        self.last = np.zeros(3)
        self.off_m = self.side = self.share = 0.0
        self.leaves = self.f.room / 2 - limits.BASE_HALF_M
        robot.watch.append(self)

    def __call__(self, r: FieldRobot) -> None:
        v, dt, lane = r.velocity, limits.TICK_S, r.settings["lane"]
        speed, true = math.hypot(v[0], v[1]), r.world.base_pose()
        top, turn = (lane["speed"], math.radians(lane["turn_deg"])) if r.lane else (limits.SPEED_EMPTY, limits.TURN_EMPTY)
        if speed > top + 1e-6 or abs(v[2]) > turn + 1e-6:
            self.faults.append(f"too fast: {speed:.2f} m/s, {math.degrees(v[2]):.0f} deg/s")
        if math.hypot(v[0] - self.last[0], v[1] - self.last[1]) > limits.ACCEL * dt + 1e-6:
            self.faults.append("accelerated too much")
        if r.lane is None and speed > 1e-6 and np.abs(r.q - TUCK).max() > 1e-6:
            self.faults.append("drove beside the field with the arm out")
        self.last = v.copy()
        off, _ = gap(r.pose, true)
        self.off_m = max(self.off_m, off)
        self.share = max(self.share, off / (r.where.unsure() + 0.002))
        if self.share > CLAIM_MOST:
            self.faults.append(f"{1000 * off:.0f} mm off its estimate, but sure to {1000 * r.where.unsure():.0f} mm")
        reach = self.f.settings["plant"]["leaf_reach"] + limits.BASE_HALF_M
        if -reach < true[0] < self.f.length + reach:            # between the plants
            if r.lane is None:
                self.faults.append("between the plants, but not in a lane")
                return
            askew = abs(math.sin(true[2]))
            if askew > math.sin(STRAIGHT):
                self.faults.append("turned between the plants")
            side = abs(true[1] - self.f.lane_y(r.lane))
            self.side = max(self.side, side)
            self.leaves = min(self.leaves, self.f.room / 2 - side - limits.BASE_HALF_M * (abs(math.cos(true[2])) + askew))
            if self.leaves < 0:
                self.faults.append(f"{-1000 * self.leaves:.0f} mm into the leaves")

    def check(self) -> None:
        if self.faults:
            raise Broken(self.faults[0])


def cover(world: FieldWorld, markers: Iterable[int]) -> None:
    """Put straw on these floor markers."""
    for i in markers:
        g = world.model.geom(f"floor_marker_{i}").id
        world.model.geom_matid[g], world.model.geom_rgba[g] = -1, COVER


def around_home(f: Field) -> set[int]:
    """The floor markers that it can read at home or on the last metre before: the first two of lane 1 and the first of lane 2."""
    return {i for row, n in ((1, 2), (2, 1)) for i in [i for i, k in enumerate(f.markers) if k.y == f.lane_y(row)][:n]}


def longest_beside(f: Field, s: dict, near: float, legs: list[Leg], covered: set[int]) -> float:
    """The longest way without a floor marker beside the field that no robot can avoid which keeps to the plan: at every lane it
    passes it may read the first marker, and goes up to the second one if it would otherwise come too far (``blind_beside``)."""
    lanes = {row: [(k.x, i in covered) for i, k in enumerate(f.markers) if k.y == f.lane_y(row)] for row in range(1, f.rows + 1)}
    up = 2 * (s["turn_at"] - s["enter_at"])
    worst = 0.0

    def past(rows: list[int], far_end: bool, blind: float, known: int | None) -> float:
        nonlocal worst
        for i, row in enumerate(rows):
            blind += f.row_spacing if i else 0.0
            first, second = (hidden for _, hidden in (lanes[row][::-1] if far_end else lanes[row])[:2])
            if not first and row != known:
                blind = 0.0
            worst = max(worst, blind)
            if row != known and i < len(rows) - 1 and blind + f.row_spacing > s["blind_beside"]:
                worst = max(worst, blind + up / 2)
                blind = up / 2 if not second else blind + up
        return blind

    def rows(a: int, b: int) -> list[int]:
        return list(range(a, b + (1 if b >= a else -1), 1 if b >= a else -1))

    past(rows(1, legs[0].row), False, 0.0 if not lanes[1][0][1] else 1.5, 1)
    for leg, then in zip(legs, [*legs[1:], None], strict=True):
        seen = [x if leg.way > 0 else f.length - x for x, hidden in lanes[leg.row] if not hidden]
        blind = f.length + s["turn_at"] - (max(seen) - near) if seen else f.length + 2 * s["turn_at"]
        if then is None:
            past(rows(leg.row, 1), False, blind, leg.row)
        elif then.row != leg.row:
            past(rows(leg.row + 1, then.row), leg.way > 0, blind + f.row_spacing, None)
    return worst


def right_ending(robot: FieldRobot, legs: list[Leg], covered: set[int]) -> str:
    """How a run must end with these floor markers covered, worked out from the map and the rules of the plan alone."""
    f, s, (near, far) = robot.world.field, robot.settings["lane"], robot.settings["floor"]["reads"]
    out = EITHER if around_home(f) <= covered else ARRIVE       # then it starts without having checked its wheels
    for leg in legs:
        # along the lane, 0 at its first plant: a marker at m is read from m - far to m - near
        seen = sorted(k.x if leg.way > 0 else f.length - k.x for i, k in enumerate(f.markers)
                      if i not in covered and k.y == f.lane_y(leg.row))
        if not seen or seen[0] - far > -s["enter_at"]:
            out = EITHER                                        # it may still have read the marker of the lane beside it
        if not seen:
            continue
        ends = [*(m - far for m in seen[1:]), f.length + s["enter_at"]]
        blind = max((b - (a - near) for a, b in zip(seen, ends, strict=True)))
        if blind > s["blind"] + 0.05 and out == ARRIVE:
            return STOP
        if blind > s["blind"] - 0.2:                            # it brakes earlier and looks only every 5 cm
            out = EITHER
    if legs and longest_beside(f, s, near, legs, covered) > limits.BLIND_STOP_M - 0.3:
        out = EITHER
    return out


@guarded
def drive(seed: int, covered: str = "", blocked: bool = False) -> Result:
    """One drive from home through the field and back. Two of three drive to every plant of three rows, the others to a few plants of
    five. ``covered``: "", "every second" or "one in four". ``blocked``: something lies in a lane; in half of the runs it goes."""
    rng = np.random.default_rng(seed)
    few = seed % 3 == 2
    f = Field.load(rows=5 if few else 3, plants_per_row=int(rng.integers(5, 11)))
    world = FieldWorld(f, seed, markers=int(blocked))
    hidden: set[int] = set()
    for row in range(1, f.rows + 1):
        lane = [i for i, k in enumerate(f.markers) if k.y == f.lane_y(row)]
        if covered == "every second":
            hidden |= set(lane[int(rng.integers(2))::2])
        elif covered == "one in four":
            hidden |= {i for i in lane if rng.random() < 0.25}
    cover(world, hidden)
    wanted = [f.plants[i].code for i in rng.choice(len(f.plants), int(rng.integers(1, 6)), replace=False)] if few else None
    legs = route(f, wanted)
    away, a = 0.05 * math.sqrt(rng.random()), rng.uniform(-math.pi, math.pi)
    x, y, heading = f.home
    world.reset(start=(x + away * math.cos(a), y + away * math.sin(a), heading + math.radians(rng.uniform(-4, 4))))
    robot = FieldRobot(world)
    robot.start(seed)
    referee, visited, wrong = Referee(robot), [], [0.0, 0.0]
    must = right_ending(robot, legs, hidden)
    if blocked:
        must = _put_something(robot, legs, rng)

    def at(p: Plant, leg: Leg) -> Skill:
        off, askew = gap(world.base_pose(), (p.x, f.lane_y(p.row), 0.0 if leg.way > 0 else math.pi))
        visited.append(p.code)
        wrong[:] = max(wrong[0], off), max(wrong[1], askew)
        poses = robot.photo_arm[leg.side]
        yield from move_arm(robot, poses["high" if robot.arm_at(poses["low"]) else "low"])
        yield from wait(0.2)

    label, why = "", ""
    try:
        run(robot, survey(robot, legs, at))
    except Stop as e:
        label, why = e.label, e.reason
    finally:
        robot.floor.close()
    numbers = {"plants": len(visited), "off at plant mm": 1000 * wrong[0], "askew deg": math.degrees(wrong[1]),
               "off the middle mm": 1000 * referee.side, "to the leaves mm": 1000 * referee.leaves,
               "estimate off mm": 1000 * referee.off_m, "of its claim": referee.share, "minutes": robot.time / 60,
               "safe stops": float(bool(why)), "had to stop": float(must == STOP), "could stop": float(must == EITHER)}

    def failed(label: str, why: str) -> Result:
        return Result(False, seed, label, why, numbers)

    referee.check()
    asked = IN_THE_WAY if blocked else NO_MARKER
    if why and (robot.touched or asked not in why or must == ARRIVE):
        return failed(label, why)
    if not why and must == STOP:
        return failed("limit", "arrived where it had to stop")
    most = AT_PLANT_COVERED_M if covered else AT_PLANT_M
    order = [p.code for leg in legs for p in leg.plants]
    if visited != (order[:len(visited)] if why else order):
        return failed("navigation", f"went to {visited} instead of {order}")
    if wrong[0] > most or wrong[1] > AT_PLANT_RAD:
        return failed("navigation", f"{1000 * wrong[0]:.0f} mm and {math.degrees(wrong[1]):.1f} degrees off beside a plant")
    # With every floor marker covered that it can read around home, it can't be more exact than it says. The referee checks that.
    if not why and not around_home(f) <= hidden:
        off, askew = gap(world.base_pose(), f.home)
        if off > AT_HOME_M or askew > AT_HOME_RAD or not robot.tucked():
            return failed("navigation", f"home {1000 * off:.0f} mm and {math.degrees(askew):.1f} degrees off")
    return Result(True, seed, numbers=numbers)


def _put_something(robot: FieldRobot, legs: list[Leg], rng: np.random.Generator) -> str:
    """A cube of 4 cm in a lane on the robot's way. In half of the runs it goes while the robot waits."""
    world, f = robot.world, robot.world.field
    leg = legs[int(rng.integers(len(legs)))]
    world.put("marker_1", (rng.uniform(0.0, f.length), f.lane_y(leg.row) + rng.uniform(-0.2, 0.2), 0.0), rng.uniform(0, math.pi))
    if rng.random() < 0.5:
        return STOP
    waited = [0.0]

    def go(r: FieldRobot) -> None:
        waited[0] = waited[0] + limits.TICK_S if r.in_the_way() is not None and not r.moving() else 0.0
        if waited[0] > 3.0:
            world.put("marker_1", (*PARK, 0.0))
    robot.watch.append(go)
    return ARRIVE


def lanes(first: int = 200000, runs: int = 300) -> list[Condition]:
    """Gate G1. Every condition has its own seeds."""
    todo = (("a all markers", drive), ("b every second covered", partial(drive, covered="every second")),
            ("c one in four covered", partial(drive, covered="one in four")), ("d something in the lane", partial(drive, blocked=True)))
    return [Condition(name, test, range(first + 1000 * i, first + 1000 * i + runs)) for i, (name, test) in enumerate(todo)]
