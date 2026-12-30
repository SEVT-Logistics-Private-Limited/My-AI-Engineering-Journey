"""The house: load ``config/house_2bhk.yaml``, check it, and answer questions about rooms, surfaces and walls.

Every house, surface and grasp number comes from that file. Units are metres and radians (degrees in the file).
``House.load()`` always validates: a layout the robot cannot work in raises ``BadHouse`` with every reason.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import limits

PROJECT = Path(__file__).resolve().parents[2]
CONFIG = PROJECT / "config" / "house_2bhk.yaml"

BLOCK_M = float(yaml.safe_load(CONFIG.read_text())["blocks"]["size"])
HALF_M = BLOCK_M / 2

Box = tuple[float, float, float, float]          # x0, y0, x1, y1
FETCH_ROOMS = ("KITCHEN", "BEDROOM_1", "BEDROOM_2")
HOME_ROOM = "HALL"
DROP = "drop_table"
FLOOR_PICK = "floor_pick"
WALL_HEIGHT = 2.4

BLOCK_RGB = {"RED_BLOCK": (0.86, 0.10, 0.10), "BLUE_BLOCK": (0.10, 0.25, 0.86), "GREEN_BLOCK": (0.08, 0.62, 0.20)}
# Furniture colours when the file gives none (``colour: [r, g, b]``): muted, so no block colour can be mistaken for one.
FURNITURE_RGB = (0.72, 0.66, 0.58)
STAGE_RGB = {"drop": (0.55, 0.58, 0.62)}


class BadHouse(ValueError):
    """The layout breaks a rule. ``problems`` lists every one."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class Surface:
    """A place where blocks can lie, and how the robot stands and looks and grips there."""

    name: str
    room: str
    box: Box
    height: float
    stage: int                                  # first stage in which blocks are placed here (0: the drop table)
    approach: tuple[float, float]               # where the robot's centre stops
    heading: float                              # the robot's heading there: straight at the surface
    spawn: Box                                  # allowed block centres
    tilt: float                                 # gripper tilt from straight down
    grip_height: float                          # grip point above the surface
    look_tilt: float
    look_height: float                          # grip point above the block's centre when looking

    def stop(self, slide: float = 0.0) -> tuple[float, float]:
        """The stop point, or the point this far left of it."""
        return self.approach[0] - slide * math.sin(self.heading), self.approach[1] + slide * math.cos(self.heading)


@dataclass(frozen=True)
class Door:
    name: str
    axis: str                                   # the wall's fixed coordinate
    at: float
    span: tuple[float, float]
    robot: bool


@dataclass(frozen=True)
class Marker:
    """A picture on the floor whose place the robot knows (Stage 3)."""

    id: int
    name: str
    x: float
    y: float
    heading: float                              # of a robot that drives over it to what it is named after


@dataclass(frozen=True)
class CeilingCamera:
    """Hangs above the middle of a fetch room and looks straight down. The top of its picture is north."""

    room: str
    x: float
    y: float
    z: float
    view: float                                 # from the top to the bottom of the picture
    size: tuple[int, int]                       # of the picture: width, height

    def shows(self, x: float, y: float, z: float) -> bool:
        """Is this point in the picture, not counting its outermost twentieth?"""
        half = 0.95 * (self.z - z) * math.tan(self.view / 2)
        return abs(y - self.y) < half and abs(x - self.x) < half * self.size[0] / self.size[1]


