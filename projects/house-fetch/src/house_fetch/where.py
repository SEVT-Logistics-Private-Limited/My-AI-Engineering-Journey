"""Stage 3: the robot does not know exactly where it is. It works it out from its wheels and from markers on the floor.

``Slip`` is the simulated flaw: wheel sensors that are 2% off in distance and in turning, and jitter. ``Where`` is the robot's
own estimate (an extended Kalman filter): it adds up what the wheels report, also learns by how much they are off, and corrects
itself with every ArUco marker the base camera reads. Nothing here uses the simulator's true position except ``Slip``.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Iterator
from functools import cache
from typing import TYPE_CHECKING

import cv2
import numpy as np

from . import limits
from .house import House, Marker

if TYPE_CHECKING:
    from .camera import Camera, Picture

# Wheels. The 2% are the plan's; which way they are off is drawn per run. The jitter is ours: it grows with the way driven.
SCALE = 0.02
SCALE_SIGMA = 0.0125                    # what the estimate expects: 2% is nearly the most (1.6 standard deviations)
JITTER_M = 0.002                        # after one metre (it grows with the square root)
JITTER_TURN = math.radians(0.2)         # after one metre, and after a quarter turn
STILL = 2e-5                            # less than this in one step (m, rad) is the arm shaking the base, not the wheels turning

DICTIONARY = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
# One reading of a marker. The worst of 1,423 random views was 0.3 mm and 0.13 degrees off; with blocks lying on it 0.19 degrees
# (H42). Taken as worse here: readings that follow each other are not independent.
READ_M, READ_TURN = 0.0015, math.radians(0.5)
SHEET_M = 0.0005                        # a marker is a sheet this thick
GRID = 4                                # points compared along each side of one of the marker's 8 x 8 modules
SOFT = 0.15                             # picture and pattern are both blurred by this part of a module
MATCH = 0.8                             # and must agree this well (correlation), or it is not believed to be this marker
ODD = 0.2                               # a point this much too dark or too bright (part of the contrast) counts for a quarter
IN_VIEW = 0.6                           # so much of the marker must be in the picture
FIT_ROUNDS = 20
NEAR_M, FAR_M, BESIDE = 0.40, 1.20, 0.75       # where a marker can be read: ahead of the robot's middle, and left or right of that
LOOK_S, IDLE_LOOK_S = 0.1, 0.5
LOOK_M = 0.055                          # with a marker ahead also this far apart: going faster, it must not read fewer (H58)
LOOK_AGAIN_M, LOOK_AGAIN_TURN = 0.02, math.radians(2)
STILL_LOOK_M, STILL_LOOK_S = 0.05, 1.0  # this unsure, it also looks while it stands still: the lens may have been covered (H44)
DISAGREE = 30.0                         # squared Mahalanobis distance: such a reading is not believed ...
CONVINCED = 3                           # ... unless this many follow each other
ROUNDS = 5
FRESH_M = 0.9                           # a surface is entered only this soon after reading a marker
# Wheels 2% off in distance and in turning, both the same way, are 2.3 standard deviations: hardly more than this part of the claim.
SURELY = 0.75
BY_CHANCE_M = 0.03                      # the rest of a large claim is chance, and adds up to no more than this
SURE_M = 0.03                           # sure to this: it may slide along a table as near as it stands


@cache
def picture(marker: int, module: int = 24) -> np.ndarray:
    """The marker as printed: 6 x 6 modules and a white rim of one."""
    out = np.full((8 * module, 8 * module), 255, np.uint8)
    out[module:-module, module:-module] = cv2.aruco.generateImageMarker(DICTIONARY, marker, 6 * module)
    return out


class Slip:
    """What the wheel sensors report instead of the true movement."""

    def __init__(self, seed: int):
        self.rng = np.random.default_rng([seed, 3])
        self.distance, self.turning = 1 + SCALE * self.rng.choice([-1.0, 1.0], 2)

    def __call__(self, ahead: float, left: float, turn: float) -> tuple[float, float, float]:
        far = math.hypot(ahead, left)
        if far < STILL and abs(turn) < STILL:
            return ahead, left, turn
        a, b, c = self.rng.standard_normal(3)
        shake = JITTER_M * math.sqrt(far)
        return (ahead * self.distance + shake * a, left * self.distance + shake * b,
                turn * self.turning + JITTER_TURN * math.sqrt(far + abs(turn) / (math.pi / 2)) * c)


class Where:
    """The robot's estimate of its place on the map: x, y, heading, and how much its wheels are off."""

    def __init__(self, house: House, pose: tuple[float, float, float], eye: Callable[[], Camera], seed: int):
        self.eye, self.slip = eye, Slip(seed)
        self.markers = {k.id: k for k in house.markers}
        self.spots = np.array([[k.x, k.y] for k in house.markers])
        self.x = np.array([*pose, 0.0, 0.0])
        self.p = np.diag([1e-6, 1e-6, 1e-6, SCALE_SIGMA ** 2, SCALE_SIGMA ** 2])
        self.blind = 0.0                    # metres since a marker was last read
        self.alone = 0.0                    # the same, but not counting what a person drove
        self.since, self.last_look = 0.0, self.x[:3].copy()
        self.doubts = self.read = 0
        self.names: list[str] = []          # what was read, for the log

    def unsure(self) -> float:
        """How far any corner of the robot may be from where it thinks (three standard deviations)."""
        return float(_claim(self.p[None])[0])

    def unsure_then(self, poses: np.ndarray) -> np.ndarray:
        """The same once it has gone on from here to each of these poses (n, 3) without reading a marker. On the way, the error of
        its heading becomes an error of its place: after a lot of turning that is centimetres within a second (H41)."""
        d = np.asarray(poses, float).reshape(-1, 3) - self.x[:3]
        ex, ey, turn = d[:, 0], d[:, 1], (d[:, 2] + math.pi) % (2 * math.pi) - math.pi
        far, f = np.hypot(ex, ey), np.tile(np.eye(5), (len(d), 1, 1))
        f[:, 0, 2], f[:, 1, 2], f[:, 0, 3], f[:, 1, 3], f[:, 2, 4] = -ey, ex, ex, ey, turn
        p = f @ self.p @ f.transpose(0, 2, 1)
        for i, grown in ((0, JITTER_M ** 2 * far), (1, JITTER_M ** 2 * far),
                         (2, JITTER_TURN ** 2 * (far + np.abs(turn) / (math.pi / 2)))):
            p[:, i, i] += grown
        return _claim(p)

    @staticmethod
    def room(claim: np.ndarray) -> np.ndarray:
        """The room to leave for being this unsure. All of it, unless it is very much: then nobody could get out of a hall (H44)."""
        return SURELY * claim + np.minimum((1 - SURELY) * claim, BY_CHANCE_M)

    def may_go(self, poses: np.ndarray, gaps: np.ndarray, here: float, least: float) -> np.ndarray:
        """Is there room at these poses, ``gaps`` from the nearest thing, to stay ``least`` from it wherever the robot really is?
        Standing nearer than that already (``here``), it may still move away, and also along things for as long as it surely keeps
        ``least``: not for metres with a heading it hardly knows (H41)."""
        then = self.unsure_then(poses)
        along = (gaps >= here) & ((gaps >= least + SURELY * then) | (then <= SURE_M))
        return (gaps >= least + self.room(then)) | along | (gaps - then >= here - self.unsure())

    def unsure_at(self, x: float, y: float) -> tuple[float, float]:
        """The same for one point of the robot, along the map's x and y. ``x``, ``y``: from its middle, in the map's directions."""
        p = self.p
        return (3 * math.sqrt(max(p[0, 0] - 2 * y * p[0, 2] + y * y * p[2, 2], 0.0)),
                3 * math.sqrt(max(p[1, 1] + 2 * x * p[1, 2] + x * x * p[2, 2], 0.0)))

    def step(self, ahead: float, left: float, turn: float) -> np.ndarray:
        """One control step: the wheels moved by this much (truth). Returns the new estimate."""
        self._wheels(*self.slip(ahead, left, turn))
        far = math.hypot(ahead, left)
        self.blind += far
        self.alone += far
        self.since += limits.TICK_S
        moved = self.x[:3] - self.last_look
        on = math.hypot(moved[0], moved[1])
        if on > LOOK_AGAIN_M or abs(moved[2]) > LOOK_AGAIN_TURN or (self.since > STILL_LOOK_S and self.unsure() > STILL_LOOK_M):
            if self.since > IDLE_LOOK_S or ((self.since > LOOK_S or on > LOOK_M) and self._expected()):
                self.look()
        return self.x[:3].copy()

    def _wheels(self, ahead: float, left: float, turn: float) -> None:
        x, far = self.x, math.hypot(ahead, left)
        k, kt = 1 + x[3], 1 + x[4]
        c, s = math.cos(x[2] + kt * turn / 2), math.sin(x[2] + kt * turn / 2)
        ex, ey = c * ahead - s * left, s * ahead + c * left
        x[0] += k * ex
        x[1] += k * ey
        x[2] += kt * turn
        if far < STILL and abs(turn) < STILL:
            return
        f = np.eye(5)
        f[0, 2], f[1, 2], f[0, 3], f[1, 3], f[2, 4] = -k * ey, k * ex, ex, ey, turn
        self.p = f @ self.p @ f.T
        self.p[[0, 1], [0, 1]] += JITTER_M ** 2 * far
        self.p[2, 2] += JITTER_TURN ** 2 * (far + abs(turn) / (math.pi / 2))

    def _expected(self) -> bool:
        """Is a marker where the base camera can see it?"""
        d = self.spots - self.x[:2]
        c, s = math.cos(self.x[2]), math.sin(self.x[2])
        ahead, side = d @ (c, s), np.abs(d @ (-s, c))
        return bool(((ahead > NEAR_M) & (ahead < FAR_M) & (side < BESIDE * ahead)).any())

    def reading_poses(self, name: str) -> Iterator[tuple[float, float, float]]:
        """Where to stand to read a surface's marker: straight behind it first, then from its sides."""
        k = next(k for k in self.markers.values() if k.name == name)
        for turn, far in itertools.product((0, 30, -30, 60, -60, 90, -90, 135, -135, 180), (0.50, 0.60, 0.75, 0.90)):
            a = k.heading + math.radians(turn)
            yield k.x - far * math.cos(a), k.y - far * math.sin(a), a

    def nearest(self) -> float | None:
        """The angle to the nearest marker the camera could read by turning on the spot; None if there is none."""
        d = self.spots - self.x[:2]
        far = np.hypot(*d.T)
        far[(far < NEAR_M) | (far > FAR_M)] = np.inf
        i = int(far.argmin())
        return _wrap(math.atan2(d[i, 1], d[i, 0]) - self.x[2]) if np.isfinite(far[i]) else None

    def look(self) -> int:
        """Take a picture of the floor ahead and correct the estimate with every marker in it. Returns how many were read."""
        self.since, self.last_look = 0.0, self.x[:3].copy()
        n = 0
        for marker, ahead, left, turned in read(self.eye()):
            if marker in self.markers:
                n += self._correct(marker, ahead, left, turned)
        if n:
            self.blind = self.alone = 0.0
            self.read += n
        return n

    def _correct(self, marker: int, ahead: float, left: float, turned: float) -> bool:
        noise = np.diag([READ_M ** 2, READ_M ** 2, READ_TURN ** 2])
        k, x = self.markers[marker], self.x
        off, h = self._against(k, x, ahead, left, turned)
        spread = h @ self.p @ h.T + noise
        if off @ np.linalg.solve(spread, off) > DISAGREE:
            self.doubts += 1
            if self.doubts < CONVINCED:
                return False
            self.p[:3, :3] += np.diag([0.5 ** 2, 0.5 ** 2, 0.3 ** 2])      # it was the robot that was wrong
            return self._correct(marker, ahead, left, turned) if self.doubts == CONVINCED else False
        self.doubts = 0
        # Worked out again from each better estimate: after a long way without markers the heading is degrees off, and one
        # straight-line step would leave centimetres while claiming millimetres (docs/failures.md, H12).
        for _ in range(ROUNDS):
            off, h = self._against(k, self.x, ahead, left, turned)
            gain = self.p @ h.T @ np.linalg.inv(h @ self.p @ h.T + noise)
            self.x = x + gain @ (off - h @ (x - self.x))
        keep = np.eye(5) - gain @ h
        self.p = keep @ self.p @ keep.T + gain @ noise @ gain.T
        if not self.names or self.names[-1] != k.name:
            self.names.append(k.name)
        return True

    @staticmethod
    def _against(k: Marker, x: np.ndarray, ahead: float, left: float, turned: float) -> tuple[np.ndarray, np.ndarray]:
        """The reading minus what the robot should have read at ``x``, and how that changes with ``x``."""
        c, s = math.cos(x[2]), math.sin(x[2])
        dx, dy = k.x - x[0], k.y - x[1]
        a, b = c * dx + s * dy, -s * dx + c * dy
        return (np.array([ahead - a, left - b, _wrap(turned - (k.heading - x[2]))]),
                np.array([[-c, -s, b, 0, 0], [s, -c, -a, 0, 0], [0, 0, -1.0, 0, 0]]))


