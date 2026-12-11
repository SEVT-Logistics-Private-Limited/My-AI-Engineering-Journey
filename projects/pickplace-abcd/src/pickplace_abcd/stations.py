"""Stations around the arm: the layout, loaded from ``config/abcd.yaml``, and ``validate()``.

Every station is today's front box turned about the base joint by its angle. Inside a station's own frame
(``frames.py``) everything is identical: the spawn box, the drop zone and the camera. ``validate()`` refuses to
start with a layout that would break that promise or a safety limit, and lists every problem at once:

* two stations' boxes closer than ``min_box_gap`` (or overlapping);
* a station angle that, plus the audited joint-1 excursion and the margin, exceeds the joint-1 limit;
* a drop zone that is not inside its box shrunk by the place tolerance (or narrower than twice it);
* a zone colour the red-cube detector could take for the block;
* one station's camera seeing another station's box, unless that part of its image is masked (a search FIND
  must find exactly one block). With ``mask_neighbours`` on, each camera blanks the floor area of every other
  station's box (grown by the cube's reach) before the live detector runs; the mask must stay clear of the
  station's own box;
* a station listed for the fully learned controller where its larger audited excursion would pass the limit.
"""

from __future__ import annotations

import colorsys
import math
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml

from pickplace.config import RED_HUE_MARGIN, Config
from pickplace.utils import look_at_rotation

from .frames import deg, to_station, to_world
from .motion import SwingLimits, TurnLimits

DEFAULT_LAYOUT_PATH = Path(__file__).resolve().parents[2] / "config" / "abcd.yaml"
STATION_NAME = re.compile(r"STATION_[A-Z]")


class LayoutError(ValueError):
    """The layout is unsafe or inconsistent; the message lists every problem found."""


@dataclass(frozen=True)
class Station:
    name: str
    angle_deg: float
    rgba: tuple[float, float, float, float]

    @property
    def theta(self) -> float:
        """The station's angle in radians (counter-clockwise from the front, seen from above)."""
        return deg(self.angle_deg)


@dataclass(frozen=True)
class StationFrame:
    """The same for every station, in its own frame: today's front box."""
    object_x: tuple[float, float]
    object_y: tuple[float, float]
    drop_center: tuple[float, float]
    drop_size: tuple[float, float]

    def box(self) -> np.ndarray:
        """The spawn box's corners (station frame), counter-clockwise."""
        (x0, x1), (y0, y1) = self.object_x, self.object_y
        return np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=float)


@dataclass(frozen=True)
class Limits:
    joint1_limit_deg: float         # the real Panda's joint 1: +-166 deg
    margin_deg: float               # kept free at every station
    joint1_excursion_deg: float     # largest |joint 1| of the release controller at the front box (limit_audit.py)
    learned_excursion_deg: float    # the same for the fully learned controller (an extra, non-release condition)


@dataclass(frozen=True)
class Layout:
    stations: tuple[Station, ...]
    frame: StationFrame
    limits: Limits
    min_box_gap: float
    mask_neighbours: bool           # blank other stations' boxes in each camera image
    learned_stations: tuple[str, ...]   # where the fully learned controller may run
    turn: TurnLimits                # motion.turn_to's limits
    swing: SwingLimits              # motion.swing's limits

    def station(self, name: str) -> Station:
        for s in self.stations:
            if s.name == name:
                return s
        raise KeyError(f"no station {name!r} (stations: {', '.join(self.names)})")

    @property
    def names(self) -> list[str]:
        return [s.name for s in self.stations]


def load_layout(path: str | Path | None = None) -> Layout:
    """Read the layout from YAML. Structure only; call ``validate`` (or ``check``) before using it."""
    path = Path(path) if path is not None else DEFAULT_LAYOUT_PATH
    with Path(path).open() as fh:
        data = yaml.safe_load(fh)
    return layout_from_dict(data)