@dataclass(frozen=True)
class House:
    size: tuple[float, float]
    wall_thickness: float
    rooms: dict[str, Box]
    doors: dict[str, Door]
    furniture: dict[str, dict[str, Any]]        # box, h, colour
    surfaces: dict[str, Surface]                # the six fetch surfaces and the drop table
    drop_slots: tuple[tuple[float, float], ...]
    home: tuple[float, float, float]            # x, y, heading: facing the drop table
    block_size: float
    block_types: tuple[str, ...]
    markers: tuple[Marker, ...] = ()
    marker_size: float = 0.0
    ceiling: dict[str, CeilingCamera] = field(default_factory=dict)         # by room
    source: dict[str, Any] = field(repr=False, compare=False, default_factory=dict)

    @classmethod
    def load(cls, path: str | Path = CONFIG, robot_door_width: float | None = None) -> House:
        return cls.from_dict(yaml.safe_load(Path(path).read_text()), robot_door_width)

    @classmethod
    def from_dict(cls, d: dict[str, Any], robot_door_width: float | None = None) -> House:
        """Build and check. ``robot_door_width`` narrows every robot door of a wall-sized opening about its middle."""
        rooms = {n: tuple(map(float, b)) for n, b in d["rooms"].items()}
        doors = {}
        for n, v in d["doors"].items():
            a, b = map(float, v["span"])
            if robot_door_width is not None and v["robot"] and b - a < 1.5:       # the wide hall opening is not a door
                mid = (a + b) / 2
                a, b = mid - robot_door_width / 2, mid + robot_door_width / 2
            doors[n] = Door(n, v["axis"], float(v["at"]), (a, b), bool(v["robot"]))
        furniture = {n: {"box": tuple(map(float, v["box"])), "h": float(v["h"]), "stage": v.get("stage"),
                         "colour": tuple(v.get("colour", STAGE_RGB.get(v.get("role"), FURNITURE_RGB)))}
                     for n, v in d["furniture"].items()}
        boxes = {n: (v["box"], v["h"], v["stage"] or 0) for n, v in furniture.items()}
        if FLOOR_PICK in d:
            boxes[FLOOR_PICK] = (tuple(map(float, d[FLOOR_PICK]["box"])), 0.0, d[FLOOR_PICK]["stage"])
        slots = tuple(tuple(map(float, d["drop_slots"][k])) for k in sorted(d["drop_slots"]))
        surfaces = {}
        for n, (x, y) in d["approach"].items():
            box, h, stage = boxes[n]
            tilt = float(d["grasp_tilt_deg"].get(n, d["grasp_tilt_deg"]["default"]))
            look_tilt, look_height = d["look"][n]
            spawn = d["spawn"].get(n) or [min(s[0] for s in slots), min(s[1] for s in slots),
                                          max(s[0] for s in slots), max(s[1] for s in slots)]
            surfaces[n] = Surface(
                n, HOME_ROOM if n == DROP else room_at(rooms, x, y) or "?", box, h, stage, (float(x), float(y)),
                _facing((x, y), box), tuple(map(float, spawn)), math.radians(tilt),
                float(d["grip_height"]["tilted" if tilt else "straight"]), math.radians(look_tilt), float(look_height))
        home = (*map(float, d["home"]), surfaces[DROP].heading)
        c = d["ceiling_cameras"]
        ceiling = {r: CeilingCamera(r, (rooms[r][0] + rooms[r][2]) / 2, (rooms[r][1] + rooms[r][3]) / 2, float(c["height"]),
                                    math.radians(c["view_deg"]), tuple(c["picture"])) for r in FETCH_ROOMS}
        house = cls(tuple(map(float, d["size"])), float(d["wall_thickness"]), rooms, doors, furniture, surfaces, slots,
                    home, float(d["blocks"]["size"]), tuple(d["blocks"]["types"]),
                    _markers(surfaces, doors, float(d["markers"]["before"])), float(d["markers"]["size"]), ceiling, d)
        problems = validate(house)
        if problems:
            raise BadHouse(problems)
        return house

    # -- questions ---------------------------------------------------------------------------------------------------

    def room_of(self, x: float, y: float) -> str | None:
        return room_at(self.rooms, x, y)

    def fetch_surfaces(self, room: str, stage: int = 3) -> list[Surface]:
        """The surfaces of a room where a block may lie, up to and including ``stage``."""
        return [s for s in self.surfaces.values() if s.room == room and 1 <= s.stage <= stage]

    def stage_surface(self, room: str, stage: int) -> Surface:
        """The one surface that ``stage`` (1 or 2) adds in this room."""
        return next(s for s in self.surfaces.values() if s.room == room and s.stage == stage)

    def walls(self) -> list[Box]:
        """Wall boxes: room edges, centred, with the door openings cut out and corners filled."""
        half = self.wall_thickness / 2
        lines: dict[tuple[str, float], list[tuple[float, float]]] = {}
        for x0, y0, x1, y1 in self.rooms.values():
            for at in (x0, x1):
                lines.setdefault(("x", at), []).append((y0, y1))
            for at in (y0, y1):
                lines.setdefault(("y", at), []).append((x0, x1))
        out: list[Box] = []
        for (axis, at), spans in sorted(lines.items()):
            for a, b in _union(spans):
                gaps = sorted(d.span for d in self.doors.values() if d.axis == axis and abs(d.at - at) < 1e-6)
                start = a - half
                for g0, g1 in [g for g in gaps if a < g[1] and g[0] < b]:
                    out.append(_wall(axis, at, start, g0, half))
                    start = g1
                out.append(_wall(axis, at, start, b + half, half))
        return [w for w in out if w[2] - w[0] > 1e-6 and w[3] - w[1] > 1e-6]