@cache
def _detector() -> cv2.aruco.ArucoDetector:
    p = cv2.aruco.DetectorParameters()
    p.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    return cv2.aruco.ArucoDetector(DICTIONARY, p)


def read(camera: Camera) -> list[tuple[int, float, float, float]]:
    """The markers on the floor in front of the robot: id, metres ahead and left of its middle, and how they are turned."""
    shot = camera.take()
    grey = cv2.cvtColor(shot.rgb, cv2.COLOR_RGB2GRAY)
    corners, ids, _ = _detector().detectMarkers(grey)
    if ids is None or not len(corners):
        return []
    view, module = _View(shot, *camera.mount()), camera.robot.world.house.marker_size / 6
    out = []
    for found, quad in zip(np.ravel(ids), corners, strict=True):
        on_floor = view.floor(np.asarray(quad, float).reshape(4, 2))
        middle, along = on_floor.mean(0), on_floor[1] - on_floor[0] + on_floor[2] - on_floor[3]
        spot = _fit(grey, view, int(found), np.array([*middle, math.atan2(along[1], along[0])]), module)
        if spot is not None:
            out.append((int(found), *spot))
    return out


class _View:
    """The camera above the sheets on the floor: from the picture to metres ahead and left of the robot, and back."""

    def __init__(self, shot: Picture, eye: np.ndarray, axes: np.ndarray):
        self.eye, self.axes = eye - [0, 0, SHEET_M], axes
        self.h, self.w = shot.depth.shape
        self.f = self.h / 2 / math.tan(shot.fovy / 2)

    def floor(self, px: np.ndarray) -> np.ndarray:
        ray = np.column_stack([(px[:, 0] + 0.5 - self.w / 2) / self.f, -(px[:, 1] + 0.5 - self.h / 2) / self.f,
                               -np.ones(len(px))]) @ self.axes.T
        return (self.eye - ray * (self.eye[2] / ray[:, 2])[:, None])[:, :2]

    def picture(self, floor: np.ndarray) -> np.ndarray:
        v = (np.column_stack([floor, np.zeros(len(floor))]) - self.eye) @ self.axes
        return np.column_stack([self.w / 2 - self.f * v[:, 0] / v[:, 2], self.h / 2 + self.f * v[:, 1] / v[:, 2]]) - 0.5


