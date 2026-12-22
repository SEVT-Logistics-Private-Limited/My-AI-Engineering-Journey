"""Everything a skill needs, in one object: the robot, its map, its wrist camera and its collision check."""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import cached_property

import mujoco
import numpy as np

from . import limits
from .camera import Camera
from .house import House
from .nav import Map
from .robot import Robot
from .where import Where
from .world import World

Held = tuple[str, np.ndarray, np.ndarray]
FREE_SPEED = 2 * limits.HAND_SPEED      # hand speed on moves far from everything, unless a person is at the controls
CLEARANCE_M = 0.006                     # planned arm movements keep this far from everything: twice the worst tracking error
CLEARANCE_UNSURE_M = 0.015              # and this far when the robot's own position may be a little off (Stage 3)


class Kit:
    def __init__(self, house: House | None = None):
        self.house = house or House.load()
        self.world = World(self.house)
        self.robot = Robot(self.world)
        self.map = Map(self.house, tuple(s.box for s in self.house.surfaces.values() if s.height == 0))  # blocks lie there
        self.check = Checker(self.world)
        self.free_speed = FREE_SPEED
        self.say: Callable[[str, str], None] = lambda kind, text: None     # progress and recoveries, for logs and the page

    @cached_property
    def camera(self) -> Camera:
        """Made on first use: driving alone needs no graphics."""
        return Camera(self.robot)

    @cached_property
    def floor_camera(self) -> Camera:
        return Camera(self.robot, "base")

    def lose_position(self, seed: int) -> None:
        """Stage 3: from now on the wheels are off, and the robot has to work out where it is (``where.py``)."""
        r = self.robot
        r.where = Where(self.house, tuple(r.pose), lambda: self.floor_camera, seed)
        self.check.keep(CLEARANCE_UNSURE_M)


class Checker:
    """Would the arm touch anything? Asked of the known house before moving; it never sees where blocks really are."""

    def __init__(self, world: World):
        self.world = world
        self.model = copy.copy(world.model)
        self.keep(CLEARANCE_M)
        self.data = mujoco.MjData(self.model)
        self.finger_q = np.array([a for j, a in enumerate(world.model.jnt_qposadr)
                                  if world.is_robot[world.model.body_geomadr[world.model.jnt_bodyid[j]]]
                                  and a not in (*world.base_q, *world.arm_q)])
        self.on_block = self._fingers_on_block()
        self.closing = self._closing()

    def keep(self, clearance: float) -> None:
        """The arm and what it holds stay this far from everything. Not the body: arm moves can't bring it nearer to anything,
        and it may stand 2 cm from a bed or a wall (H27)."""
        w, self.clearance = self.world, clearance
        arm = w.is_robot & (w.model.geom_bodyid != w.model.body("base_link").id)
        self.model.geom_margin[arm] = clearance
        self.model.body_margin[np.unique(w.model.geom_bodyid[arm])] = clearance            # the first filter has its own

    @contextmanager
    def keeping(self, clearance: float) -> Iterator[None]:
        """Another clearance for a while."""
        usual = self.clearance
        self.keep(clearance)
        try:
            yield
        finally:
            self.keep(usual)

    def _fingers_on_block(self) -> np.ndarray:
        """The finger joints when closed on a block. The tips then reach lower than when they are open (H5)."""
        w, d = self.world, mujoco.MjData(self.world.model)
        lo, hi = 0.0, 1.0
        for _ in range(9):
            closed = (lo + hi) / 2
            d.ctrl[w.finger_u] = 255 * closed
            mujoco.mj_step(w.model, d, 150)
            lo, hi = (closed, hi) if w.pad_gap(d) > w.house.block_size else (lo, closed)
        return d.qpos[self.finger_q].copy()

    def _closing(self) -> list[tuple[float, np.ndarray]]:
        """The gap between the fingers and their joints, about every 5 mm from open to closed on nothing. Closed slowly: slammed
        shut, the fingertips tilt."""
        w, d, out = self.world, mujoco.MjData(self.world.model), []
        mujoco.mj_step(w.model, d, 200)
        for closed in np.linspace(0, 1, 18):
            d.ctrl[w.finger_u] = 255 * closed
            mujoco.mj_step(w.model, d, 50)
            out.append((w.pad_gap(d), d.qpos[self.finger_q].copy()))
        return out

    def clash(self, base: np.ndarray, q: np.ndarray, holding: Held | None = None, closed: bool = False) -> str | None:
        """What would touch, or come closer than the clearance, with the robot at ``base`` and the arm at ``q``. None: nothing."""
        return self.nearest(base, q, holding, closed)[1] or None

    def nearest(self, base: np.ndarray, q: np.ndarray, holding: Held | None = None, closed: bool = False,
                fingers: np.ndarray | None = None) -> tuple[float, str]:
        """How far apart the two closest things are that must not touch, and which. Only within the clearance, else (inf, "").

        ``holding``: a block and its place in the hand (position and rotation relative to the grip point).
        ``closed``: the fingers are closed as on a block, which they always are when holding one. ``fingers``: other finger joints."""
        w, d, m = self.world, self.data, self.model
        d.qpos[:] = m.qpos0
        d.qpos[w.base_q], d.qpos[w.arm_q] = base, q
        if fingers is not None:
            d.qpos[self.finger_q] = fingers
        elif holding or closed:
            d.qpos[self.finger_q] = self.on_block
        mujoco.mj_kinematics(m, d)
        if holding:
            block, pos, turned = holding
            i = w.block_q[block]
            at = d.site_xmat[w.pinch].reshape(3, 3)
            d.qpos[i:i + 3] = d.site_xpos[w.pinch] + at @ pos
            turn = np.zeros(4)
            mujoco.mju_mat2Quat(turn, (at @ turned).ravel())
            d.qpos[i + 3:i + 7] = turn
            mujoco.mj_kinematics(m, d)
        mujoco.mj_comPos(m, d)
        mujoco.mj_collision(m, d)
        held = next((g for g, b in w.block_of_geom.items() if holding and b == holding[0]), -1)
        gap, pair = math.inf, None
        for (g1, g2), far in zip(d.contact.geom[:d.ncon], d.contact.dist[:d.ncon], strict=True):
            if far < gap and (not w.allowed[g1, g2] or (held in (g1, g2) and not (w.is_hand[g1] or w.is_hand[g2]))):
                gap, pair = float(far), (int(g1), int(g2))
        return gap, w.describe(pair) if pair else ""


def to_map(pose: np.ndarray, x: float, y: float) -> tuple[float, float]:
    """A point ahead (x) and left (y) of a robot pose, on the map."""
    c, s = math.cos(pose[2]), math.sin(pose[2])
    return float(pose[0] + c * x - s * y), float(pose[1] + s * x + c * y)


def from_map(pose: np.ndarray, x: float, y: float) -> tuple[float, float]:
    """A map point as (ahead, left) of a robot pose."""
    c, s = math.cos(pose[2]), math.sin(pose[2])
    dx, dy = x - pose[0], y - pose[1]
    return float(c * dx + s * dy), float(-s * dx + c * dy)
