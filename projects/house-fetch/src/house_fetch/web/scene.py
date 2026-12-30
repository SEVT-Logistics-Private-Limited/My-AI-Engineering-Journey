"""What the page draws: the house and the robot's parts once (``scene``), then their poses (``poses``)."""

from __future__ import annotations

import math

import mujoco
import numpy as np

from .. import camera
from ..executor import ROOM_NAMES
from ..house import BLOCK_RGB, DROP, FETCH_ROOMS, FLOOR_PICK, WALL_HEIGHT
from ..kit import Kit
from ..where import picture

MODEL = "models/tidybot.glb"


def part_of(m: mujoco.MjModel, body: int) -> int:
    """The moving part a body is fixed to (itself when it moves)."""
    return int(m.body_weldid[body])


def moving_parts(m: mujoco.MjModel) -> list[tuple[str, int]]:
    """Name and body of every part of the robot that moves on its own, base first."""
    root = m.body("base_link").id
    return [(m.body(b).name, b) for b in range(m.nbody) if m.body_rootid[b] == root and part_of(m, b) == b]


def _wrist(kit: Kit) -> dict:
    """The wrist camera and the grip point on the part they are fixed to: the browser draws what one sees and marks the other."""
    m = kit.world.model
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    mujoco.mj_camlight(m, d)
    cam = kit.world.wrist_cam
    part = part_of(m, m.cam_bodyid[cam])
    rot = d.xmat[part].reshape(3, 3)
    quat = np.zeros(4)
    mujoco.mju_mat2Quat(quat, (rot.T @ d.cam_xmat[cam].reshape(3, 3)).ravel())
    return {"part": m.body(part).name, "pos": (rot.T @ (d.cam_xpos[cam] - d.xpos[part])).round(5).tolist(),
            "quat": quat[[1, 2, 3, 0]].round(6).tolist(), "fov_deg": round(float(m.cam_fovy[cam]), 3),
            "aspect": round(camera.WIDTH / camera.HEIGHT, 4),
            "grip": (rot.T @ (d.site_xpos[kit.world.pinch] - d.xpos[part])).round(5).tolist()}


def scene(kit: Kit, period_ms: float, stage: int) -> dict:
    """Everything about the house and the robot that never changes. Metres, map axes, z up."""
    h = kit.house
    return {
        "size": h.size, "rooms": h.rooms, "walls": h.walls(), "wall_height": WALL_HEIGHT,
        "furniture": [{"name": n, "box": f["box"], "h": f["h"], "colour": f["colour"]} for n, f in h.furniture.items()],
        "floor_pick": h.surfaces[FLOOR_PICK].box if FLOOR_PICK in h.surfaces else None,
        "slots": h.drop_slots, "slot_height": h.surfaces[DROP].height, "home": h.home,
        "places": [{"id": r, "name": ROOM_NAMES[r]} for r in (*FETCH_ROOMS, "HALL")],
        "blocks": [{"name": b, "rgb": BLOCK_RGB[b]} for b in h.block_types], "block_size": h.block_size,
        "markers": [{"at": (round(k.x, 4), round(k.y, 4), round(k.heading, 4)), "rows": (picture(k.id, 1) // 255).tolist()}
                    for k in h.markers],
        "marker_size": h.marker_size * 8 / 6,                       # with its white rim
        "parts": [name for name, _ in moving_parts(kit.world.model)], "model": MODEL, "wrist": _wrist(kit),
        "ceiling": [{"room": c.room, "at": (c.x, c.y, c.z), "fov_deg": round(math.degrees(c.view), 3),
                     "aspect": round(c.size[0] / c.size[1], 4)} for c in h.ceiling.values()],
        "period_ms": period_ms, "stage": stage,
    }


class Poses:
    """The poses of the robot's parts and the blocks, as short lists: x, y, z, qx, qy, qz, qw."""

    def __init__(self, kit: Kit):
        self.d = kit.world.data
        self.parts = np.array([b for _, b in moving_parts(kit.world.model)])
        self.blocks = np.array(list(kit.world.block_ids.values()))

    def _of(self, bodies: np.ndarray) -> list[list[float]]:
        return np.column_stack([self.d.xpos[bodies], self.d.xquat[bodies][:, [1, 2, 3, 0]]]).round(4).tolist()

    def __call__(self) -> dict:
        return {"parts": self._of(self.parts), "blocks": self._of(self.blocks)}