def _markers(surfaces: dict[str, Surface], doors: dict[str, Door], before: float) -> tuple[Marker, ...]:
    """One before each surface, one on each side of every door the robot uses. The base camera sees about a metre across, so a
    wide opening gets one per metre: the robot may pass anywhere in it."""
    out: list[Marker] = []
    for s in surfaces.values():
        c, sn = math.cos(s.heading), math.sin(s.heading)
        edge = min(c * (x - s.approach[0]) + sn * (y - s.approach[1]) for x in s.box[::2] for y in s.box[1::2])
        out.append(Marker(len(out), s.name, s.approach[0] + c * (edge - before), s.approach[1] + sn * (edge - before), s.heading))
    for d in doors.values():
        lanes = round(d.span[1] - d.span[0]) if d.robot else 0
        for side, lane in itertools.product((-1, 1), range(lanes)):
            across, along = d.at + side * before, d.span[0] + (d.span[1] - d.span[0]) * (lane + 0.5) / lanes
            x, y = (across, along) if d.axis == "x" else (along, across)
            facing = (0.0 if d.axis == "x" else math.pi / 2) + (math.pi if side > 0 else 0.0)
            out.append(Marker(len(out), d.name, x, y, facing))
    return tuple(out)


def room_at(rooms: dict[str, Box], x: float, y: float) -> str | None:
    return next((n for n, (x0, y0, x1, y1) in rooms.items() if x0 <= x < x1 and y0 <= y < y1), None)


def _facing(p: tuple[float, float], box: Box) -> float:
    """Heading from a stop point straight at the nearest side of a box."""
    x, y = p
    gaps = {0.0: box[0] - x, math.pi / 2: box[1] - y, math.pi: x - box[2], -math.pi / 2: y - box[3]}
    return max(gaps, key=gaps.get)


