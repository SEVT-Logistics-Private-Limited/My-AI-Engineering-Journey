"""The release tests, one function per test. ``scripts/verify_lanes.py`` runs them in parallel with House Fetch's runner.

A test gets a seed and returns a ``Result``. It may use the simulator's truth to judge; the robot never does. It knows which faults it
put in, and so how the run must end: every other ending is a failure (docs/design.md, T1).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from functools import partial

import mujoco
import numpy as np
from house_fetch import limits
from house_fetch.arm import TUCK
from house_fetch.failures import Stop
from house_fetch.gates import CLAIM_MOST, Broken, Condition, Result, gap, guarded
from house_fetch.robot import Skill, run, wait

from .drive import FieldRobot, move_arm, survey
from .field import Field, Plant
from .identify import IDENTITY, PHOTO, read_label, visit
from .lanes import Leg, route
from .look import HIGH, LOW, PlantCamera, check, joined, photograph
from .world import PARK, FieldWorld

# How far off the robot may really stand beside a plant: with every floor marker in place, and with some covered. Then it drives up to
# 1.75 m after the last one, and wheels that it believes 0.5% wrong make 15 mm of that. The label is looked for 30 mm around (plan, R4).
AT_PLANT_M, AT_PLANT_COVERED_M, AT_PLANT_RAD = 0.010, 0.025, math.radians(1)
AT_HOME_M, AT_HOME_RAD = 0.025, math.radians(2)         # the next drive may start 5 cm and 4 degrees off
STRAIGHT = math.radians(3)                              # between plants it never turns away from the lane by more than this
COVER = (0.55, 0.47, 0.25, 1)                           # straw on a floor marker
ARRIVE, STOP, EITHER = "arrive", "stop", "either"
HEIGHT_M, JPEG_BYTES = 0.02, 8_000_000                  # the plan's limits for a measured height and for a photo in Farmora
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
    robot = _at_home(world, seed, rng)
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


def _at_home(world: FieldWorld, seed: int, rng: np.random.Generator) -> FieldRobot:
    """The robot as a person puts it there: up to 5 cm and 4 degrees off."""
    away, a = 0.05 * math.sqrt(rng.random()), rng.uniform(-math.pi, math.pi)
    x, y, heading = world.field.home
    world.reset(start=(x + away * math.cos(a), y + away * math.sin(a), heading + math.radians(rng.uniform(-4, 4))))
    robot = FieldRobot(world)
    robot.start(seed)
    return robot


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


@guarded
def photos(seed: int, light: str) -> Result:
    """One drive past 30 plants in this light, with both photos of each. Then, where it stands, the same photos in the other kinds of
    light: nothing that is measured may change by more than a point."""
    rng = np.random.default_rng(seed)
    f = Field.load(rows=3, plants_per_row=10)
    world = FieldWorld(f, seed, light=light)
    robot = _at_home(world, seed, rng)
    referee, camera, done = Referee(robot), PlantCamera(robot), []
    kinds, lowest, step = f.settings["light"], f.settings["plant"]["height_lowest"], f.settings["plant"]["height_per_point"]
    worst = {"height off mm": 0.0, "points between lights": 0.0, "tries": 0.0, "jpeg MB": 0.0}
    read = dict.fromkeys(kinds, 0)

    def most(what: str, value: float) -> None:
        worst[what] = max(worst[what], float(value))

    def at(p: Plant, leg: Leg) -> Skill:
        look = yield from photograph(robot, camera, leg, p)
        done.append(p.code)
        most("tries", look.tries)
        most("jpeg MB", len(joined(look, robot.settings["look"]["jpeg"])) / 1e6)
        looks = {light: look}
        others: dict[str, dict] = {k: {} for k in kinds if k != light}
        poses = robot.photo_arm[leg.side]
        for kind in (HIGH, LOW) if robot.arm_at(poses[HIGH]) else (LOW, HIGH):
            yield from move_arm(robot, poses[kind])
            yield from wait(robot.settings["look"]["wait"])
            for k in others:
                world.set_light(k)
                others[k][kind] = camera.take()
            world.set_light(light)
        looks |= {k: check(robot, p, shots)[0] for k, shots in others.items()}
        points = []
        for k, v in looks.items():
            if v.problems or v.too_tall:
                raise Broken(f"{p.code}, {k}: {'; '.join(v.problems) or 'too tall'}")
            off = abs(v.height - world.truth[p.code].height)
            most("height off mm", 1000 * off)
            if off > HEIGHT_M:
                raise Broken(f"{p.code}, {k}: its height is {1000 * off:.0f} mm off")
            points.append(round((v.height - lowest) / step))
            read[k] += read_label(v.photos[LOW], p, robot) == p.code
        most("points between lights", max(points) - min(points))

    try:
        run(robot, survey(robot, route(f), at))
    finally:
        robot.floor.close()
        camera.close()
    referee.check()
    if done != [p.code for leg in route(f) for p in leg.plants]:
        raise Broken(f"photographed only {len(done)} of {len(f.plants)} plants")
    if worst["points between lights"] > 1 or worst["jpeg MB"] * 1e6 > JPEG_BYTES:
        raise Broken(f"{worst}")
    return Result(True, seed, numbers={"plants": len(done)} | worst | {f"labels read, {k}": n for k, n in read.items()})


def looks(first: int = 220000, runs: int = 12) -> list[Condition]:
    """The test of task R3: 12 drives past 30 plants in each light are 1,080 plants."""
    return [Condition(f"{'abc'[i]} {k}", partial(photos, light=k), range(first + 1000 * i, first + 1000 * i + runs))
            for i, k in enumerate(Field.load().settings["light"])]


def put_leaf(world: FieldWorld, p: Plant, aside: tuple[float, float], before: float, roll: float) -> None:
    """Hang the plant's highest leaf upright in front of its label, this far before it and this far beside its middle."""
    m, s = world.model, world.field.settings
    g = m.geom(f"leaf_{p.code}_{s['plant']['leaves'] - 1}").id
    thin = int(m.geom_aabb[g, 3:].argmin())
    flat = np.array([math.cos(roll), 0, math.sin(roll)])
    axes = np.zeros((3, 3))
    axes[:, thin], axes[:, (thin + 1) % 3] = (0, 1, 0), flat
    axes[:, (thin + 2) % 3] = np.cross(axes[:, thin], flat)
    mujoco.mju_mat2Quat(m.geom_quat[g], axes.ravel())
    m.geom_pos[g] = p.x + aside[0], p.y - s["label"]["out"] - before, s["label"]["height"] + aside[1]
    mujoco.mj_forward(m, world.data)


