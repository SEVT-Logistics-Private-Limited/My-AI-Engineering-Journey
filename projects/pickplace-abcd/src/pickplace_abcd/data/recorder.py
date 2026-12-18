"""The recorder (Stage 2.2): one LeRobot frame every control tick (10 physics steps = 1/24 s of simulated time).

    rec = Recorder(env.scene.world)
    ex.new_session(seed, start)
    rec.begin(task=instruction)
    result = ex.command(instruction, seed)
    episode = rec.end(meta={...})

The recorder only reads the simulation (joint states, forward kinematics, camera renders) and taps the command
stream; it never commands anything and needs no hook in the executor. Frames are taken from the physics clock,
not from the skills' ``on_step`` hooks, so every moment of the command is covered at an even 24 Hz: the camera
searches, the turn inside ``env.reset``, the pick, the swing and the place. ``begin`` records frame 0 (the world
before the command); each tick closes the previous frame's action (the joint targets in force, the end-effector
motion they produced) and records the next frame. ``set_intervention`` labels frames driven by an operator (Stage 2.3); ``end`` marks
the 2 s before each intervention as pre-roll and the last frame as done.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pybullet as p
from pickplace.sim import ARM_JOINTS, EE_LINK, FINGER_JOINTS

from . import schema
from .cameras import OverviewCamera, WristCamera
from .tap import CommandTap, TapError

N_ARM, N_FINGER = len(ARM_JOINTS), len(FINGER_JOINTS)


def physics_state(world) -> np.ndarray:
    """Every joint's position and speed, and the block's pose and velocity (float64): the full dynamic state."""
    c, r, o = world.client, world.robot_id, world.object_id
    out: list[float] = []
    for j in range(p.getNumJoints(r, physicsClientId=c)):
        s = p.getJointState(r, j, physicsClientId=c)
        out += [s[0], s[1]]
    pos, orn = p.getBasePositionAndOrientation(o, physicsClientId=c)
    v, w = p.getBaseVelocity(o, physicsClientId=c)
    return np.array(out + list(pos) + list(orn) + list(v) + list(w), dtype=np.float64)


def state_digest(world) -> str:
    return hashlib.sha256(physics_state(world).tobytes()).hexdigest()


def _quat_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz])


def rotvec_between(q0, q1) -> np.ndarray:
    """Rotation vector of the rotation taking orientation q0 to q1 (both xyzw), in the base frame."""
    q = _quat_mul(np.asarray(q1, float), np.asarray(q0, float) * np.array([-1, -1, -1, 1.0]))
    if q[3] < 0:
        q = -q
    s = float(np.linalg.norm(q[:3]))
    if s < 1e-12:
        return 2.0 * q[:3]
    return q[:3] / s * 2.0 * np.arctan2(s, q[3])


def ee_in_base(world) -> tuple[np.ndarray, np.ndarray]:
    """The end-effector pose (grasp point between the fingertips) in the robot base frame, from forward kinematics."""
    c, r = world.client, world.robot_id
    pos, orn = p.getLinkState(r, EE_LINK, computeForwardKinematics=True, physicsClientId=c)[4:6]
    bpos, born = p.getBasePositionAndOrientation(r, physicsClientId=c)
    inv_pos, inv_orn = p.invertTransform(bpos, born)
    pos, orn = p.multiplyTransforms(inv_pos, inv_orn, pos, orn)
    return np.asarray(pos, float), np.asarray(orn, float)


def observe_state(world) -> np.ndarray:
    """``observation.state`` (schema.STATE_NAMES), float32. The base fields are zero: the base is fixed."""
    c, r = world.client, world.robot_id
    q = [p.getJointState(r, j, physicsClientId=c)[0] for j in ARM_JOINTS]
    fingers = [p.getJointState(r, j, physicsClientId=c)[0] for j in FINGER_JOINTS]
    pos, orn = ee_in_base(world)
    return np.r_[q, sum(fingers), pos, orn, 0.0, 0.0, 0.0].astype(np.float32)


@dataclass
class Episode:
    frames: list[dict[str, Any]]
    log: list[dict]
    task: str
    meta: dict[str, Any] = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.frames)


class Recorder:
    def __init__(self, world, cameras: bool = True):
        self.world = world
        self.cameras = cameras
        self._open_width = float(world.cfg.robot.gripper_open_width)
        if cameras:
            self.wrist = WristCamera(world.client, world.robot_id)
            self.overview = OverviewCamera(world.client)
        self._tap: CommandTap | None = None
        self._frames: list[dict[str, Any]] = []
        self._intervention = False
        self._stage = 0
        self._hooks: list = []
        self.arm_commanded = False          # an arm motor command has been sent since ``begin``

    # ------------------------------------------------------------------ reading the world
    def _observe(self) -> dict[str, Any]:
        state = observe_state(self.world)
        frame: dict[str, Any] = {"observation.state": state, "_ee": ee_in_base(self.world),
                                 "is_intervention": self._intervention, "failure_stage": self._stage}
        if self.cameras:
            frame["observation.images.wrist"] = self.wrist.render()
            frame["observation.images.overview"] = self.overview.render()
        return frame

    def _on_command(self, name: str, args: tuple, kwargs: dict) -> None:
        """Track the latest position target of every arm and finger joint (the native action)."""
        body = args[0] if args else kwargs.get("bodyUniqueId")
        if body != self.world.robot_id:
            return
        if name == "setJointMotorControlArray":
            joints = args[1] if len(args) > 1 else kwargs["jointIndices"]
            targets = kwargs.get("targetPositions")
            if targets is None:
                return
            for j, t in zip(joints, targets):
                self._set_target(int(j), float(t))
        else:
            joint = args[1] if len(args) > 1 else kwargs["jointIndex"]
            if "targetPosition" in kwargs:
                self._set_target(int(joint), float(kwargs["targetPosition"]))

    def _set_target(self, joint: int, value: float) -> None:
        if joint in ARM_JOINTS:
            self._targets[ARM_JOINTS.index(joint)] = value
            self.arm_commanded = True
        elif joint in FINGER_JOINTS:
            self._targets[N_ARM + FINGER_JOINTS.index(joint)] = value

    # ------------------------------------------------------------------ the episode
    def begin(self, task: str) -> None:
        if self._tap is not None:
            raise RuntimeError("an episode is already being recorded")
        c, r = self.world.client, self.world.robot_id
        self._task = task
        self._frames = []
        self._intervention, self._stage = False, 0
        self._hooks, self.arm_commanded = [], False
        self._targets = np.array([p.getJointState(r, j, physicsClientId=c)[0] for j in (*ARM_JOINTS, *FINGER_JOINTS)])
        self._tap = CommandTap(c, listener=self._on_command, on_tick=self._tick,
                               tick_every=int(self.world.cfg.sim.control_substeps))
        self._tap.__enter__()
        self._tap.mark(0)
        self._frames.append(self._observe())

    def set_intervention(self, active: bool, stage: str | None = None) -> None:
        """From the next frame on: driven by an operator (``active``), and why (a failure stage)."""
        self._intervention = bool(active)
        self._stage = schema.stage_index(stage) if active else 0

    def add_tick_hook(self, hook) -> None:
        """``hook(frame_index)`` after every recorded frame of this episode (fault injection, Stage 2.3). What it
        sends to the simulation is tapped like everything else, so the episode still replays exactly."""
        if self._tap is None:
            raise RuntimeError("begin an episode first")
        self._hooks.append(hook)

    def _tick(self) -> None:
        self._close_action(self._frames[-1])
        self._tap.mark(len(self._frames))
        self._frames.append(self._observe())
        for hook in list(self._hooks):
            hook(len(self._frames) - 1)

    def _close_action(self, prev: dict[str, Any], final: bool = False) -> None:
        pos0, orn0 = prev["_ee"]
        if final:
            delta = np.zeros(6)
        else:
            pos1, orn1 = ee_in_base(self.world)
            delta = np.r_[pos1 - pos0, rotvec_between(orn0, orn1)]
        finger = float(np.mean(self._targets[N_ARM:]))
        grip = 1.0 - float(np.clip(finger / (self._open_width / 2), 0.0, 1.0))
        prev["action"] = np.r_[delta, grip, 0.0, 0.0, 0.0].astype(np.float32)
        prev["action.joint_targets"] = self._targets.astype(np.float32)

    def end(self, meta: dict[str, Any] | None = None) -> Episode:
        if self._tap is None:
            raise RuntimeError("no episode is being recorded")
        try:
            self._close_action(self._frames[-1], final=True)
        finally:
            self._tap.__exit__(None, None, None)
        tap, self._tap, self._hooks = self._tap, None, []
        if tap.unlogged:
            raise TapError(f"the episode cannot be replayed: {sorted(set(tap.unlogged))} changed the simulation "
                           "and is not logged")
        log = tap.log
        frames = self._frames
        pre = int(round(schema.PRE_ROLL_S * schema.FPS))
        starts = [k for k, f in enumerate(frames) if f["is_intervention"] and (k == 0 or not frames[k - 1]["is_intervention"])]
        for k, f in enumerate(frames):
            f.pop("_ee")
            f["is_pre_roll"] = (not f["is_intervention"]) and any(0 < s - k <= pre for s in starts)
            f["next.done"] = k == len(frames) - 1
        meta = dict(meta or {})
        meta.setdefault("final_state_sha256", state_digest(self.world))
        meta["interventions"] = len(starts)
        return Episode(frames, log, self._task, meta)
