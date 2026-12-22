"""The robot as its own software sees it: wheels, arm, fingers, sensors, and the limits that hold on every step.

Skills are generators: they set what they want (``drive``, ``arm_to``, ``fingers``) and ``yield`` once per 20 ms
control step; ``run`` (or the web page's loop) then calls ``tick``. ``tick`` is the only place that moves anything:
it clips every request to the limits first, so no skill and no person can ask for more.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Generator
from typing import Any

import mujoco
import numpy as np

from . import limits
from .arm import TUCK, Arm, Hand
from .failures import Lost, Stop, Touched, Trouble
from .world import World

TUCK_TOL = math.radians(2.0)
OPEN, CLOSED = 0.0, 1.0
FINGER_S = 0.3                          # time to run the fingers from open to closed
PAD_FACE_M = 0.004 * 2                  # both pads' half thickness: from pad centres to the gap between them


def wrap(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi


class Robot:
    def __init__(self, world: World | None = None):
        self.world = world or World()
        self.arm = Arm()
        self.watch: list[Callable[[Robot], None]] = []     # called after every step: gate monitors, the recorder
        self.reset()

    def reset(self, pose: tuple[float, float, float] | None = None) -> None:
        """Forget everything; call after ``world.reset``. ``pose``: where the robot believes it starts."""
        w = self.world
        self.pose = np.array(pose or w.base_pose(), float)  # the robot's own estimate
        self.true_set = np.array(w.base_pose(), float)      # where the wheels are told to be (simulator frame)
        self._last_true = self.true_set.copy()
        self.want = np.zeros(3)                             # requested velocity, map frame: x, y, turn
        self.velocity = np.zeros(3)                         # after the limits
        self.q = w.data.qpos[w.arm_q].copy()                # commanded joints
        self.q_want = self.q.copy()
        self.finger = float(w.data.ctrl[w.finger_u]) / 255
        self.finger_want = self.finger
        self.carrying: str | None = None                    # the block the robot has confirmed in its hand
        self.touched: str | None = None
        self.hand: Hand | None = None                       # the last hand pose asked for; None after a joint move
        self.grip: tuple[np.ndarray, np.ndarray] = (np.zeros(3), np.eye(3))    # the held block relative to the grip point
        self.grip_tilt = 0.0
        self.time = 0.0
        self.deadline = math.inf                            # a command's time limit, in robot time

    # -- sensors -----------------------------------------------------------------------------------------------------

    def joints(self) -> np.ndarray:
        return self.world.data.qpos[self.world.arm_q].copy()

    def tucked(self) -> bool:
        return bool(np.abs(self.joints() - TUCK).max() < TUCK_TOL and np.abs(self.q - TUCK).max() < 1e-6)

    def finger_gap(self) -> float:
        """Distance between the finger pads, from the finger joints."""
        d, pads = self.world.data, self.world.pads
        return float(np.linalg.norm(d.geom_xpos[pads["left"]].mean(0) - d.geom_xpos[pads["right"]].mean(0))) - PAD_FACE_M

    def gripping(self) -> bool:
        """Fingers told to close, and stopped by something as wide as a block."""
        return self.finger > 0.95 and limits.FINGER_GAP_MIN_M <= self.finger_gap() <= limits.FINGER_GAP_MAX_M

    def moving(self) -> bool:
        return bool(np.abs(self.velocity).max() > 1e-6)

    # -- requests ----------------------------------------------------------------------------------------------------

    def drive(self, vx: float, vy: float, turn: float) -> None:
        """Wanted velocity in the map frame. Holds until changed."""
        self.want[:] = vx, vy, turn

    def halt(self) -> None:
        """Brake to a stop, within the acceleration limit."""
        self.want[:] = 0.0

    def arm_to(self, q: np.ndarray) -> None:
        self.q_want = np.asarray(q, float).copy()

    def fingers(self, closed: float) -> None:
        self.finger_want = min(max(float(closed), OPEN), CLOSED)

    # -- one control step ----------------------------------------------------------------------------------------------

    def tick(self) -> None:
        """20 ms: apply the limits, move, look for contacts. Raises ``Touched`` after holding everything still."""
        w, dt = self.world, limits.TICK_S
        self._limit_base(dt)
        self.q = self.q + np.clip(self.q_want - self.q, -limits.JOINT_SPEED * dt, limits.JOINT_SPEED * dt)
        self.finger += float(np.clip(self.finger_want - self.finger, -dt / FINGER_S, dt / FINGER_S))
        # The wheels do what they are told; what the robot believes about it is worked out below.
        off = self._last_true[2] - self.pose[2]
        c, s = math.cos(off), math.sin(off)
        vx, vy, turn = self.velocity
        start, move = self.true_set.copy(), np.array([c * vx - s * vy, s * vx + c * vy, turn]) * dt
        self.true_set = start + move
        d = w.data
        d.ctrl[w.arm_u] = self.q
        d.ctrl[w.finger_u] = 255 * self.finger
        bad = None
        for i in range(limits.SUBSTEPS):
            d.ctrl[w.base_u] = start + move * ((i + 1) / limits.SUBSTEPS)
            mujoco.mj_step(w.model, d)
            bad = bad or w.forbidden()
        self.time += dt
        self._odometry()
        if bad:
            self.freeze()
            self.touched = w.describe(bad)
            for f in self.watch:
                f(self)
            raise Touched(self.touched)
        for f in self.watch:
            f(self)
        if self.time > self.deadline:
            self.freeze()
            self.deadline = math.inf
            raise Stop("limit", f"the command took longer than {limits.COMMAND_MAX_S:.0f} s")
        if self.carrying and not self.gripping():
            block, self.carrying = self.carrying, None
            self.freeze()
            raise Lost(f"{block} is no longer between the fingers (gap {1000 * self.finger_gap():.0f} mm)")

    def freeze(self) -> None:
        """Hold everything where it is now, at once: for safe stops."""
        self.halt()
        self.velocity[:] = 0.0
        self.q_want = self.q.copy()
        self.finger_want = self.finger

    def _limit_base(self, dt: float) -> None:
        want = self.want.copy()
        if not self.tucked():                               # never drive with the arm out, except to line up
            top, turn = limits.SPEED_FINAL, 0.0
        elif self.carrying:
            top, turn = limits.SPEED_CARRY, limits.TURN_CARRY
        else:
            top, turn = limits.SPEED_EMPTY, limits.TURN_EMPTY
        speed = math.hypot(want[0], want[1])
        if speed > top:
            want[:2] *= top / speed
        want[2] = min(max(want[2], -turn), turn)
        change = want[:2] - self.velocity[:2]
        size = float(np.linalg.norm(change))
        if size > limits.ACCEL * dt:
            change *= limits.ACCEL * dt / size
        self.velocity[:2] += change
        self.velocity[2] += float(np.clip(want[2] - self.velocity[2], -limits.TURN_ACCEL * dt, limits.TURN_ACCEL * dt))

    def _odometry(self) -> None:
        """Update the robot's estimate from what the wheels did. Exact in Stages 1 and 2 (decision D4)."""
        now = np.array(self.world.base_pose())
        d = now - self._last_true
        c, s = math.cos(self.pose[2] - self._last_true[2]), math.sin(self.pose[2] - self._last_true[2])
        self.pose += [c * d[0] - s * d[1], s * d[0] + c * d[1], d[2]]
        self._last_true = now


Skill = Generator[None, None, Any]


def run(robot: Robot, skill: Skill) -> Any:
    """Run a skill to its end and return its result. A contact is raised inside the skill, where it happened."""
    try:
        next(skill)
        while True:
            try:
                robot.tick()
            except (Trouble, Stop) as e:
                skill.throw(e)
            else:
                skill.send(None)
    except StopIteration as e:
        return e.value


def labelled(label: str, skill: Skill) -> Skill:
    """Run a skill so that any trouble during it becomes a safe stop with ``label``."""
    try:
        return (yield from skill)
    except Trouble as e:
        raise Stop(label, f"contact: {e}" if isinstance(e, Touched) else str(e)) from e


def wait(seconds: float) -> Skill:
    for _ in range(max(1, round(seconds / limits.TICK_S))):
        yield
