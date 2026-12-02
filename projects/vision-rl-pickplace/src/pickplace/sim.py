"""PyBullet scene: ground plane, Franka Panda and a target cube.

Each ``Scene`` owns its own physics client, so several scenes (for example
vectorised RL environments) can run in one process without interfering.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pybullet as p
import pybullet_data

from .config import Config
from .task import GOAL_RGBA, cube_bottom_height, cube_tilt
from .zones import ZONE_THICKNESS, zones_from_config

# Panda link/joint indices in pybullet_data's franka_panda/panda.urdf.
ARM_JOINTS = tuple(range(7))
FINGER_JOINTS = (9, 10)
EE_LINK = 11  # panda_grasptarget: the point midway between the fingertips


@dataclass(frozen=True)
class ObjectState:
    position: np.ndarray
    orientation: np.ndarray  # quaternion xyzw
    yaw: float


class Scene:
    def __init__(self, cfg: Config, gui: bool = False, coupled_fingers: bool = False, zones: bool = False):
        self.cfg = cfg
        self.gui = gui
        # Named zones (``scene.zones``): flat, visual-only patches. Off for training and the benchmarks.
        self.zones = zones_from_config(cfg) if zones else {}
        # The real Franka Hand drives both fingers through one mechanism, but the
        # URDF's finger joints are independent: a held cube can then drift between
        # them by centimetres. Pick-and-place couples them; pick-and-lift keeps the
        # original model so its results stay unchanged.
        self.coupled_fingers = coupled_fingers
        self.client = p.connect(p.GUI if gui else p.DIRECT)
        if self.client < 0:
            raise RuntimeError("failed to connect to the PyBullet physics server")
        p.setAdditionalSearchPath(pybullet_data.getDataPath(), physicsClientId=self.client)
        if gui:
            p.configureDebugVisualizer(p.COV_ENABLE_GUI, 0, physicsClientId=self.client)
            p.resetDebugVisualizerCamera(1.1, 50, -35, [0.5, 0, 0.1], physicsClientId=self.client)
        self.plane_id = self.robot_id = self.object_id = -1
        self.reset()

    # ------------------------------------------------------------------ setup
    def _build_world(self) -> None:
        """Rebuild the world from scratch.

        Bullet keeps solver warm-start and contact caches between steps, and
        neither moving bodies directly nor ``saveState``/``restoreState`` clears
        them. Without a rebuild, an episode's outcome depended on how the
        previous episode ended (measured trajectory divergence of up to 6 cm).
        A rebuild costs about 60 ms and makes every episode a function of its
        seed alone.
        """
        if self.gui:
            p.configureDebugVisualizer(p.COV_ENABLE_RENDERING, 0, physicsClientId=self.client)
        p.resetSimulation(physicsClientId=self.client)
        p.setGravity(0, 0, self.cfg.sim.gravity, physicsClientId=self.client)
        p.setTimeStep(self.cfg.sim.time_step, physicsClientId=self.client)
        ids = (
            p.loadURDF("plane.urdf", physicsClientId=self.client),
            p.loadURDF(
                self.cfg.robot.urdf, self.cfg.robot.base_position, useFixedBase=True,
                flags=p.URDF_USE_SELF_COLLISION, physicsClientId=self.client,
            ),
            self._create_cube(),
        )
        if self.robot_id != -1 and ids != (self.plane_id, self.robot_id, self.object_id):
            # Controllers cache body ids, so they must not change between rebuilds.
            raise RuntimeError(f"body ids changed across rebuild: {ids}")
        self.plane_id, self.robot_id, self.object_id = ids
        self._configure_contacts()
        if self.coupled_fingers:
            self._couple_fingers()
        self._add_zones()
        if self.gui:
            p.configureDebugVisualizer(p.COV_ENABLE_RENDERING, 1, physicsClientId=self.client)

    def _add_zones(self) -> None:
        """One thin box per zone, drawn only: no collision shape and no mass, so the robot and the cube pass through.

        Created after the plane, robot and cube, so their body ids do not change. Never red (config
        validation), so the colour detector ignores them.
        """
        for zone in self.zones.values():
            vis = p.createVisualShape(
                p.GEOM_BOX, halfExtents=[zone.size[0] / 2, zone.size[1] / 2, ZONE_THICKNESS / 2],
                rgbaColor=list(zone.rgba), physicsClientId=self.client,
            )
            p.createMultiBody(
                baseMass=0, baseCollisionShapeIndex=-1, baseVisualShapeIndex=vis,
                basePosition=[float(zone.center[0]), float(zone.center[1]), ZONE_THICKNESS / 2],
                physicsClientId=self.client,
            )

    def _create_cube(self) -> int:
        half = self.cfg.object.size / 2
        col = p.createCollisionShape(p.GEOM_BOX, halfExtents=[half] * 3, physicsClientId=self.client)
        vis = p.createVisualShape(
            p.GEOM_BOX, halfExtents=[half] * 3, rgbaColor=self.cfg.object.color_rgba,
            physicsClientId=self.client,
        )
        return p.createMultiBody(
            self.cfg.object.mass, col, vis, basePosition=[0.5, 0, half],
            physicsClientId=self.client,
        )

    def _configure_contacts(self) -> None:
        friction = self.cfg.object.lateral_friction
        p.changeDynamics(
            self.object_id, -1, lateralFriction=friction, spinningFriction=0.001,
            rollingFriction=0.001, physicsClientId=self.client,
        )
        for j in FINGER_JOINTS:
            p.changeDynamics(
                self.robot_id, j, lateralFriction=friction, spinningFriction=0.001,
                physicsClientId=self.client,
            )

    def _couple_fingers(self) -> None:
        """Gear constraint that keeps both finger joints at the same opening."""
        c = p.createConstraint(
            self.robot_id, FINGER_JOINTS[0], self.robot_id, FINGER_JOINTS[1],
            jointType=p.JOINT_GEAR, jointAxis=[1, 0, 0], parentFramePosition=[0, 0, 0],
            childFramePosition=[0, 0, 0], physicsClientId=self.client,
        )
        p.changeConstraint(c, gearRatio=-1, erp=0.1, maxForce=50, physicsClientId=self.client)

    # ------------------------------------------------------------------ reset
    def reset(self) -> None:
        """Fresh physics world with the robot at its home pose. Call once per episode."""
        self._build_world()
        self.reset_robot()

    def reset_robot(self) -> None:
        """Move the robot to its home pose without touching the rest of the world."""
        for j, q in zip(ARM_JOINTS, self.cfg.robot.home_joints):
            p.resetJointState(self.robot_id, j, q, physicsClientId=self.client)
        half_open = self.cfg.robot.gripper_open_width / 2
        for j in FINGER_JOINTS:
            p.resetJointState(self.robot_id, j, half_open, physicsClientId=self.client)
        # Hold the reset pose until a controller takes over.
        p.setJointMotorControlArray(
            self.robot_id, ARM_JOINTS, p.POSITION_CONTROL,
            targetPositions=self.cfg.robot.home_joints,
            forces=[self.cfg.robot.arm_max_force] * 7, physicsClientId=self.client,
        )
        p.setJointMotorControlArray(
            self.robot_id, FINGER_JOINTS, p.POSITION_CONTROL,
            targetPositions=[half_open] * 2,
            forces=[self.cfg.robot.gripper_max_force] * 2, physicsClientId=self.client,
        )

    def place_object(self, xy: np.ndarray, yaw: float) -> None:
        half = self.cfg.object.size / 2
        quat = p.getQuaternionFromEuler([0, 0, yaw])
        p.resetBasePositionAndOrientation(
            self.object_id, [xy[0], xy[1], half], quat, physicsClientId=self.client,
        )
        p.resetBaseVelocity(self.object_id, [0, 0, 0], [0, 0, 0], physicsClientId=self.client)

    def randomize_object(self, rng: np.random.Generator, yaw_range: list[float] | None = None) -> ObjectState:
        ws = self.cfg.workspace
        yaw_range = self.cfg.object.yaw_range if yaw_range is None else yaw_range
        xy = np.array([rng.uniform(*ws.object_x), rng.uniform(*ws.object_y)])
        yaw = float(rng.uniform(*yaw_range))
        self.place_object(xy, yaw)
        return self.object_state()

    # ------------------------------------------------------------------ state
    def object_state(self) -> ObjectState:
        pos, orn = p.getBasePositionAndOrientation(self.object_id, physicsClientId=self.client)
        yaw = p.getEulerFromQuaternion(orn)[2]
        return ObjectState(np.array(pos), np.array(orn), float(yaw))

    def object_velocity(self) -> np.ndarray:
        """Linear velocity of the cube, m/s."""
        lin, _ = p.getBaseVelocity(self.object_id, physicsClientId=self.client)
        return np.array(lin)

    def object_tilt(self) -> float:
        """Angle between world up and the cube's nearest face normal (0 = resting flat on a face)."""
        return cube_tilt(self.object_state().orientation)

    def object_bottom_height(self) -> float:
        """Height of the cube's lowest corner above the floor."""
        state = self.object_state()
        return cube_bottom_height(state.position, state.orientation, self.cfg.object.size)

    def add_goal_marker(self, xy: np.ndarray, radius: float | None = None) -> int:
        """Thin green disc on the floor at ``xy``. Visual only: no collision, no mass.

        Not red, so the colour detector ignores it. ``reset()`` removes it; call
        again after every reset.
        """
        radius = self.cfg.place.goal_tolerance if radius is None else radius
        vis = p.createVisualShape(
            p.GEOM_CYLINDER, radius=radius, length=0.001, rgbaColor=list(GOAL_RGBA),
            physicsClientId=self.client,
        )
        return p.createMultiBody(
            baseMass=0, baseCollisionShapeIndex=-1, baseVisualShapeIndex=vis,
            basePosition=[float(xy[0]), float(xy[1]), 0.0005], physicsClientId=self.client,
        )

    def finger_contacts(self) -> tuple[bool, bool]:
        """Whether each finger is touching the object."""
        return tuple(
            bool(p.getContactPoints(self.robot_id, self.object_id, linkIndexA=j, physicsClientId=self.client))
            for j in FINGER_JOINTS
        )

    def is_grasped(self) -> bool:
        return all(self.finger_contacts())

    def step(self, n: int = 1) -> None:
        for _ in range(n):
            p.stepSimulation(physicsClientId=self.client)

    def close(self) -> None:
        if p.isConnected(self.client):
            p.disconnect(self.client)

    def __enter__(self) -> "Scene":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
