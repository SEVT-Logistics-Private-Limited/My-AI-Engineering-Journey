"""Takeover switch (Stage 2.3): an operator takes the arm, every command passes a safety filter, then hands back.

When a human takes over (agreed reading, docs/physical_ai_direction.md): when the automatic recoveries run out
and the robot stops safely (a labelled failure), when the operator asks, or in a deliberate fault-injection data
run. The release path is not changed: takeover happens between commands, never inside a skill.

    switch = TakeoverSwitch(env, executor, recorder)
    result = switch.run(instruction, seed, operator=ScriptedInput([...]))   # or any v10 InputSource

``run`` gives the command to the autonomous executor. If it stops with a labelled failure, the operator drives
(``operate``): the v10 teleop mapping (``to_action``: held controls -> end-effector step, gripper latch) in the
active station's frame, each tick through ``SafetyFilter``. The ``autopilot`` event hands back: the arm rises
clear and returns home facing its station (``rehome``), then the executor runs the command again from the world
as it is (it looks again and plans again). The recorder labels the operator's frames ``is_intervention`` with
the stop's stage; the 2 s before are pre-roll.

Safety limits enforced in code, every operator tick:

    workspace   the commanded end-effector target stays inside the station's box (v10 ``workspace`` ee_low/ee_high)
    speed       at most ``max_step_m`` per tick (default 1 cm = 0.24 m/s); faster input is scaled down
    joint 1     if joint 1 comes within the margin of its limit the arm holds where it is and the session ends
                without a hand-back (``stopped``: limit)
    hand-back   only with an empty gripper (no finger touches the block)
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
import pybullet as p
from pickplace.teleop import Command, Event, InputSource, ScriptedInput, TeleopState, to_action

from ..frames import to_world
from ..motion import STILL_DEG_S, command_joints, hold_here, read_joints

HANDBACK = "autopilot"
GRIPPER = "toggle_gripper"


@dataclass(frozen=True)
class SafetyLimits:
    ee_low: tuple[float, float, float]
    ee_high: tuple[float, float, float]
    max_step_m: float = 0.01
    joint1_max_deg: float = 158.0
    rise_z: float = 0.30
    max_operator_ticks: int = 24 * 60

    @classmethod
    def from_env(cls, env, **over) -> "SafetyLimits":
        ws, lim = env.cfg.workspace, env.layout.limits
        base = dict(ee_low=tuple(map(float, ws.ee_low)), ee_high=tuple(map(float, ws.ee_high)),
                    joint1_max_deg=float(lim.joint1_limit_deg - lim.margin_deg))
        base.update(over)
        return cls(**base)


class SafetyFilter:
    """Turns a desired end-effector target into a safe one: the goal is clipped to the workspace box, then the
    step towards it is limited to ``max_step_m``. So every step is at most ``max_step_m``, and a hand inside the box
    (convex) never gets a target outside it; a hand pushed outside is brought back in. Counts what it changed."""

    def __init__(self, limits: SafetyLimits):
        self.limits = limits
        self.lo, self.hi = np.asarray(limits.ee_low, float), np.asarray(limits.ee_high, float)
        self.speed_clamps = 0
        self.workspace_clamps = 0

    def __call__(self, ee: np.ndarray, desired: np.ndarray) -> np.ndarray:
        ee, desired = np.asarray(ee, float), np.asarray(desired, float)
        if not (np.all(np.isfinite(ee)) and np.all(np.isfinite(desired))):
            raise ValueError("non-finite end-effector position or target")
        goal = np.clip(desired, self.lo, self.hi)
        if not np.array_equal(goal, desired):
            self.workspace_clamps += 1
        step = goal - ee
        n = float(np.linalg.norm(step))
        if n > self.limits.max_step_m:
            step *= self.limits.max_step_m / n
            self.speed_clamps += 1
        return ee + step


@dataclass
class OperatorReport:
    stage: str | None
    ticks: int = 0
    handed_back: bool = False
    stopped: str | None = None            # why the session ended without a hand-back
    handback_refused: int = 0             # hand-back asked with the block in the gripper
    speed_clamps: int = 0
    workspace_clamps: int = 0
    max_outside_m: float = 0.0            # how far the measured hand ever was outside the box (tracking error)
    max_step_m: float = 0.0               # the largest commanded step
    min_joint1_margin_deg: float = math.inf
    rehome_ok: bool = False


@dataclass
class TakeoverResult:
    instruction: str
    seed: int
    outcome: str = ""                     # the last autonomous attempt's outcome
    attempts: list[dict] = field(default_factory=list)
    operator: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def wrist_yaw(orn) -> float:
    """The yaw of a top-down gripper orientation (roll pi, pitch 0), in the frame the quaternion is given in."""
    r = np.asarray(p.getMatrixFromQuaternion(orn)).reshape(3, 3)
    return math.atan2(r[1, 0], r[0, 0])


class TakeoverSwitch:
    def __init__(self, env, executor, recorder=None, limits: SafetyLimits | None = None):
        self.env, self.executor, self.recorder = env, executor, recorder
        self.limits = limits or SafetyLimits.from_env(env)

    # ------------------------------------------------------------------ operator control
    def _joint1_margin_deg(self) -> float:
        q, _ = read_joints(self.env.scene.world)
        return self.limits.joint1_max_deg - math.degrees(abs(q[0]))

    def _outside(self, ee: np.ndarray, f: SafetyFilter) -> float:
        return float(np.max(np.r_[f.lo - ee, ee - f.hi, 0.0]))

    def operate(self, source: InputSource, stage: str | None) -> OperatorReport:
        """The operator drives until the hand-back event (then ``rehome``), a joint-1 stop, or the tick budget."""
        env, ctl = self.env, self.env.controller
        world = env.scene.world
        rep = OperatorReport(stage)
        f = SafetyFilter(self.limits)
        tcfg = env.cfg.teleop
        state = TeleopState(gripper_closed=ctl.gripper_width() < 0.5 * env.cfg.robot.gripper_open_width,
                            speed=int(tcfg.default_speed))
        yaw = wrist_yaw(ctl.ee_pose()[1])
        if self.recorder is not None:
            self.recorder.set_intervention(True, stage)
        try:
            while rep.ticks < self.limits.max_operator_ticks:
                cmd = source.poll()
                names = [e.name for e in cmd.events]
                if HANDBACK in names:
                    if not any(world.finger_contacts()):
                        rep.handed_back = True
                        break
                    rep.handback_refused += 1          # the gripper holds the block: set it down first
                for e in cmd.events:
                    if e.name == GRIPPER:
                        state.gripper_closed = not state.gripper_closed
                    elif e.name == "speed" and e.value is not None:
                        state.speed = int(np.clip(e.value, 0, len(tcfg.speeds) - 1))
                action = to_action(cmd.held, state, list(tcfg.speeds))
                ee = ctl.ee_position()
                target = f(ee, ee + action[:3] * env.cfg.rl.action_scale)
                rep.max_step_m = max(rep.max_step_m, float(np.linalg.norm(target - ee)))
                ctl.set_gripper(state.gripper_closed)
                ctl.command_pose(target, yaw)
                world.step(env.cfg.sim.control_substeps)
                rep.ticks += 1
                rep.max_outside_m = max(rep.max_outside_m, self._outside(ctl.ee_position(), f))
                margin = self._joint1_margin_deg()
                rep.min_joint1_margin_deg = min(rep.min_joint1_margin_deg, margin)
                if margin < 0:
                    hold_here(world)
                    rep.stopped = "limit: joint 1 reached the safety margin; holding"
                    break
            else:
                rep.stopped = f"no hand-back within {self.limits.max_operator_ticks} ticks"
            rep.speed_clamps, rep.workspace_clamps = f.speed_clamps, f.workspace_clamps
            if rep.handed_back:
                rep.rehome_ok = self.rehome()
        finally:
            if self.recorder is not None:
                self.recorder.set_intervention(False)
        return rep

    def rehome(self) -> bool:
        """Rise clear (filtered, straight up), open the gripper, return home in joint space facing the current
        station; the executor then faces that station. Still part of the intervention."""
        env, ctl = self.env, self.env.controller
        world = env.scene.world
        f = SafetyFilter(self.limits)
        yaw = wrist_yaw(ctl.ee_pose()[1])
        top = min(self.limits.rise_z, self.limits.ee_high[2])
        for _ in range(int(2 * self.limits.ee_high[2] / self.limits.max_step_m) + 24):
            ee = ctl.ee_position()
            if ee[2] >= top - 0.005:
                break
            ctl.command_pose(f(ee, np.r_[ee[:2], top]), yaw)
            world.step(env.cfg.sim.control_substeps)
        ctl.actuate_gripper(False)
        ctl.move_home()
        ok = self._settle_home()
        self.executor.facing = env.station
        return ok

    def _settle_home(self, max_ticks: int = 240) -> bool:
        """Hold the home pose until the turn's start check passes with a 2x margin: joints 2-7 within half of
        ``turn.home_tolerance_deg`` of home, every joint slower than half of the turn's "still" speed."""
        env, world = self.env, self.env.scene.world
        home = np.asarray(env.controller.cfg.robot.home_joints, float)          # home facing the current station
        tol = math.radians(env.layout.turn.home_tolerance_deg) / 2
        still = math.radians(STILL_DEG_S) / 2
        for _ in range(max_ticks):
            q, qd = read_joints(world)
            if float(np.max(np.abs(q[1:] - home[1:]))) < tol and float(np.max(np.abs(qd))) < still:
                return True
            command_joints(world, home)
            env.controller.set_gripper(False)
            world.step(env.cfg.sim.control_substeps)
        return False

    # ------------------------------------------------------------------ one command, with takeover
    def run(self, instruction: str, seed: int, operator: InputSource, max_takeovers: int = 1) -> TakeoverResult:
        out = TakeoverResult(instruction, seed)
        for k in range(max_takeovers + 1):
            res = self.executor.command(instruction, seed)
            out.attempts.append({"outcome": res.outcome, "phase": res.phase, "reason": res.reason,
                                 "found_at": res.found_at, "destination": res.destination,
                                 "error_code": res.error_code})
            out.outcome = res.outcome
            if res.outcome == "success" or k == max_takeovers or res.error_code is not None:
                break                                   # a refusal (error code) is not a takeover case
            rep = self.operate(operator, res.outcome)
            out.operator.append(asdict(rep))
            if not (rep.handed_back and rep.rehome_ok):
                break
        return out