def layout_from_dict(data: dict) -> Layout:
    try:
        stations = tuple(Station(str(s["name"]), float(s["angle_deg"]), tuple(float(c) for c in s["rgba"]))
                         for s in data["stations"])
        f = data["station_frame"]
        frame = StationFrame(tuple(f["object_x"]), tuple(f["object_y"]),
                             tuple(f["drop_zone"]["center"]), tuple(f["drop_zone"]["size"]))
        lim = data["limits"]
        limits = Limits(float(lim["joint1_limit_deg"]), float(lim["margin_deg"]), float(lim["joint1_excursion_deg"]),
                        float(lim["learned_excursion_deg"]))
        return Layout(stations, frame, limits, float(data["min_box_gap"]), bool(data["mask_neighbours"]),
                      tuple(str(n) for n in data["learned_stations"]), TurnLimits.from_dict(data["turn"]),
                      SwingLimits.from_dict(data["swing"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise LayoutError(f"malformed layout: {exc!r}") from exc


# ------------------------------------------------------------------ geometry
def _segment_distance(p: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
    ab = b - a
    t = 0.0 if not ab.any() else float(np.clip(np.dot(p - a, ab) / np.dot(ab, ab), 0.0, 1.0))
    return float(np.linalg.norm(p - (a + t * ab)))


def _separated(a: np.ndarray, b: np.ndarray) -> bool:
    """Separating-axis test for two convex polygons (corners in order)."""
    for poly in (a, b):
        for i in range(len(poly)):
            edge = poly[(i + 1) % len(poly)] - poly[i]
            axis = np.array([-edge[1], edge[0]])
            pa, pb = a @ axis, b @ axis
            if pa.max() < pb.min() or pb.max() < pa.min():
                return True
    return False


def polygon_distance(a: np.ndarray, b: np.ndarray) -> float:
    """Distance between two convex polygons; 0 if they touch or overlap."""
    if not _separated(a, b):
        return 0.0
    d = math.inf
    for p, q in ((a, b), (b, a)):
        for pt in p:
            for i in range(len(q)):
                d = min(d, _segment_distance(pt, q[i], q[(i + 1) % len(q)]))
    return d


def world_box(layout: Layout, station: Station) -> np.ndarray:
    return to_world(layout.frame.box(), station.theta)


def camera_footprint(cfg: Config) -> np.ndarray:
    """Where the station camera's image corners meet the floor, station frame (the live camera's view)."""
    cam = cfg.camera
    R = look_at_rotation(np.array(cam.eye, float), np.array(cam.target, float), np.array(cam.up, float))
    fy = (cam.height / 2) / math.tan(math.radians(cam.fov_deg) / 2)
    eye = np.array(cam.eye, float)
    corners = []
    for u, v in ((0, 0), (cam.width, 0), (cam.width, cam.height), (0, cam.height)):
        ray = R @ np.array([(u - cam.width / 2) / fy, (v - cam.height / 2) / fy, 1.0])
        if ray[2] >= 0:
            raise LayoutError("the station camera must look down at the floor")
        corners.append((eye + ray * (-eye[2] / ray[2]))[:2])
    return np.array(corners)


def neighbour_masks(layout: Layout, station: Station, cfg: Config) -> list[np.ndarray]:
    """Floor areas (station frame) that ``station``'s camera blanks: every other station's box grown by the cube's
    reach, where it falls inside this camera's view. Empty unless ``layout.mask_neighbours``."""
    if not layout.mask_neighbours:
        return []
    footprint, reach = camera_footprint(cfg), cfg.object.size * math.sqrt(2) / 2
    (x0, x1), (y0, y1) = layout.frame.object_x, layout.frame.object_y
    grown = np.array([[x0 - reach, y0 - reach], [x1 + reach, y0 - reach], [x1 + reach, y1 + reach],
                      [x0 - reach, y1 + reach]])
    masks = []
    for other in layout.stations:
        if other is not station:
            poly = to_station(to_world(grown, other.theta), station.theta)
            if polygon_distance(footprint, poly) == 0.0:
                masks.append(poly)
    return masks


def _looks_red(rgb, cfg: Config) -> bool:
    """The live zone rule (hue at least RED_HUE_MARGIN from red, unless grey or dark), plus the detector's HSV ranges."""
    hue, sat, val = colorsys.rgb_to_hsv(*rgb)
    if not (sat < 0.2 or val < 0.15 or min(hue, 1 - hue) > RED_HUE_MARGIN):
        return True
    hsv = (round(hue * 179), round(sat * 255), round(val * 255))          # OpenCV units
    return any(all(lo[i] <= hsv[i] <= hi[i] for i in range(3)) for lo, hi in cfg.perception.hsv_ranges)


# ------------------------------------------------------------------ validate
def validate(layout: Layout, cfg: Config) -> list[str]:
    """Every problem with ``layout`` for the live config ``cfg``; an empty list means it is safe to use."""
    problems: list[str] = []
    st, fr, lim = layout.stations, layout.frame, layout.limits

    names = [s.name for s in st]
    if len(st) < 2:
        problems.append("need at least two stations")
    if len(set(names)) != len(names):
        problems.append(f"station names must be unique: {names}")
    for s in st:
        if not STATION_NAME.fullmatch(s.name):
            problems.append(f"{s.name}: a station name is STATION_ and one capital letter")
        reach = abs(s.angle_deg) + lim.joint1_excursion_deg + lim.margin_deg
        if reach > lim.joint1_limit_deg:
            problems.append(f"{s.name}: angle {s.angle_deg:g} + excursion {lim.joint1_excursion_deg:g} + margin "
                            f"{lim.margin_deg:g} = {reach:g} deg exceeds the joint-1 limit {lim.joint1_limit_deg:g}")
        if len(s.rgba) != 4 or not all(0 <= c <= 1 for c in s.rgba):
            problems.append(f"{s.name}: rgba must be four values in [0, 1]")
        elif _looks_red(s.rgba[:3], cfg):
            problems.append(f"{s.name}: zone colour {s.rgba[:3]} is red-ish; the camera would take it for the block")

    # The drop zone: inside the box shrunk by the place tolerance, and at least twice the tolerance wide.
    tol = cfg.place.goal_tolerance
    c, half = np.array(fr.drop_center, float), np.array(fr.drop_size, float) / 2
    lo = np.array([fr.object_x[0], fr.object_y[0]]) + tol
    hi = np.array([fr.object_x[1], fr.object_y[1]]) - tol
    if np.any(c - half < lo - 1e-12) or np.any(c + half > hi + 1e-12):
        problems.append(f"drop zone {fr.drop_center} size {fr.drop_size} is not inside the box shrunk by the place "
                        f"tolerance ({tol:g} m): x {lo[0]:.3f}..{hi[0]:.3f}, y {lo[1]:.3f}..{hi[1]:.3f}")
    if np.any(half < tol):
        problems.append(f"drop zone must be at least twice the place tolerance ({2 * tol:g} m) wide")

    # Boxes apart, and no camera seeing another station's box (a cube there reaches half its diagonal out)
    # unless that area is masked; a mask must never cover the station's own box or a cube inside it.
    footprint = camera_footprint(cfg)
    reach = cfg.object.size * math.sqrt(2) / 2
    own = fr.box() + np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * reach
    for i, a in enumerate(st):
        for b in st[i + 1:]:
            gap = polygon_distance(world_box(layout, a), world_box(layout, b))
            if gap < layout.min_box_gap:
                problems.append(f"{a.name} and {b.name}: boxes {gap:.3f} m apart, need {layout.min_box_gap:g}")
        for b in st:
            if b is a:
                continue
            other = to_station(world_box(layout, b), a.theta)
            if polygon_distance(footprint, other) <= reach and not layout.mask_neighbours:
                problems.append(f"{a.name}'s camera can see {b.name}'s box (mask_neighbours is off)")
        for mask in neighbour_masks(layout, a, cfg):
            if polygon_distance(own, mask) == 0.0:
                problems.append(f"{a.name}: a neighbour mask would hide part of its own box")

    for name in layout.learned_stations:
        if name not in names:
            problems.append(f"learned_stations: no station {name}")
            continue
        s = layout.station(name)
        reach_deg = abs(s.angle_deg) + lim.learned_excursion_deg + lim.margin_deg
        if reach_deg > lim.joint1_limit_deg:
            problems.append(f"learned_stations: {name} at {s.angle_deg:g} + {lim.learned_excursion_deg:g} + "
                            f"{lim.margin_deg:g} = {reach_deg:g} deg exceeds the joint-1 limit for the fully learned "
                            "controller")
    return problems


def check(layout: Layout, cfg: Config) -> Layout:
    """``layout`` if ``validate`` finds nothing, else a ``LayoutError`` listing every problem."""
    problems = validate(layout, cfg)
    if problems:
        raise LayoutError("unsafe station layout:\n  " + "\n  ".join(problems))
    return layout
