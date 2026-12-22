"""Everything a skill needs, in one object: the robot, its map, its wrist camera and its collision check."""

from __future__ import annotations

import copy
import math
from collections.abc import Callable
from functools import cached_property

import mujoco
import numpy as np

from .camera import Camera
from .house import House
from .nav import Map
from .robot import Robot
from .world import World

Held = tuple[str, np.ndarray, np.ndarray]
CLEARANCE_M = 0.003                     # planned arm movements keep at least this far from everything


class Kit:
    def __init__(self, house: House | None = None):
        self.house = house or House.load()
        self.world = World(self.house)
        self.robot = Robot(self.world)
        self.map = Map(self.house)
        self.check = Checker(self.world)
        self.say: Callable[[str, str], None] = lambda kind, text: None     # progress and recoveries, for logs and the page

    @cached_property
    def camera(self) -> Camera:
        """Made on first use: driving alone needs no graphics."""
        return Camera(self.robot)


class Checker:
    """Would the arm touch anything? Asked of the known house before moving; it never sees where blocks really are."""

    def __init__(self, world: World):
        self.world = world
        self.model = copy.copy(world.model)
        self.model.geom_margin[world.is_robot] = CLEARANCE_M
        self.data = mujoco.MjData(self.model)

    def clash(self, base: np.ndarray, q: np.ndarray, holding: Held | None = None) -> str | None:
        """What would touch with the robot at ``base`` and the arm at ``q``, or None.

        ``holding``: a block and its place in the hand (position and rotation relative to the grip point)."""
        w, d, m = self.world, self.data, self.model
        d.qpos[:] = m.qpos0
        d.qpos[w.base_q], d.qpos[w.arm_q] = base, q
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
        for g1, g2 in d.contact.geom[:d.ncon]:
            if not w.allowed[g1, g2] or (held in (g1, g2) and not (w.is_hand[g1] or w.is_hand[g2])):
                return w.describe((int(g1), int(g2)))
        return None


def to_map(pose: np.ndarray, x: float, y: float) -> tuple[float, float]:
    """A point ahead (x) and left (y) of a robot pose, on the map."""
    c, s = math.cos(pose[2]), math.sin(pose[2])
    return float(pose[0] + c * x - s * y), float(pose[1] + s * x + c * y)


def from_map(pose: np.ndarray, x: float, y: float) -> tuple[float, float]:
    """A map point as (ahead, left) of a robot pose."""
    c, s = math.cos(pose[2]), math.sin(pose[2])
    dx, dy = x - pose[0], y - pose[1]
    return float(c * dx + s * dy), float(-s * dx + c * dy)
