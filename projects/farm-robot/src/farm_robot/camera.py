"""The robot's cameras in the field. House Fetch's own draw at most 300 shapes and no shadows; a field needs both."""

from __future__ import annotations

import math

import mujoco
import numpy as np
from house_fetch.camera import Camera, Picture, _graphics
from house_fetch.robot import Robot

MAX_SHAPES = 30000                      # 1,000 plants have about 19,000
HIDDEN = 5                              # MuJoCo draws only groups 0 to 2
# The sun draws shadows only in a square of the field (``shadowclip`` in world.py). It goes along with the camera.
AHEAD = 0.6                             # the middle of the square is this far in front of the lens


class FieldCamera(Camera):
    """Pictures of ``size``, with shadows. ``name`` is one of the robot's cameras. Plants further away than ``within`` are left out
    (only the thin codes of their labels stay: they are one shape for 250 plants)."""

    def __init__(self, robot: Robot, name: str = "wrist", size: tuple[int, int] | None = None, within: float | None = None):
        settings = robot.world.field.settings
        super().__init__(robot, name, size or tuple(settings["photo"]))
        self.within = within or settings["draw_within"]
        self.scene = mujoco.MjvScene(robot.world.model, maxgeom=MAX_SHAPES)

    def take(self) -> Picture:
        return self._picture(*self.pose())

    def take_from(self, eye: tuple[float, float, float], target: tuple[float, float, float]) -> Picture:
        """A picture from any place, as the wrist camera would take it there. For checks and for people, not for the robot."""
        robots, d = self.view, np.subtract(target, eye)
        v = self.view = mujoco.MjvCamera()
        v.lookat, v.distance = target, float(np.linalg.norm(d))
        v.azimuth, v.elevation = math.degrees(math.atan2(d[1], d[0])), math.degrees(math.asin(d[2] / v.distance))
        ahead = d / v.distance
        right = np.cross(ahead, [0, 0, 1])
        right /= np.linalg.norm(right)
        try:
            return self._picture(np.array(eye, float), np.column_stack([right, np.cross(right, ahead), -ahead]))
        finally:
            self.view = robots

    def _picture(self, eye: np.ndarray, axes: np.ndarray) -> Picture:
        w, h = self.size
        world, free = self.robot.world, self.view.type == mujoco.mjtCamera.mjCAMERA_FREE
        _graphics().make_current()
        mujoco.mjr_setBuffer(mujoco.mjtFramebuffer.mjFB_OFFSCREEN, self.context)
        m, place = world.model, world.data.geom_xpos
        far = world.is_planted & (np.hypot(place[:, 0] - eye[0], place[:, 1] - eye[1]) > self.within)
        usual = m.geom_group.copy()
        m.geom_group[far] = HIDDEN
        try:
            mujoco.mjv_updateScene(m, world.data, self.option, None, self.view, mujoco.mjtCatBit.mjCAT_ALL, self.scene)
        finally:
            m.geom_group[:] = usual
        if self.scene.ngeom >= self.scene.maxgeom:
            raise RuntimeError(f"more than {self.scene.maxgeom} shapes: some would be missing in the picture")
        self.scene.flags[mujoco.mjtRndFlag.mjRND_SHADOW] = 1
        self.scene.flags[mujoco.mjtRndFlag.mjRND_REFLECTION] = 0
        middle = eye - axes[:, 2] * AHEAD
        for i in range(self.scene.nlight):
            light = self.scene.lights[i]
            if not light.headlight:
                light.pos = middle - np.array(light.dir) * (3 + 1.5 * m.vis.map.shadowclip)
        mujoco.mjr_render(self.rect, self.scene, self.context)
        rgb, z = np.zeros((h, w, 3), np.uint8), np.zeros((h, w), np.float32)
        mujoco.mjr_readPixels(rgb, z, self.rect, self.context)
        depth = self.near / (1 - z.astype(np.float64) * (1 - self.near / self.far))
        self.count += 1
        fovy = math.radians(m.vis.global_.fovy) if free else self.fovy
        return Picture(rgb[::-1].copy(), depth[::-1].copy(), eye, axes, fovy)


def pixels(shot: Picture, points: np.ndarray) -> np.ndarray:
    """Where these points (n, 3) are in the picture: column and row. The other way round from ``Picture.points``."""
    h, w = shot.depth.shape
    f, v = h / 2 / math.tan(shot.fovy / 2), (np.asarray(points, float) - shot.eye) @ shot.axes
    return np.column_stack([w / 2 - f * v[:, 0] / v[:, 2], h / 2 + f * v[:, 1] / v[:, 2]]) - 0.5