def _union(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + 1e-9:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _wall(axis: str, at: float, a: float, b: float, half: float) -> Box:
    return (at - half, a, at + half, b) if axis == "x" else (a, at - half, b, at + half)


def overlap(a: Box, b: Box, slack: float = 1e-6) -> bool:
    return a[0] < b[2] - slack and b[0] < a[2] - slack and a[1] < b[3] - slack and b[1] < a[3] - slack


def inside(inner: Box, outer: Box, slack: float = 1e-6) -> bool:
    return (inner[0] >= outer[0] - slack and inner[1] >= outer[1] - slack
            and inner[2] <= outer[2] + slack and inner[3] <= outer[3] + slack)


def to_robot(surface: Surface, x: float, y: float) -> tuple[float, float]:
    """A floor point as (forward, left) of the robot standing at the surface's stop point."""
    dx, dy = x - surface.approach[0], y - surface.approach[1]
    c, s = math.cos(surface.heading), math.sin(surface.heading)
    return c * dx + s * dy, -s * dx + c * dy


def colour_name(rgb: tuple[float, ...]) -> str | None:
    """The block colour this colour would be taken for by the camera, or None. Same rule as ``perception``."""
    from .perception import classify_rgb  # one rule for both, so they cannot drift apart

    return classify_rgb(rgb)


def validate(house: House) -> list[str]:
    """Every reason the robot could not work in this house. Empty when it can."""
    bad: list[str] = []
    items = list(house.furniture.items())
    walls = house.walls()
    for i, (n, f) in enumerate(items):
        for m, g in items[i + 1:]:
            if overlap(f["box"], g["box"]):
                bad.append(f"furniture overlaps: {n} and {m}")
        if any(overlap(f["box"], w) for w in walls):
            bad.append(f"furniture stands in a wall: {n}")
        if colour_name(f["colour"]):
            bad.append(f"furniture has a block colour: {n} looks {colour_name(f['colour'])}")
    need = 2 * (limits.BASE_RADIUS_M + limits.NAV_MARGIN_M)
    for d in house.doors.values():
        if d.robot and d.span[1] - d.span[0] < need - 1e-9:
            bad.append(f"door too narrow: {d.name} is {d.span[1] - d.span[0]:.2f} m, the robot needs {need:.2f} m")
    half = house.marker_size * 2 / 3                                # with its white rim
    spots = [(f"marker {k.id} ({k.name})", (k.x - half, k.y - half, k.x + half, k.y + half)) for k in house.markers]
    for i, (n, b) in enumerate(spots):
        for m, other in [*spots[i + 1:], *((n, f["box"]) for n, f in items)]:
            if overlap(b, other):
                bad.append(f"a floor marker is covered: {n} and {m}")
    if len(house.drop_slots) != len(house.block_types):
        bad.append("one drop slot per block is needed")
    for s in house.surfaces.values():
        if s.name != DROP and s.room not in FETCH_ROOMS:
            bad.append(f"surface is not in a fetch room: {s.name} ({s.room})")
        half = house.block_size / 2
        edge = (s.spawn[0] - half, s.spawn[1] - half, s.spawn[2] + half, s.spawn[3] + half)
        if not inside(edge, s.box):
            bad.append(f"blocks would hang over the edge: {s.name}")
        fwd = [to_robot(s, x, y)[0] for x in (s.spawn[0], s.spawn[2]) for y in (s.spawn[1], s.spawn[3])]
        if min(fwd) < limits.REACH_MIN_M - 1e-9 or max(fwd) > limits.REACH_MAX_M + 1e-9:
            bad.append(f"spawn area outside reach: {s.name} is {min(fwd):.2f} to {max(fwd):.2f} m ahead of the robot")
        lo, hi = side_room(house, s)
        left = [to_robot(s, x, y)[1] for x in (s.spawn[0], s.spawn[2]) for y in (s.spawn[1], s.spawn[3])]
        if min(left) < lo - limits.ARM_SIDE_M - 1e-9 or max(left) > hi + limits.ARM_SIDE_M + 1e-9:
            bad.append(f"spawn area outside reach: {s.name}, the robot cannot slide far enough sideways")
        if s.room in house.ceiling and (why := _unseen(house, s)):
            bad.append(f"the camera on the ceiling cannot see all of {s.name}: {why}")
    return bad


def _unseen(house: House, s: Surface) -> str:
    """Why the camera above does not see a block everywhere on this surface, or ''."""
    c, turned = house.ceiling[s.room], house.block_size * math.sqrt(2) / 2
    for x, y in itertools.product((s.spawn[0] - turned, s.spawn[2] + turned), (s.spawn[1] - turned, s.spawn[3] + turned)):
        for z in (s.height, s.height + house.block_size):
            if not c.shows(x, y, z):
                return "part of it is outside the picture"
        for name, f in house.furniture.items():
            if name != s.name and _between((c.x, c.y, c.z), (x, y, s.height + house.block_size), f["box"], f["h"]):
                return f"{name} is in the way"
    return ""


def _between(eye: tuple[float, float, float], point: tuple[float, float, float], box: Box, h: float) -> bool:
    """Does the straight line from an eye to a point pass through a box that stands on the floor?"""
    t0, t1 = 0.0, 1.0
    for a, b, lo, hi in zip(eye, point, (*box[:2], 0.0), (*box[2:], h), strict=True):
        if abs(b - a) < 1e-9:
            if not lo < a < hi:
                return False
            continue
        p, q = sorted(((lo - a) / (b - a), (hi - a) / (b - a)))
        t0, t1 = max(t0, p), min(t1, q)
    return t0 < t1 - 1e-9


def side_room(house: House, s: Surface) -> tuple[float, float]:
    """How far the robot may slide right (negative) and left of a surface's stop point, square to it, with the margin."""
    half, margin = limits.BASE_HALF_M, limits.SLIDE_MARGIN_M
    lo, hi = -limits.SLIDE_MAX_M, limits.SLIDE_MAX_M
    for box in [f["box"] for f in house.furniture.values()] + house.walls():
        pts = [to_robot(s, x, y) for x in (box[0], box[2]) for y in (box[1], box[3])]
        f0, f1 = min(p[0] for p in pts), max(p[0] for p in pts)
        l0, l1 = min(p[1] for p in pts), max(p[1] for p in pts)
        if f0 >= half or f1 <= -half:                    # beside the robot's path only
            continue
        if l0 > 0:
            hi = min(hi, l0 - half - margin)
        elif l1 < 0:
            lo = max(lo, l1 + half + margin)
        else:
            return (0.0, 0.0)
    return min(lo, 0.0), max(hi, 0.0)
