"""Scene and camera adapters: the live simulator seen from a station.

A station at angle ``theta`` is today's front box turned about the robot base. The live environment, skills and
pipelines work in that station's frame without knowing it: these adapters sit between them and the simulator and
turn every world-frame value on the way through (``frames.py``). At ``theta == 0`` each conversion is the identity,
bit for bit, so a station at 0 degrees behaves exactly like the live front box (equivalence test E1).

``FramedScene`` wraps a live ``Scene`` by composition, not subclassing: the live ``Scene``'s own methods call one
another (``randomize_object`` calls ``place_object`` and ``object_state``), and a subclass would hand them
station-frame values. Every member is either converted here or on an explicit list of frame-invariant members;
anything else raises, so a member added to the live ``Scene`` later cannot slip through unconverted.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace

import cv2
import numpy as np
import pybullet as p

from pickplace.camera import RGBDCamera, RGBDFrame
from pickplace.config import CameraConfig
from pickplace.perception import world_to_pixel
from pickplace.sim import ARM_JOINTS, ObjectState, Scene
from pickplace.zones import Zone

from .frames import quat_to_station, to_station, to_world, transform_to_station, yaw_to_station, yaw_to_world


class FramedScene:
    """A live ``Scene`` seen from the station at ``theta`` (radians).

    Converted: ``object_state``, ``object_velocity``, ``place_object``, ``randomize_object`` (draws in the station
    frame, places in the world), ``add_goal_marker``, ``reset`` / ``reset_robot`` (the arm starts at home turned to
    face the station; ``decorate`` redraws the station world after every rebuild) and ``zones`` (the zones given
    with ``set_theta``: the active station's drop zone, in its frame).
    """

    # Members that mean the same in every frame: ids, settings, contacts, tilt, heights, stepping.
    FRAME_INVARIANT = frozenset({
        "cfg", "gui", "client", "plane_id", "robot_id", "object_id", "coupled_fingers",
        "finger_contacts", "is_grasped", "object_tilt", "object_bottom_height", "step", "close",
    })
    CONVERTED = frozenset({
        "object_state", "object_velocity", "place_object", "randomize_object", "add_goal_marker",
        "reset", "reset_robot", "zones",
    })

    def __init__(self, scene: Scene, theta: float = 0.0, decorate: Callable[[Scene], object] | None = None):
        if scene.zones:
            raise ValueError("FramedScene needs a scene built with zones=False: the live zones sit at the front box")
        self._scene = scene
        self._decorate = decorate
        self.theta = float(theta)
        self._zones: dict[str, Zone] = {}
        self.arm_theta: float | None = None     # where reset puts the arm at home, if not facing the station
        self._marker: int | None = None         # the goal marker's body id, while the world is not rebuilt

    @property
    def world(self) -> Scene:
        """The live scene underneath, in world coordinates (for checks and the station world, never the skills)."""
        return self._scene

    def set_theta(self, theta: float, zones: dict[str, Zone] | None = None) -> None:
        """Face the station at ``theta``; ``zones`` (station frame) are the ones an instruction may target there."""
        self.theta = float(theta)
        self._zones = dict(zones or {})

    def __getattr__(self, name: str):
        if name in FramedScene.FRAME_INVARIANT:
            return getattr(self._scene, name)
        raise AttributeError(f"FramedScene does not pass {name!r} through: it is not known to be frame-invariant")

    # --------------------------------------------------------------- converted
    @property
    def zones(self) -> dict[str, Zone]:
        return dict(self._zones)

    def reset(self) -> None:
        self._scene.reset()
        self._marker = None                     # the rebuild removed it
        if self._decorate is not None:
            self._decorate(self._scene)
        self._turn_arm()

    def reset_robot(self) -> None:
        self._scene.reset_robot()
        self._turn_arm()

    def _turn_arm(self) -> None:
        """The live reset puts the arm at home facing the front; turn joint 1 to face the station (or ``arm_theta``,
        where a turn to the station starts: ``env.reset(options={"turn_from": ...})``)."""
        theta = self.theta if self.arm_theta is None else self.arm_theta
        if not theta:
            return
        q1 = self._scene.cfg.robot.home_joints[0] + theta
        sc = self._scene
        p.resetJointState(sc.robot_id, ARM_JOINTS[0], q1, physicsClientId=sc.client)
        p.setJointMotorControl2(sc.robot_id, ARM_JOINTS[0], p.POSITION_CONTROL, targetPosition=q1,
                                force=sc.cfg.robot.arm_max_force, physicsClientId=sc.client)

    def object_state(self) -> ObjectState:
        s = self._scene.object_state()
        return ObjectState(to_station(s.position, self.theta), quat_to_station(s.orientation, self.theta),
                           yaw_to_station(s.yaw, self.theta))

    def object_velocity(self) -> np.ndarray:
        return to_station(self._scene.object_velocity(), self.theta)

    def place_object(self, xy: np.ndarray, yaw: float) -> None:
        self._scene.place_object(to_world(np.asarray(xy, float)[:2], self.theta), yaw_to_world(yaw, self.theta))

    def randomize_object(self, rng: np.random.Generator, yaw_range: list[float] | None = None) -> ObjectState:
        """The live draw (same numbers, same order: x, y, yaw) in the station frame, placed in the world."""
        ws = self._scene.cfg.workspace
        yaw_range = self._scene.cfg.object.yaw_range if yaw_range is None else yaw_range
        xy = np.array([rng.uniform(*ws.object_x), rng.uniform(*ws.object_y)])
        yaw = float(rng.uniform(*yaw_range))
        self.place_object(xy, yaw)
        return self.object_state()

    def add_goal_marker(self, xy: np.ndarray, radius: float | None = None) -> int:
        """The live marker, in the world. A world kept across episodes (``env.reset(options={"keep_object":
        True})``) is not rebuilt, so the previous marker is removed first: one marker at a time."""
        if self._marker is not None:
            p.removeBody(self._marker, physicsClientId=self._scene.client)
        self._marker = self._scene.add_goal_marker(to_world(np.asarray(xy, float)[:2], self.theta), radius)
        return self._marker


def turned_camera_config(cam: CameraConfig, theta: float) -> CameraConfig:
    """The live camera turned by ``theta`` about the robot base: eye, target and up vector all turn."""
    def turn(v):
        return [float(c) for c in to_world(np.asarray(v, float), theta)]
    return replace(cam, eye=turn(cam.eye), target=turn(cam.target), up=turn(cam.up))


class FramedCamera:
    """A camera above the station at ``theta``, reporting its pose in the station frame.

    Same images as a live ``RGBDCamera`` placed at the turned pose; ``T_world_cam`` is replaced by
    ``R(-theta) . T_world_cam``, so every detection made with it comes out in the station frame. The name is kept
    because the live env reads it: "world" is the frame the skills work in. Mutable (``set_theta``), so the
    pipelines that hold a reference to it follow the station.

    ``masks``: floor polygons (station frame) this camera must not see, the neighbouring stations' boxes grown by
    the cube's reach (``stations.neighbour_masks``, decision D5a). Their pixels are blacked out of every RGB image
    before anything reads it, so the unchanged live detector cannot find a block there. With no masks the images
    are the live camera's, untouched.
    """

    def __init__(self, cfg: CameraConfig, client: int, theta: float = 0.0, masks: Sequence[np.ndarray] = (),
                 mask_height: float = 0.0):
        self._live_cfg, self._client = cfg, client
        self.set_theta(theta, masks, mask_height)

    def set_theta(self, theta: float, masks: Sequence[np.ndarray] = (), mask_height: float = 0.0) -> None:
        """Move to the station at ``theta``. Each mask is drawn from the floor up to ``mask_height`` (a cube's
        height: its top face sits further out in the image than its footprint)."""
        self.theta = float(theta)
        self.camera = RGBDCamera(turned_camera_config(self._live_cfg, self.theta), self._client)
        self.T_world_cam = transform_to_station(self.camera.T_world_cam, self.theta)
        self.masks = tuple(np.asarray(m, float).reshape(-1, 2) for m in masks)
        self.mask = self._rasterise(self.masks, mask_height) if self.masks else None

    def _rasterise(self, polygons: Sequence[np.ndarray], height: float) -> np.ndarray:
        """Pixels covered by the polygons between the floor and ``height``: the convex hull of their corners at both
        heights, projected with the live detector's own camera model, grown by one pixel."""
        K = self.camera.intrinsics
        image = np.zeros((K.height, K.width), np.uint8)
        for poly in polygons:
            pixels = [world_to_pixel(np.r_[xy, z], K, self.T_world_cam) for z in (0.0, height) for xy in poly]
            if any(px is None for px in pixels):
                raise ValueError("a mask corner is behind the camera")
            # world_to_pixel puts pixel i's centre at i + 0.5; fillPoly puts it at i. Fixed point: 1/16 pixel.
            hull = cv2.convexHull((np.array(pixels, np.float64) - 0.5).astype(np.float32))
            cv2.fillPoly(image, [np.round(hull * 16).astype(np.int32)], 1, lineType=cv2.LINE_8, shift=4)
        image = cv2.dilate(image, np.ones((3, 3), np.uint8))
        return image.astype(bool)

    @property
    def true_T_world_cam(self) -> np.ndarray:
        """The camera's pose in the real world frame (for the station world and checks, never the skills)."""
        return self.camera.T_world_cam

    @property
    def cfg(self) -> CameraConfig:
        return self.camera.cfg

    @property
    def intrinsics(self):
        return self.camera.intrinsics

    @property
    def client(self) -> int:
        return self._client

    def capture(self) -> RGBDFrame:
        frame = self.camera.capture()
        if self.mask is None:
            return frame
        rgb = frame.rgb.copy()
        rgb[self.mask] = 0
        return RGBDFrame(rgb=rgb, depth=frame.depth, segmentation=frame.segmentation)