# The points of a marker that are compared: ahead and left of its middle, in modules, row by row from its upper left corner.
_AT = (np.arange(8 * GRID) + 0.5) / GRID - 4
_POINTS = np.column_stack([np.tile(_AT, len(_AT)), np.repeat(-_AT, len(_AT))])


@cache
def _pattern(marker: int) -> np.ndarray:
    """How bright each of these points should be."""
    p = cv2.GaussianBlur(picture(marker, GRID).astype(np.float32), (0, 0), SOFT * GRID, borderType=cv2.BORDER_REPLICATE)
    return p.ravel().astype(float)


def _fit(grey: np.ndarray, view: _View, marker: int, spot: np.ndarray, module: float) -> tuple[float, float, float] | None:
    """Moves and turns the known pattern until it lies on the one in the picture. None: it does not look like this marker.

    The four corners alone are not enough: far away one of them is easily a pixel off, which turns the marker by up to six
    degrees, and at the edge of the picture one may be missing (H40). Here a thousand points decide, and only three numbers
    are open."""
    def lies(s: np.ndarray) -> np.ndarray:
        c, d = module * math.cos(s[2]), module * math.sin(s[2])
        return view.picture(s[:2] + _POINTS @ [[c, d], [-d, c]])

    def shade(image: np.ndarray, px: np.ndarray) -> np.ndarray:
        x, y = px.astype(np.float32).T[:, None]
        return cv2.remap(image, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0].astype(float)

    def visible(px: np.ndarray) -> np.ndarray:
        return ((px > 1) & (px < [view.w - 2, view.h - 2])).all(1)

    want, side = _pattern(marker), len(_AT)
    px = lies(spot)
    a, b = px[-1] - px[0], px[side - 1] - px[-side]
    soft = cv2.GaussianBlur(grey.astype(np.float32), (0, 0), max(SOFT / 8 * math.sqrt(abs(a[0] * b[1] - a[1] * b[0]) / 2), 0.1),
                            borderType=cv2.BORDER_REPLICATE)
    across, down = (cv2.Sobel(soft, cv2.CV_32F, *d, ksize=3, scale=1 / 8) for d in ((1, 0), (0, 1)))
    weight = np.ones(len(want))
    for _ in range(FIT_ROUNDS):
        ok = visible(px)
        if ok.mean() < IN_VIEW:
            return None
        ax, ay = shade(across, px), shade(down, px)
        change = []
        for step in 1e-3 * np.eye(3):
            to = (lies(spot + step) - px) / 1e-3
            change.append(ax * to[:, 0] + ay * to[:, 1])
        # The picture's own brightness and contrast are open, too.
        rows, now, count = np.column_stack([*change, -np.ones(len(want)), -want]), shade(soft, px), np.sqrt(weight) * ok
        by = np.linalg.lstsq(rows * count[:, None], -now * count, rcond=None)[0]
        # A block that lies on the marker must not pull it: what does not fit counts for little from now on (H41).
        weight = (1 + ((now + rows @ by) / (ODD * max(abs(by[4]) * 255, 1))) ** 2) ** -2.0
        spot = spot + by[:3]
        px = lies(spot)
        if np.abs(by[:3]).max() < 1e-5:
            break
    ok = visible(px)
    seen = shade(soft, px)[ok]
    if ok.mean() < IN_VIEW or seen.std() < 1 or np.corrcoef(seen, want[ok])[0, 1] < MATCH:
        return None
    return float(spot[0]), float(spot[1]), _wrap(float(spot[2]))


def _claim(p: np.ndarray) -> np.ndarray:
    """Three standard deviations of the robot's place, and of its heading as felt at its corners, for each of these covariances."""
    a, b, c = p[:, 0, 0], p[:, 1, 1], p[:, 0, 1]
    most = (a + b) / 2 + np.hypot((a - b) / 2, c)                  # along its longest direction
    return 3 * (np.sqrt(np.maximum(most, 0.0)) + np.sqrt(np.maximum(p[:, 2, 2], 0.0)) * limits.BASE_RADIUS_M)


def _wrap(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi
