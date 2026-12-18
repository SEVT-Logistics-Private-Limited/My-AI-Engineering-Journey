"""Recording cameras (Stage 2.2): a wrist camera on the Panda hand and a fixed overview of all four stations.

Both render RGB with PyBullet's TinyRenderer (CPU, deterministic, no GPU). Rendering only reads the scene, so a
recorded run follows the same physics as an unrecorded one (the recorder gate checks this bit for bit).

The wrist camera sits on ``panda_hand`` behind the fingers and looks along the hand's approach axis, the layout
of a typical real wrist camera on a Franka hand: the fingers and the block between them stay in view while
grasping.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pybullet as p

HAND_LINK = 8                     # panda_hand (the wrist camera's mount)


@dataclass(frozen=True)
class CameraSpec:
    width: int = 128
    height: int = 128
    fov_deg: float = 70.0
    near: float = 0.01
    far: float = 3.0


@dataclass(frozen=True)
class WristMount:
    """Camera pose in the hand frame (metres): behind the fingers, offset along the hand's x axis, looking along
    the approach axis (hand z)."""
    offset: tuple[float, float, float] = (0.07, 0.0, 0.02)
    look_ahead: float = 0.25


def _rgb(client: int, spec: CameraSpec, view, proj) -> np.ndarray:
    _, _, rgba, _, _ = p.getCameraImage(spec.width, spec.height, view, proj, renderer=p.ER_TINY_RENDERER,
                                        flags=p.ER_NO_SEGMENTATION_MASK, physicsClientId=client)
    return np.asarray(rgba, np.uint8).reshape(spec.height, spec.width, 4)[:, :, :3].copy()


class WristCamera:
    def __init__(self, client: int, robot_id: int, spec: CameraSpec = CameraSpec(), mount: WristMount = WristMount()):
        self.client, self.robot_id, self.spec, self.mount = client, robot_id, spec, mount
        self._proj = p.computeProjectionMatrixFOV(spec.fov_deg, spec.width / spec.height, spec.near, spec.far)

    def render(self) -> np.ndarray:
        pos, orn = p.getLinkState(self.robot_id, HAND_LINK, computeForwardKinematics=True,
                                  physicsClientId=self.client)[4:6]
        r = np.asarray(p.getMatrixFromQuaternion(orn)).reshape(3, 3)
        eye = np.asarray(pos) + r @ np.asarray(self.mount.offset)
        target = eye + r[:, 2] * self.mount.look_ahead
        view = p.computeViewMatrix(eye.tolist(), target.tolist(), r[:, 0].tolist())
        return _rgb(self.client, self.spec, view, self._proj)


class OverviewCamera:
    """Fixed, straight above the robot base, all four stations in view (image up = the robot's front)."""

    def __init__(self, client: int, spec: CameraSpec = CameraSpec(fov_deg=60.0),
                 eye=(0.0, 0.0, 1.2), target=(0.0, 0.0, 0.0), up=(1.0, 0.0, 0.0)):
        self.client, self.spec = client, spec
        self._view = p.computeViewMatrix(list(eye), list(target), list(up))
        self._proj = p.computeProjectionMatrixFOV(spec.fov_deg, spec.width / spec.height, spec.near, spec.far)

    def render(self) -> np.ndarray:
        return _rgb(self.client, self.spec, self._view, self._proj)
