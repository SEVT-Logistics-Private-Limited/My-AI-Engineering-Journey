"""Routes through the house: a 1 cm map from the layout, A*, a smoothed path and a speed for every point of it.

The robot is planned as a circle, so it may turn freely on the way. Surfaces are closer than that circle allows: a
route ends at ``park`` next to a surface, and ``base.py`` drives the last centimetres straight, square to it.
"""

from __future__ import annotations

import copy
import heapq
import math
from collections import deque
from dataclasses import dataclass

import numpy as np

from . import limits
from .house import Box, House, Surface

CELL = 0.01
GROW = limits.BASE_RADIUS_M + limits.NAV_MARGIN_M
STEP = 0.01                             # distance between path points
ROOMY = GROW + 0.10                     # with wheels that slip, a route keeps this far away from things where there is room (H43)
PUSH = 0.05                             # and this part of what is missing is made up for in each round of smoothing
# The acceleration limit is shared between speeding up along the path and turning with it: 0.35**2 * 2 < 0.5**2.
ACCEL_ALONG = ACCEL_ACROSS = 0.7 * limits.ACCEL


class NoRoute(Exception):
    """No way from here to there on the map."""


@dataclass(frozen=True)
class Path:
    """Points 1 cm apart with the highest allowed speed at each."""

    xy: np.ndarray                      # (n, 2)
    speed: np.ndarray                   # (n,)
    length: float

    def at(self, s: float) -> tuple[np.ndarray, np.ndarray, float]:
        """Position, unit direction and speed at distance ``s`` from the start."""
        n = len(self.xy)
        if n == 1:
            return self.xy[0], np.zeros(2), 0.0
        u = min(max(s / self.length, 0.0), 1.0) * (n - 1)
        i = min(int(u), n - 2)
        a, b = self.xy[i], self.xy[i + 1]
        d = b - a
        norm = float(np.linalg.norm(d))
        return a + d * (u - i), d / norm if norm > 1e-9 else np.zeros(2), \
            float(self.speed[i] + (self.speed[i + 1] - self.speed[i]) * (u - i))


