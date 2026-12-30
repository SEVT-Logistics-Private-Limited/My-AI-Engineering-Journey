"""The cameras: colour and depth pictures, and where in the house each pixel is.

One draw gives both pictures. Rendering is slow on a CPU (about 70 ms), so skills take pictures only when looking.
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass

import mujoco
import numpy as np

from .robot import Robot

WIDTH, HEIGHT = 320, 240


@dataclass(frozen=True)
class Picture:
    rgb: np.ndarray                     # (h, w, 3) uint8
    depth: np.ndarray                   # (h, w) metres along the view direction
    eye: np.ndarray                     # camera position, in the robot's own estimate of the map frame
    axes: np.ndarray                    # columns: right, up, backwards
    fovy: float

    def points(self, rows: np.ndarray, cols: np.ndarray) -> np.ndarray:
        """Map-frame points (n, 3) of the given pixels."""
        h, w = self.depth.shape
        f = h / 2 / math.tan(self.fovy / 2)
        z = self.depth[rows, cols]
        local = np.column_stack([(cols + 0.5 - w / 2) / f * z, -(rows + 0.5 - h / 2) / f * z, -z])
        return self.eye + local @ self.axes.T


@functools.cache
def _graphics() -> mujoco.GLContext:
    """One for the whole process. MuJoCo frees an old camera's pictures in whichever context is active, so with one context
    per camera an old robot that Python cleans up could blind a new one (docs/failures.md, H17)."""
    return mujoco.GLContext(WIDTH, HEIGHT)


class Camera:
    """Takes pictures with one of the robot's cameras. Needs MUJOCO_GL=egl or osmesa when there is no screen."""

    def __init__(self, robot: Robot, name: str = "wrist", size: tuple[int, int] = (WIDTH, HEIGHT)):
        self.robot, self.size = robot, size
        m = robot.world.model
        _graphics().make_current()
        self.scene = mujoco.MjvScene(m, maxgeom=300)
        self.option = mujoco.MjvOption()
        self.context = self._context(m)
        self.view = mujoco.MjvCamera()
        self.view.type = mujoco.mjtCamera.mjCAMERA_FIXED
        self.rect = mujoco.MjrRect(0, 0, *size)
        self.near, self.far = (float(v) * m.stat.extent for v in (m.vis.map.znear, m.vis.map.zfar))
        self.count = 0
        self._use(name)

    def _context(self, m: mujoco.MjModel) -> mujoco.MjrContext:
        return mujoco.MjrContext(m, mujoco.mjtFontScale.mjFONTSCALE_100)

    def _use(self, name: str) -> None:
        m = self.robot.world.model
        self.id = self.view.fixedcamid = m.camera(name).id
        self.fovy = math.radians(float(m.cam_fovy[self.id]))

    def take(self) -> Picture:
        world, (w, h) = self.robot.world, self.size
        _graphics().make_current()
        mujoco.mjr_setBuffer(mujoco.mjtFramebuffer.mjFB_OFFSCREEN, self.context)
        mujoco.mjv_updateScene(world.model, world.data, self.option, None, self.view,
                               mujoco.mjtCatBit.mjCAT_ALL, self.scene)
        self.scene.flags[mujoco.mjtRndFlag.mjRND_SHADOW] = 0
        self.scene.flags[mujoco.mjtRndFlag.mjRND_REFLECTION] = 0
        mujoco.mjr_render(self.rect, self.scene, self.context)
        rgb, z = np.zeros((h, w, 3), np.uint8), np.zeros((h, w), np.float32)
        mujoco.mjr_readPixels(rgb, z, self.rect, self.context)
        depth = self.near / (1 - z.astype(np.float64) * (1 - self.near / self.far))
        self.count += 1
        eye, axes = self.pose()
        return Picture(rgb[::-1].copy(), depth[::-1].copy(), eye, axes, self.fovy)

    def pose(self) -> tuple[np.ndarray, np.ndarray]:
        """The camera's place on the map as the robot knows it: joint angles, plus its own estimate of where it stands."""
        d, base = self.robot.world.data, self.robot.world.base_pose()
        turn = self.robot.pose[2] - base[2]
        c, s = math.cos(turn), math.sin(turn)
        r = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
        eye = r @ (d.cam_xpos[self.id] - [base[0], base[1], 0]) + [self.robot.pose[0], self.robot.pose[1], 0]
        return eye, r @ d.cam_xmat[self.id].reshape(3, 3)

    def mount(self) -> tuple[np.ndarray, np.ndarray]:
        """Where the camera sits on the robot: position and axes (columns: right, up, backwards), seen from its middle."""
        d, (x, y, th) = self.robot.world.data, self.robot.world.base_pose()
        c, s = math.cos(th), math.sin(th)
        r = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]])
        return r @ (d.cam_xpos[self.id] - [x, y, 0]), r @ d.cam_xmat[self.id].reshape(3, 3)

    def close(self) -> None:
        _graphics().make_current()
        self.context.free()


class CeilingCameras(Camera):
    """One above every fetch room. They hang still at places the robot knows, and share one large drawing buffer. Edges are not
    smoothed: a block is 7 to 13 pixels wide, and a mixed colour at its edge is no block's colour."""

    def __init__(self, robot: Robot):
        self.ceiling = robot.world.house.ceiling
        self.at = next(iter(self.ceiling.values()))
        super().__init__(robot, f"ceiling_{self.at.room}", self.at.size)

    def _context(self, m: mujoco.MjModel) -> mujoco.MjrContext:
        """MuJoCo takes the size of the buffer from the model: changed for this one only."""
        g, q = m.vis.global_, m.vis.quality
        usual = g.offwidth, g.offheight, q.offsamples
        g.offwidth, g.offheight, q.offsamples = *self.size, 0
        try:
            return super()._context(m)
        finally:
            g.offwidth, g.offheight, q.offsamples = usual

    def look(self, room: str) -> Picture:
        self.at = self.ceiling[room]
        self._use(f"ceiling_{room}")
        return self.take()

    def pose(self) -> tuple[np.ndarray, np.ndarray]:
        return np.array([self.at.x, self.at.y, self.at.z]), np.eye(3)