def move_block(env, station: str, seed: int) -> np.ndarray:
    """Fault injection: put the block at rest at a random spot and yaw inside ``station``'s box (world pose)."""
    lay = env.layout
    st = lay.station(station)
    rng = np.random.default_rng(seed)
    (x0, x1), (y0, y1) = lay.frame.object_x, lay.frame.object_y
    m = 0.03
    xy = np.array([rng.uniform(x0 + m, x1 - m), rng.uniform(y0 + m, y1 - m)])
    pos = to_world(np.r_[xy, env.cfg.object.size / 2 + 1e-4], st.theta)
    orn = p.getQuaternionFromEuler([0.0, 0.0, float(rng.uniform(-math.pi, math.pi))])
    w = env.scene.world
    p.resetBasePositionAndOrientation(w.object_id, pos.tolist(), orn, physicsClientId=w.client)
    p.resetBaseVelocity(w.object_id, [0, 0, 0], [0, 0, 0], physicsClientId=w.client)
    return pos


MOVES = ("forward", "back", "left", "right", "up", "down")


def scripted_operator(seed: int, rise: int = 12, wander: int = 36, fast: float = 0.1) -> ScriptedInput:
    """A stand-in operator for gates and fault-injection data: lift clear, then wander with one or two held
    controls (sometimes at the fastest speed, which the filter must clamp), then hand back."""
    rng = np.random.default_rng(seed)
    cmds = [Command(frozenset({"up"}))] * rise
    for _ in range(wander):
        held = frozenset(rng.choice(MOVES, int(rng.integers(1, 3)), replace=False).tolist())
        cmds.append(Command(held, (Event("speed", 2),) if rng.random() < fast else ()))
    cmds.append(Command(events=(Event(HANDBACK),)))
    return ScriptedInput(cmds)


def inject_on_first_motion(recorder, env, station: str, seed: int) -> dict[str, Any]:
    """Fault injection for the takeover gate: when the arm first moves (the turn, after the search and the plan),
    the block jumps to ``station``. The robot's view of the world is now wrong; it must stop safely."""
    done: dict[str, Any] = {}

    def hook(frame: int) -> None:
        if not done and recorder.arm_commanded:
            done.update(frame=frame, station=station, position=move_block(env, station, seed).tolist())

    recorder.add_tick_hook(hook)
    return done