@guarded
def names(seed: int, fault: str = "") -> Result:
    """Which plant is it? A drive in a random kind of light, in half of the runs with every second floor marker covered. Without a
    fault it goes to 30 plants, and each must be known. With one it goes to a few, and the label of one of them is "missing",
    "covered" by a leaf (in half of the runs only partly: then it may be read or not) or "exchanged" with a neighbour's."""
    rng = np.random.default_rng(seed)
    f = Field.load(rows=3, plants_per_row=10)
    if fault:
        wanted = [f.plants[i] for i in rng.choice(len(f.plants), int(rng.integers(2, 6)), replace=False)]
        bad = wanted[0]
    else:
        wanted, bad = list(f.plants), None
    hung: dict[str, str | None] = {}
    if fault == "missing":
        hung[bad.code] = None
    elif fault == "exchanged":
        beside = [p for p in f.plants if abs(p.row - bad.row) + abs(p.no - bad.no) == 1]
        other = beside[int(rng.integers(len(beside)))]
        hung = {bad.code: other.code, other.code: bad.code}
    light = list(f.settings["light"])[int(rng.integers(3))]
    world = FieldWorld(f, seed, light=light, hung=hung)
    partly = fault == "covered" and rng.random() < 0.5
    if fault == "covered":
        a, far = rng.uniform(-math.pi, math.pi), rng.uniform(0.05, 0.09) if partly else rng.uniform(0, 0.01)
        put_leaf(world, bad, (far * math.cos(a), far * math.sin(a)), rng.uniform(0.01, 0.05), rng.uniform(-math.pi, math.pi))
    if rng.random() < 0.5:
        for row in range(1, f.rows + 1):
            cover(world, [i for i, k in enumerate(f.markers) if k.y == f.lane_y(row)][int(rng.integers(2))::2])
    robot, legs = _at_home(world, seed, rng), route(f, [p.code for p in wanted])
    referee, camera, seen = Referee(robot), PlantCamera(robot), []
    worst = {"height off mm": 0.0, "beside the plant mm": 0.0}

    def at(p: Plant, leg: Leg) -> Skill:
        s = yield from visit(robot, camera, leg, p)
        seen.append(s)
        if s.skipped:
            return
        x, y, _ = world.base_pose()
        worst["beside the plant mm"] = max(worst["beside the plant mm"], 1000 * abs(x - p.x))
        worst["height off mm"] = max(worst["height off mm"], 1000 * abs(s.look.height - world.truth[p.code].height))
        if world.hung[p.code] != p.code or abs(x - p.x) > 0.1 or abs(y - f.lane_y(p.row)) > 0.05:
            raise Broken(f"a result for {p.code} that is another plant's")

    label, why = "", ""
    try:
        run(robot, survey(robot, legs, at))
    except Stop as e:
        label, why = e.label, e.reason
    finally:
        robot.floor.close()
        camera.close()
    referee.check()
    order = [p for leg in legs for p in leg.plants]
    skipped = [s for s in seen if s.skipped]
    numbers = {"plants": len(seen) - len(skipped), "skipped": len(skipped), "safe stops": float(bool(why)),
               "could be read": float(partly), "tries": max((s.look.tries for s in seen), default=0)} | worst
    if fault == "exchanged":                                    # it stops at the first of the two that it comes to
        first = next(i for i, p in enumerate(order) if p.code in hung)
        if label != IDENTITY or len(seen) != first or skipped:
            return Result(False, seed, label or IDENTITY, f"went on past the exchanged label of {order[first].code}; {why}", numbers)
        return Result(True, seed, numbers=numbers)
    if why:
        return Result(False, seed, label, why, numbers)
    if [s.plant for s in seen] != order:
        return Result(False, seed, "navigation", f"went to {len(seen)} of {len(order)} plants", numbers)
    must = [bad] if fault and not partly else []
    if [s.plant for s in skipped if s.plant != bad or not partly] != must or any(s.skipped != IDENTITY for s in skipped):
        return Result(False, seed, IDENTITY, f"skipped {[(s.plant.code, s.skipped, s.why) for s in skipped]}, in {light}", numbers)
    if worst["height off mm"] > 1000 * HEIGHT_M:
        return Result(False, seed, PHOTO, f"a height is {worst['height off mm']:.0f} mm off", numbers)
    return Result(True, seed, numbers=numbers)


def identities(first: int = 270000, runs: int = 100) -> list[Condition]:
    """The part of gate G2 about labels: 300 runs with a label that is missing, covered or exchanged, and 100 drives past 30 plants."""
    todo = (("a label missing", "missing"), ("b label covered", "covered"), ("c labels exchanged", "exchanged"),
            ("d every label right", ""))
    return [Condition(name, partial(names, fault=fault), range(first + 1000 * i, first + 1000 * i + runs))
            for i, (name, fault) in enumerate(todo)]