class Map:
    """What the robot knows of the house: distance to the nearest wall or furniture for every square centimetre."""

    def __init__(self, house: House, extra: tuple[Box, ...] = ()):
        self.house = house
        half = house.wall_thickness / 2
        closed = [(d.at - half, d.span[0], d.at + half, d.span[1]) if d.axis == "x" else
                  (d.span[0], d.at - half, d.span[1], d.at + half) for d in house.doors.values() if not d.robot]
        self.boxes = np.array([*house.walls(), *closed, *[f["box"] for f in house.furniture.values()], *extra], float)
        self.nx, self.ny = (round(v / CELL) + 1 for v in house.size)
        ys, xs = np.mgrid[0:self.ny, 0:self.nx] * CELL
        self.clear = np.full((self.ny, self.nx), np.inf, np.float32)
        for b in self.boxes:
            np.minimum(self.clear, _box_distance(xs, ys, b), out=self.clear)
        self._open()

    def _open(self) -> None:
        self.free = self.clear >= GROW - 1e-6
        self._free_bytes = self.free.tobytes()
        self._routes: dict[tuple[int, int], np.ndarray] = {}
        self._away: tuple[np.ndarray, np.ndarray] | None = None

    def plus(self, boxes: list[Box]) -> Map:
        """This map with more things on the floor, such as blocks."""
        if not boxes:
            return self
        m = copy.copy(self)
        m.boxes = np.vstack([self.boxes, boxes])
        ys, xs = np.mgrid[0:self.ny, 0:self.nx] * CELL
        m.clear = np.minimum(self.clear, np.min([_box_distance(xs, ys, b) for b in boxes], axis=0)).astype(np.float32)
        m._open()
        return m

    def clearance(self, x: float, y: float) -> float:
        """Exact distance from a point to the nearest wall or furniture (0 inside one)."""
        return float(_box_distance(x, y, self.boxes.T).min())

    def square_clearance(self, x: float, y: float, heading: float, half: float = limits.BASE_HALF_M) -> float:
        """Distance between the robot's square outline and the nearest wall or furniture (0 when they overlap)."""
        c, s = math.cos(heading), math.sin(heading)
        corners = np.array([[x + half * (a * c - b * s), y + half * (a * s + b * c)]
                            for a, b in ((1, 1), (-1, 1), (-1, -1), (1, -1))])
        best = math.inf
        for b in self.boxes:
            if _box_distance(x, y, b) - half * math.sqrt(2) >= best:
                continue
            best = min(best, _convex_gap(corners, np.array([[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]])))
        return best

    def gaps(self, poses: np.ndarray, half: float = limits.BASE_HALF_M) -> np.ndarray:
        """Distance from the robot's square outline to the nearest wall or furniture, for many poses (n, 3) at once.

        The largest gap over the outline's and the boxes' own directions: exact side to side, a little too small
        (never too large) corner to corner."""
        c, s = np.cos(poses[:, 2]), np.sin(poses[:, 2])
        b = self.boxes
        dx = (b[:, 0] + b[:, 2]) / 2 - poses[:, None, 0]
        dy = (b[:, 1] + b[:, 3]) / 2 - poses[:, None, 1]
        hx, hy = (b[:, 2] - b[:, 0]) / 2, (b[:, 3] - b[:, 1]) / 2
        wide = half * (np.abs(c) + np.abs(s))[:, None]
        ca, sa = np.abs(c)[:, None], np.abs(s)[:, None]
        c, s = c[:, None], s[:, None]
        gap = np.max([np.abs(dx) - hx - wide, np.abs(dy) - hy - wide,
                      np.abs(c * dx + s * dy) - half - (ca * hx + sa * hy),
                      np.abs(-s * dx + c * dy) - half - (sa * hx + ca * hy)], axis=0)
        return gap.min(axis=1)

    def is_free(self, x: float, y: float) -> bool:
        i, j = round(y / CELL), round(x / CELL)
        return 0 <= i < self.ny and 0 <= j < self.nx and bool(self.free[i, j])

    def nearest_free(self, x: float, y: float, reach: float = 0.5) -> tuple[float, float]:
        """The free point closest to (x, y); the point itself when it is free."""
        if self.is_free(x, y):
            return x, y
        i0, j0, r = round(y / CELL), round(x / CELL), round(reach / CELL)
        i1, j1 = max(i0 - r, 0), max(j0 - r, 0)
        ii, jj = np.nonzero(self.free[i1:i0 + r + 1, j1:j0 + r + 1])
        if not len(ii):
            raise NoRoute(f"no free floor near ({x:.2f}, {y:.2f})")
        k = int(np.argmin((ii + i1 - y / CELL) ** 2 + (jj + j1 - x / CELL) ** 2))
        return (jj[k] + j1) * CELL, (ii[k] + i1) * CELL

    def way_out(self, pose: np.ndarray, reach: float = 0.8, step: float = 0.02) -> list[tuple[float, float]]:
        """Points to pass, heading kept, from a tight spot next to furniture to the nearest free point of the map."""
        here = np.array([pose[0], pose[1]], float)
        if self.is_free(*here):
            return []
        need = min(limits.SLIDE_MARGIN_M, float(self.gaps(np.asarray(pose, float)[None])[0])) - 1e-3
        try:
            goal = np.array(self.nearest_free(*here))
            if self._swept(here, goal, pose[2], need):
                return [tuple(map(float, goal))]
        except NoRoute:
            pass
        n = round(reach / step)
        ii, jj = np.mgrid[-n:n + 1, -n:n + 1]
        x, y = here[0] + step * jj, here[1] + step * ii
        ok = self.gaps(np.column_stack([x.ravel(), y.ravel(), np.full(x.size, pose[2])])).reshape(x.shape) >= need
        came, todo = {(n, n): (n, n)}, deque([(n, n)])
        while todo:
            c = todo.popleft()
            if self.is_free(float(x[c]), float(y[c])):
                break
            for di, dj in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                k = (c[0] + di, c[1] + dj)
                if 0 <= k[0] <= 2 * n and 0 <= k[1] <= 2 * n and ok[k] and k not in came:
                    came[k] = c
                    todo.append(k)
        else:
            raise NoRoute("no way out from here")
        pts = [c]
        while pts[-1] != (n, n):
            pts.append(came[pts[-1]])
        pts = [np.array([x[p], y[p]]) for p in pts[::-1]]
        out, i = [], 0
        while i < len(pts) - 1:
            i = next(j for j in range(len(pts) - 1, i, -1) if j == i + 1 or self._swept(pts[i], pts[j], pose[2], need))
            out.append(tuple(map(float, pts[i])))
        return out

    def _swept(self, a: np.ndarray, b: np.ndarray, heading: float, need: float) -> bool:
        """Can the robot slide straight from a to b with this much room?"""
        n = max(2, math.ceil(float(np.linalg.norm(b - a)) / 0.01) + 1)
        return bool(self.gaps(np.column_stack([np.linspace(a, b, n), np.full(n, heading)])).min() >= need)

    def park(self, surface: Surface, slide: float = 0.0) -> tuple[float, float]:
        """Where a route to a surface ends: the free point nearest to its stop point, or to the point this far left of it."""
        return self.nearest_free(*surface.stop(slide))

    def route(self, start: tuple[float, float], goal: tuple[float, float], top_speed: float, roomy: bool = False) -> Path:
        """The smoothed shortest path, both ends exact. ``roomy``: rather in the middle of a passage than along its edge. Raises
        ``NoRoute``."""
        for p in (start, goal):
            if not self.is_free(*p):
                raise NoRoute(f"({p[0]:.2f}, {p[1]:.2f}) is too close to a wall or furniture")
        cells = self._astar(start, goal)
        pts = np.column_stack([cells % self.nx, cells // self.nx]) * CELL
        pts[0], pts[-1] = start, goal
        return self._timed(self._smooth(self._shortcut(pts), roomy), top_speed)

    # -- inside ------------------------------------------------------------------------------------------------------

    def _astar(self, start: tuple[float, float], goal: tuple[float, float]) -> np.ndarray:
        nx, free = self.nx, self._free_bytes
        s = round(start[1] / CELL) * nx + round(start[0] / CELL)
        g = round(goal[1] / CELL) * nx + round(goal[0] / CELL)
        if (s, g) in self._routes:
            return self._routes[s, g]
        gx, gy = g % nx, g // nx
        diag = math.sqrt(2)
        moves = [(1, 1.0), (-1, 1.0), (nx, 1.0), (-nx, 1.0),
                 (nx + 1, diag), (nx - 1, diag), (-nx + 1, diag), (-nx - 1, diag)]
        cost, came, done = {s: 0.0}, {s: s}, bytearray(len(free))
        heap = [(0.0, s)]
        while heap:
            _, n = heapq.heappop(heap)
            if n == g:
                break
            if done[n]:
                continue
            done[n] = 1
            c = cost[n]
            for dn, w in moves:
                m = n + dn
                if 0 <= m < len(free) and free[m] and not done[m]:          # the map's rim is never free: no wrap
                    cm = c + w
                    if cm < cost.get(m, math.inf):
                        cost[m], came[m] = cm, n
                        dx, dy = abs(m % nx - gx), abs(m // nx - gy)
                        h = dx + dy + (diag - 2) * min(dx, dy)
                        heapq.heappush(heap, (cm + h * 1.0001, m))
        else:
            raise NoRoute("the way is blocked")
        out = [g]
        while out[-1] != s:
            out.append(came[out[-1]])
        self._routes[s, g] = cells = np.array(out[::-1])
        return cells

    def _line_free(self, a: np.ndarray, b: np.ndarray) -> bool:
        n = max(2, math.ceil(float(np.linalg.norm(b - a)) / (CELL / 2)) + 1)
        p = np.round(np.linspace(a, b, n) / CELL).astype(int)
        return bool(self.free[p[:, 1], p[:, 0]].all())

    def _shortcut(self, pts: np.ndarray) -> np.ndarray:
        """Straight lines wherever they are free, as points ``STEP`` apart."""
        keep, i = [0], 0
        while i < len(pts) - 1:
            lo, hi = i + 1, len(pts) - 1
            if not self._line_free(pts[i], pts[hi]):
                while hi - lo > 1:                                # the furthest visible point, by halving
                    mid = (lo + hi) // 2
                    lo, hi = (mid, hi) if self._line_free(pts[i], pts[mid]) else (lo, mid)
                hi = lo
            keep.append(hi)
            i = hi
        return _resample(pts[keep])

    def _smooth(self, pts: np.ndarray, roomy: bool = False, rounds: int = 1500) -> np.ndarray:
        """Round the corners without leaving the free floor: every point moves toward its neighbours' middle, and when ``roomy``
        also away from what is near."""
        p = pts.copy()
        if len(p) < 3:
            return p
        if roomy and self._away is None:
            self._away = tuple(np.gradient(self.clear, CELL))
        for k in range(rounds):
            reach = 8 if k < rounds // 2 else 2                   # far neighbours first: rounder corners, sooner
            if len(p) <= 2 * reach:
                reach = 1
            q = p.copy()
            q[reach:-reach] = 0.5 * p[reach:-reach] + 0.25 * (p[:-2 * reach] + p[2 * reach:])
            if roomy:
                i, j = np.round(p[reach:-reach] / CELL).astype(int).T[::-1]
                more = PUSH * np.maximum(ROOMY - self.clear[i, j], 0.0)
                q[reach:-reach] += np.column_stack([more * self._away[1][i, j], more * self._away[0][i, j]])
            c = np.round(q / CELL).astype(int)
            ok = self.free[c[:, 1], c[:, 0]]
            p[ok] = q[ok]
        return _resample(p)

    def _timed(self, pts: np.ndarray, top: float) -> Path:
        n = len(pts)
        if n < 3:
            return Path(pts, np.full(n, min(top, limits.SPEED_FINAL)), float(np.linalg.norm(pts[-1] - pts[0])))
        ds = float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum()) / (n - 1)
        w = min(5, (n - 1) // 2)                                  # curvature over 10 cm, not over grid noise
        a, b, c = pts[:-2 * w], pts[w:-w], pts[2 * w:]
        u, v = b - a, c - b
        turn = np.abs(np.arctan2(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0], (u * v).sum(1)))
        bend = np.zeros(n)
        bend[w:-w] = turn / (w * ds)
        near = np.max([np.roll(bend, k) for k in range(-w, w + 1)], axis=0)
        speed = np.minimum(top, np.sqrt(ACCEL_ACROSS / np.maximum(near, 1e-6)))
        speed[0] = speed[-1] = 0.0
        for order in (range(1, n), range(n - 2, -1, -1)):         # speed up, then slow down, in time
            step = 1 if order.step == 1 else -1
            for i in order:
                speed[i] = min(speed[i], math.sqrt(speed[i - step] ** 2 + 2 * ACCEL_ALONG * ds))
        return Path(pts, speed, ds * (n - 1))


def _box_distance(x, y, b):
    dx = np.maximum(np.maximum(b[0] - x, x - b[2]), 0.0)
    dy = np.maximum(np.maximum(b[1] - y, y - b[3]), 0.0)
    return np.hypot(dx, dy)


def _resample(p: np.ndarray) -> np.ndarray:
    d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    if d[-1] < 1e-9:
        return p[:1].copy()
    keep = np.r_[True, np.diff(d) > 1e-12]
    d, p = d[keep], p[keep]
    t = np.linspace(0.0, d[-1], max(2, math.ceil(d[-1] / STEP) + 1))
    return np.column_stack([np.interp(t, d, p[:, 0]), np.interp(t, d, p[:, 1])])


def _convex_gap(a: np.ndarray, b: np.ndarray) -> float:
    """Distance between two convex outlines, 0 when they overlap."""
    for poly in (a, b):                                           # a line between them exists: they do not overlap
        e = np.roll(poly, -1, axis=0) - poly
        for nx, ny in np.column_stack([-e[:, 1], e[:, 0]]):
            pa, pb = a @ (nx, ny), b @ (nx, ny)
            if pa.max() < pb.min() or pb.max() < pa.min():
                break
        else:
            continue
        break
    else:
        return 0.0
    return min(_points_to_outline(a, b), _points_to_outline(b, a))


def _points_to_outline(p: np.ndarray, poly: np.ndarray) -> float:
    q = np.roll(poly, -1, axis=0) - poly
    r = p[:, None, :] - poly[None, :, :]
    t = np.clip((r * q).sum(2) / (q * q).sum(1), 0.0, 1.0)
    return float(np.linalg.norm(r - t[..., None] * q, axis=2).min())
