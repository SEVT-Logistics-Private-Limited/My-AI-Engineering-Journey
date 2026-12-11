"""StationController: the live ``PandaController`` working in a station's frame.

A subclass, so nothing in the live project is edited. Three methods change; every other method either calls them
(``move_to`` and ``move_linear`` drive through ``command_pose`` and read ``ee_pose``, so they work in the station
frame unchanged) or is frame-invariant (gripper, joint readings):

    ee_pose        world pose -> station frame (position and orientation)
    command_pose   station-frame target -> world target; wrist yaw + theta
    solve_ik       the IK rest pose faces the station: joint 1 = theta, wrist rest = 0.785 - station yaw

Why ``solve_ik`` matters: the live solver biases the wrist towards ``0.785 - yaw`` with the *world* yaw. At a
station turned by 130 degrees that would pull joint 7 130 degrees the wrong way, and joint 1 would be pulled back
towards the front. With the rest pose turned, the solution at a station is the front solution with joint 1 turned
by theta (equivalence test E-IK).

``move_home`` drives to ``robot.home_joints`` with joint 1 turned by theta: the controller keeps its own copy of
the config with that one value changed, so the live method runs unchanged.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from pickplace.kinematics import PandaController

from .frames import quat_to_station, to_station, to_world


class StationController(PandaController):
    # Live methods that need no conversion: they call the overridden ones, or never touch a pose.
    FRAME_INVARIANT = frozenset({
        "ee_position", "gripper_width", "joint_positions", "set_gripper", "actuate_gripper",
        "move_to", "move_linear", "move_home",
    })
    CONVERTED = frozenset({"ee_pose", "command_pose", "solve_ik"})

    def __init__(self, scene, theta: float = 0.0):
        super().__init__(scene)
        self._live_cfg = self.cfg
        self.set_theta(theta)

    def set_theta(self, theta: float) -> None:
        """Face the station at ``theta`` (radians): IK rest pose and home turned by ``theta`` about joint 1."""
        self.theta = float(theta)
        self._rest[0] = self.theta
        robot = self._live_cfg.robot
        home = list(robot.home_joints)
        home[0] = home[0] + self.theta
        self.cfg = replace(self._live_cfg, robot=replace(robot, home_joints=home))

    def ee_pose(self) -> tuple[np.ndarray, np.ndarray]:
        pos, orn = super().ee_pose()
        return to_station(pos, self.theta), quat_to_station(orn, self.theta)

    def command_pose(self, position: np.ndarray, yaw: float = 0.0) -> None:
        # Not wrapped: solve_ik takes theta off again for the wrist's rest pose, and a wrap would shift it by 2 pi.
        super().command_pose(to_world(np.asarray(position, float), self.theta), yaw + self.theta)

    def solve_ik(self, position: np.ndarray, orientation, yaw: float = 0.0) -> np.ndarray:
        """World-frame IK. ``yaw`` is the world yaw; the live solver only uses it for the wrist's rest pose, which
        must follow the yaw seen from the station."""
        return super().solve_ik(position, orientation, yaw - self.theta)
