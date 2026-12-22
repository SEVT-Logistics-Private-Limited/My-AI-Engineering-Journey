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
    from .camera import Camera

# Wheels. The 2% are the plan's; which way they are off is drawn per run. The jitter is ours: it grows with the way driven.
SCALE = 0.02
SCALE_SIGMA = 0.0125                    # what the estimate expects: 2% is nearly the most (1.6 standard deviations)
JITTER_M = 0.002                        # after one metre (it grows with the square root)
JITTER_TURN = math.radians(0.2)         # after one metre, and after a quarter turn
STILL = 2e-5                            # less than this in one step (m, rad) is the arm shaking the base, not the wheels turning

DICTIONARY = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
# One reading of a marker, measured over 125 random views: 0.3 mm, 0.2 mm and 0.29 degrees. Taken as worse here: readings that
# follow each other are not independent.
READ_M, READ_TURN = 0.0015, math.radians(0.5)
NEAR_M, FAR_M, BESIDE = 0.40, 1.20, 0.75       # where a marker can be read: ahead of the robot's middle, and left or right of that
LOOK_S, IDLE_LOOK_S = 0.1, 0.5
LOOK_AGAIN_M, LOOK_AGAIN_TURN = 0.02, math.radians(2)
DISAGREE = 30.0                         # squared Mahalanobis distance: such a reading is not believed ...
CONVINCED = 3                           # ... unless this many follow each other
ROUNDS = 5
FRESH_M = 0.9                           # a surface is entered only this soon after reading a marker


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
        self.half = house.marker_size / 2
        self.x = np.array([*pose, 0.0, 0.0])
        self.p = np.diag([1e-6, 1e-6, 1e-6, SCALE_SIGMA ** 2, SCALE_SIGMA ** 2])
        self.blind = 0.0                    # metres since a marker was last read
        self.alone = 0.0                    # the same, but not counting what a person drove
        self.since, self.last_look = 0.0, self.x[:3].copy()
        self.doubts = self.read = 0
        self.names: list[str] = []          # what was read, for the log

    def unsure(self) -> float:
        """How far any corner of the robot may be from where it thinks (three standard deviations)."""
        side = math.sqrt(max(float(np.linalg.eigvalsh(self.p[:2, :2])[-1]), 0.0))
        return 3 * (side + math.sqrt(max(float(self.p[2, 2]), 0.0)) * limits.BASE_RADIUS_M)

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
        if math.hypot(moved[0], moved[1]) > LOOK_AGAIN_M or abs(moved[2]) > LOOK_AGAIN_TURN:
            if self.since > IDLE_LOOK_S or (self.since > LOOK_S and self._expected()):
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
    corners, ids, _ = _detector().detectMarkers(cv2.cvtColor(shot.rgb, cv2.COLOR_RGB2GRAY))
    if ids is None or not len(corners):
        return []
    eye, axes = camera.mount()
    h, w = shot.depth.shape
    f = h / 2 / math.tan(shot.fovy / 2)
    out = []
    for found, quad in zip(np.ravel(ids), corners, strict=True):
        px = np.asarray(quad, float).reshape(4, 2)
        ray = np.column_stack([(px[:, 0] + 0.5 - w / 2) / f, -(px[:, 1] + 0.5 - h / 2) / f, -np.ones(4)]) @ axes.T
        on_floor = (eye - ray * (eye[2] / ray[:, 2])[:, None])[:, :2]
        middle, along = on_floor.mean(0), on_floor[1] - on_floor[0] + on_floor[2] - on_floor[3]
        out.append((int(found), float(middle[0]), float(middle[1]), math.atan2(along[1], along[0])))
    return out


def _wrap(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi
