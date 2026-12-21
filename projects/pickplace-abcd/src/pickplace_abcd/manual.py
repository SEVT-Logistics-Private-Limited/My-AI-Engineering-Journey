"""Manual control: a person drives the arm from a keyboard, a touch screen or a gamepad, between typed commands.

The live Vision-RL demo's teleop mapping (``pickplace.teleop.to_action``: held controls -> end-effector step,
gripper latch, directions turned with the viewer's camera) in the active station's frame, every tick through the
Stage 2 takeover's ``SafetyFilter``. Typed commands and manual control share one world: manual control starts from
the world a command left and must hand back a world the next command can start from.

    manual = ManualControl(env, executor)
    manual.start()                      # look for the block, face its station, hand above the box
    manual.tick(held, events)           # one control tick (24 Hz) per input poll
    manual.go_to("STATION_C")           # carry the held block there (the swing), or turn there empty-handed
    manual.finish()                     # rise, open, home; then check the block is at exactly one station

Safety limits enforced in code, every tick:

    workspace   the commanded hand target stays inside the station's box (``workspace`` ee_low/ee_high)
    speed       at most ``max_step_m`` per tick (1 cm = 0.24 m/s); faster input is scaled down. In joint space too:
                a target whose IK solution moves any joint more than ``MAX_JOINT_STEP_DEG`` in one tick (Panda's
                joint 1-4 speed limit, 124 deg/s) is not commanded (a 1 cm step near a singular pose can ask for
                30 degrees); the next safe fallback is used, else the arm holds where it is
    tracking    each tick moves a held setpoint (the last commanded target), not the measured hand, and its joint
                targets are solved until they land within ``IK_TOL_M`` of it (checked with forward kinematics; more
                than ``IK_ERROR_MAX_M`` off: not commanded). One IK call lands 11.5 mm off for a 3.75 degree wrist
                turn; re-aiming at the measured hand added that up: a wrist turn alone at the far corner dragged
                the hand 15 mm per tick, up to 27 mm outside the box. The setpoint is re-anchored to the measured
                hand only after a gated motion, a hold, or when the hand is more than ``SETPOINT_MAX_M`` from it
                (blocked by the table or the block)
    wrist       the wrist turns at most ``WRIST_RATE_DEG_S`` and stays within +-``WRIST_LIMIT_DEG`` of square; it does
                not turn while the measured hand is more than ``TWIST_FREEZE_M`` outside the box (a fast turn at
                the edge of reach drags the hand: up to 11.5 mm outside before this rule)
    joint 1     guarded: before each tick the target's IK solution is checked, and a target that would bring joint 1
                within ``JOINT1_GUARD_DEG`` of its margin is replaced by a vertical-only move, else by holding
                still (pushing into the far corner of B or C slides along the guard instead of stopping). Backstop:
                if the measured joint 1 still reaches the margin, the arm holds and manual control ends (``limit``)
    station     changing station reuses the gated motions: the swing (held and lifted block, every check of
                Phase 5) or the empty-handed turn from home (Phase 4); a failed check ends manual control
                with its stage label
    let go      a finger still touching the block ``RELEASE_CHECK_TICKS`` after the person opens the gripper means
                the block hangs on that finger (F10's collision-hull pinch; a deep hold makes it likelier): the
                let-go assist closes again, lowers the hand straight down (inside the box) until the block rests on
                the table, and opens again, at most ``release.LET_GO_TRIES`` times, reported on the status
    hand-back   only with an empty gripper (a forced hand-back opens the gripper first); afterwards the block
                must be where a command can start from, judged by the cameras: seen at exactly one station, inside
                its pick area (the box new blocks are drawn in) and lying flat (``pick.FLAT_Z_MARGIN``). Else the
                world is reset and the reason is reported
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
from pickplace.task import spawn_region
from pickplace.teleop import TeleopState, to_action

from .controls import CONTROLS, GRIPPER, HELD, SPEED
from .data.takeover import SafetyFilter, SafetyLimits, TakeoverSwitch
from .failures import Stage
from .motion import command_joints, hold_here, read_joints, solve_pose, swing
from .pick import FLAT_Z_MARGIN
from .release import LET_GO_DEPTH, LET_GO_TRIES

WRIST_RATE_DEG_S = 90.0
WRIST_LIMIT_DEG = 90.0
TWIST_FREEZE_M = 0.005
MAX_JOINT_STEP_DEG = 5.0                        # 124 deg/s at 24 Hz: Panda's joint 1-4 speed limit (2.175 rad/s)
IK_ERROR_MAX_M = 0.002                          # a target whose joint solution lands further away is not commanded
IK_TOL_M = 0.0005                               # the solver is re-run from its own answer until this close
IK_ITERS = 8
SETPOINT_MAX_M = 0.02                           # hand further than this from the setpoint: re-anchor
START_HEIGHT = 0.22                             # hand height when manual control starts at a station
RELEASE_TICKS = 12                              # a forced hand-back: ticks with the gripper open before rising
CARRY_YAW_LIMIT_DEG = 45.0                      # a carry's wrist yaw: the range the release gates carried at (+-45)
JOINT1_GUARD_DEG = 2.0                          # targets keep joint 1 this far inside its margin (IK, before moving)
RELEASE_CHECK_TICKS = 12                        # after an open: the fingers must be clear of the block by then


class ManualError(RuntimeError):
    """A manual-control step ended with a labelled stop; the world is no longer a clean start."""

    def __init__(self, stage: Stage | str, reason: str):
        super().__init__(f"{stage}: {reason}")
        self.stage, self.reason = str(stage), reason


@dataclass
class ManualStatus:
    station: str
    gripper_closed: bool
    speed: int
    holding: bool                    # both fingers on the block
    touching: bool                   # either finger on the block
    lifted: bool                     # held and at least task.success_lift above resting
    hand: tuple[float, float, float]
    wrist_deg: float
    clamped: bool = False            # this tick's target was clipped to the workspace box
    ticks: int = 0
    assist: str | None = None        # the let-go assist ran this tick (what it did)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["hand"] = [round(v, 4) for v in self.hand]
        d["wrist_deg"] = round(self.wrist_deg, 1)
        return d


@dataclass
class FinishResult:
    ok: bool                         # the world is valid for the next command as it is
    block_at: str | None
    reason: str = ""
    forced: bool = False
    rehome_ok: bool = False
    stats: dict[str, Any] = field(default_factory=dict)


class ManualControl:
    def __init__(self, env, executor, limits: SafetyLimits | None = None,
                 on_step: Callable[[], None] | None = None, on_motion: Callable[[], None] | None = None,
                 joint1_guard_deg: float | None = JOINT1_GUARD_DEG):
        """``on_step``: after every control tick (the gated motions included). ``on_motion``: after every control
        tick of the let-go assist (the web demo paces and shows it); defaults to ``on_step``."""
        self.env, self.executor, self.on_step = env, executor, on_step
        self.on_motion = on_motion or on_step
        self.joint1_guard_deg = joint1_guard_deg    # None: no guard (tests of the backstop)
        self.limits = limits or SafetyLimits.from_env(env)
        self._switch = TakeoverSwitch(env, executor, limits=self.limits)
        tcfg = env.cfg.teleop
        self.speeds = [float(s) for s in tcfg.speeds]
        self.state = TeleopState(speed=int(tcfg.default_speed))
        self.filter = SafetyFilter(self.limits)
        self.yaw = 0.0
        self.active = False
        self.ticks = 0
        self.max_step_m = 0.0
        self.min_joint1_margin_deg = math.inf
        self.station_changes = 0
        self.let_go_assists = 0
        self.joint1_guards = 0
        self.joint_step_holds = 0
        self.ik_rejects = 0
        self._release_check = 0
        self._setpoint: np.ndarray | None = None
        self._dt = env.cfg.sim.time_step * env.cfg.sim.control_substeps
        self._rest_z = env.cfg.object.size / 2

    # ------------------------------------------------------------------ queries
    @property
    def view_yaw(self) -> float:
        """The page's camera looks along world -x: "forward" moves into the screen at every station."""
        return math.pi - self.env.theta

    def _world(self):
        return self.env.scene.world

    def _lifted(self) -> bool:
        w = self._world()
        return w.is_grasped() and float(w.object_state().position[2]) - self._rest_z >= self.env.cfg.task.success_lift

    def status(self, clamped: bool = False) -> ManualStatus:
        w, ctl = self._world(), self.env.controller
        return ManualStatus(self.env.station, self.state.gripper_closed, self.state.speed, bool(w.is_grasped()),
                            bool(any(w.finger_contacts())), self._lifted(),
                            tuple(float(v) for v in ctl.ee_position()), math.degrees(self.yaw), clamped, self.ticks)

    def stats(self) -> dict[str, Any]:
        return {"ticks": self.ticks, "max_step_mm": round(1000 * self.max_step_m, 3),
                "speed_clamps": self.filter.speed_clamps, "workspace_clamps": self.filter.workspace_clamps,
                "min_joint1_margin_deg": round(self.min_joint1_margin_deg, 2)
                if math.isfinite(self.min_joint1_margin_deg) else None,
                "station_changes": self.station_changes, "let_go_assists": self.let_go_assists,
                "joint1_guards": self.joint1_guards, "joint_step_holds": self.joint_step_holds,
                "ik_rejects": self.ik_rejects}

    # ------------------------------------------------------------------ start
    def start(self) -> ManualStatus:
        """From home (where a command or a new block leaves the arm): face the block's station and bring the hand
        above its box. Raises ``ManualError`` (turn, perception) if that cannot be done."""
        if self.active:
            raise RuntimeError("manual control is already active")
        look = self.executor.look()
        target = look.station
        if target is None:
            raise ManualError(Stage.PERCEPTION, look.problem or "the block is not at any station")
        self.env._zone = None                  # the last command's target zone: the swing works without one
        self.state = TeleopState(speed=self.state.speed)
        self.yaw = 0.0
        self._face(target)
        self.active = True
        return self.status()

    def _face(self, target: str) -> None:
        """At home facing ``executor.facing``: turn about joint 1 to face ``target`` (the gated turn), then move
        the hand above the box, gripper open, wrist square."""
        env, ex = self.env, self.executor
        env.set_station(target)
        self.yaw = 0.0                         # from home: the wrist square to the station, as home holds it
        if ex.facing != target:
            turn = env.turn_to_station(self.on_step)
            if not turn.ok:                    # held mid-turn: the caller resets the world
                raise ManualError(turn.stage or Stage.TURN, turn.reason)
            ex.facing = target
        ctl = env.controller
        centre = np.asarray(env.layout.frame.drop_center, float)
        start = np.r_[centre, START_HEIGHT]
        ctl.set_gripper(False)
        if not ctl.move_linear(start, self.yaw, on_step=self.on_step):
            hold_here(self._world())
            raise ManualError(Stage.TURN, f"the hand did not reach the start pose {np.round(start, 3).tolist()}")
        self.state.gripper_closed = False
        self._setpoint = None

    # ------------------------------------------------------------------ drive
    def tick(self, held: Iterable[str] = (), events: Iterable[tuple[str, int | None]] = ()) -> ManualStatus:
        """One control tick. ``held``: names from ``HELD``; ``events``: (``toggle_gripper``|``speed``, value)."""
        if not self.active:
            raise RuntimeError("manual control is not active")
        held = frozenset(held)
        bad = held - set(HELD)
        if bad:
            raise ValueError(f"unknown controls {sorted(bad)}")
        for name, value in events:
            if name == GRIPPER:
                self.state.gripper_closed = not self.state.gripper_closed
                self._release_check = 0 if self.state.gripper_closed else RELEASE_CHECK_TICKS
            elif name == SPEED:
                if value is None or not 0 <= int(value) < len(self.speeds):
                    raise ValueError(f"speed must be 0..{len(self.speeds) - 1}, not {value!r}")
                self.state.speed = int(value)
            else:
                raise ValueError(f"unknown event {name!r}")
        env, ctl, world = self.env, self.env.controller, self._world()
        factor = self.speeds[self.state.speed]
        twist = (("twist_left" in held) - ("twist_right" in held)) * math.radians(WRIST_RATE_DEG_S) * self._dt
        ee = ctl.ee_position()
        outside = ee - np.clip(ee, self.filter.lo, self.filter.hi)     # signed, per axis; zero inside the box
        if float(np.max(np.abs(outside))) > TWIST_FREEZE_M:
            twist = 0.0
        lim = math.radians(WRIST_LIMIT_DEG)
        yaw = float(np.clip(self.yaw + twist * factor, -lim, lim))
        action = to_action(held & set(CONTROLS), self.state, self.speeds, self.view_yaw)
        clamps = self.filter.workspace_clamps
        sp = self._setpoint
        base = sp if sp is not None and float(np.linalg.norm(sp - ee)) <= SETPOINT_MAX_M else ee
        desired = base + action[:3] * env.cfg.rl.action_scale
        safe = self._safe_target(ee, base, self.filter(ee, desired), yaw)
        ctl.set_gripper(self.state.gripper_closed)
        if safe is None:                       # no candidate keeps the joints within their limits: hold
            self.joint_step_holds += 1
            self._setpoint = None
            hold_here(world)
        else:
            target, self.yaw, q = safe
            self._setpoint = target
            self.max_step_m = max(self.max_step_m, float(np.linalg.norm(target - ee)))
            command_joints(self._world(), np.radians(q))
        world.step(env.cfg.sim.control_substeps)
        if self.on_step is not None:
            self.on_step()
        self.ticks += 1
        margin = self.limits.joint1_max_deg - math.degrees(abs(read_joints(world)[0][0]))
        self.min_joint1_margin_deg = min(self.min_joint1_margin_deg, margin)
        if margin < 0:
            hold_here(world)
            self.active = False
            raise ManualError(Stage.LIMIT, "joint 1 reached the safety margin; holding")
        assist = None
        if self._release_check:
            self._release_check -= 1
            if not self._release_check and any(world.finger_contacts()):
                assist = self._let_go()
        st = self.status(clamped=self.filter.workspace_clamps > clamps)
        st.assist = assist
        return st

    def _solve(self, target: np.ndarray, yaw: float) -> tuple[np.ndarray, float]:
        """Joint targets (degrees) for ``target`` at ``yaw`` (station frame), solved until they land within
        ``IK_TOL_M`` (``motion.solve_pose``), and how far from ``target`` they put the hand (m)."""
        q, err = solve_pose(self.env, target, yaw, IK_TOL_M, IK_ITERS)
        return np.degrees(q), err

    def _safe_target(self, ee: np.ndarray, base: np.ndarray, target: np.ndarray,
                     yaw: float) -> tuple[np.ndarray, float, np.ndarray] | None:
        """The first of: the move, its vertical part, no move (the setpoint ``base``, else the measured hand ``ee``
        if ``base`` is not within a step of it), no move and no wrist turn, whose joint solution puts the hand
        within ``IK_ERROR_MAX_M`` of it, keeps joint 1 ``joint1_guard_deg`` inside its margin and moves no joint
        more than ``MAX_JOINT_STEP_DEG``: (target, yaw, joints in degrees). None: none passes (the caller holds)."""
        q_now = np.degrees(read_joints(self._world())[0])
        j1_limit = (self.limits.joint1_max_deg - self.joint1_guard_deg if self.joint1_guard_deg is not None
                    else math.inf)
        if float(np.linalg.norm(base - ee)) > self.limits.max_step_m or np.any(base != np.clip(base, self.filter.lo,
                                                                                            self.filter.hi)):
            base = ee
        first = True
        for t, y in ((target, yaw), (np.r_[base[:2], target[2]], yaw), (base, yaw), (base, self.yaw)):
            q, err = self._solve(t, y)
            j1_ok = abs(q[0]) <= j1_limit
            if err <= IK_ERROR_MAX_M and j1_ok and float(np.max(np.abs(q - q_now))) <= MAX_JOINT_STEP_DEG:
                return t, y, q
            if first:
                if err > IK_ERROR_MAX_M:
                    self.ik_rejects += 1
                elif not j1_ok:
                    self.joint1_guards += 1
                first = False
        return None

    def _let_go(self) -> str:
        """F10 for a person's open: close (centring the block between the pads), lower until it rests on the table,
        open; at most ``LET_GO_TRIES`` times. Straight down, every step through the safety filter."""
        env, ctl, world = self.env, self.env.controller, self._world()
        self.let_go_assists += 1
        self._setpoint = None
        for k in range(LET_GO_TRIES):
            ctl.actuate_gripper(True, on_step=self.on_motion)
            bottom = float(world.object_state().position[2]) - env.cfg.object.size / 2
            ee = ctl.ee_position()
            goal = self.filter(ee, ee) if bottom <= 0 else np.r_[ee[:2], ee[2] - bottom - LET_GO_DEPTH]
            for _ in range(int(abs(ee[2] - goal[2]) / self.limits.max_step_m) + 24):
                here = ctl.ee_position()
                if abs(here[2] - goal[2]) < 0.002:
                    break
                ctl.command_pose(self.filter(here, goal), self.yaw)
                ctl.set_gripper(True)
                world.step(env.cfg.sim.control_substeps)
                if self.on_motion is not None:
                    self.on_motion()
            ctl.actuate_gripper(False, on_step=self.on_motion)
            if not any(world.finger_contacts()):
                return f"let-go assist: the block stuck to a finger; set it down and opened again ({k + 1}x)"
        return "the block is still stuck to a finger: close and open the gripper again"

    # ------------------------------------------------------------------ change station
    def go_to(self, station: str) -> tuple[bool, str]:
        """Carry the held, lifted block to ``station`` (the swing; the hand ends above its drop zone), or turn there
        with an empty hand. Returns (moved, message); a refusal moves nothing. A failed gated motion raises
        ``ManualError`` and ends manual control."""
        if not self.active:
            raise RuntimeError("manual control is not active")
        env, world = self.env, self._world()
        if station not in env.layout.names:
            return False, f"unknown station {station!r}"
        if station == env.station:
            return False, f"the arm already faces {station[-1]}"
        if world.is_grasped():
            if not self._lifted():
                return False, f"lift the block at least {env.cfg.task.success_lift * 100:.0f} cm first"
            if abs(math.degrees(self.yaw)) > CARRY_YAW_LIMIT_DEG:
                return False, f"turn the wrist back within {CARRY_YAW_LIMIT_DEG:.0f} degrees of square first"
            env._wrist_yaw = self.yaw          # the swing carries at the env's wrist yaw (station frame)
            env._object_z0 = self._rest_z
            lay = env.layout
            res = swing(env, station, lay.swing, lay.limits.joint1_limit_deg, lay.limits.margin_deg,
                        on_step=self.on_step)
            if not res.ok:
                self.active = False
                raise ManualError(res.stage or Stage.TRANSIT, f"{res.reason} ({res.phase})")
            self.executor.facing = station
            self._setpoint = None
            self.station_changes += 1
            return True, f"carried the block to {station[-1]}"
        if any(world.finger_contacts()):
            return False, "open the gripper and move clear of the block first"
        if not self._switch.rehome():
            self.active = False
            raise ManualError(Stage.TURN, "the arm did not settle at home before the turn")
        try:
            self._face(station)
        except ManualError:
            self.active = False
            raise
        self.station_changes += 1
        return True, f"turned to {station[-1]}"

    # ------------------------------------------------------------------ a stand-in operator (tests, gate)
    def controls_toward(self, goal, tol: float = 0.004) -> frozenset[str]:
        """The screen controls a person would hold to bring the hand to ``goal`` (station frame): the page's
        mapping run backwards. Used by the tests and the gate's scripted operators."""
        d = np.asarray(goal, float) - self.env.controller.ee_position()
        c, s = math.cos(-self.view_yaw), math.sin(-self.view_yaw)
        sx, sy = c * d[0] - s * d[1], s * d[0] + c * d[1]
        held = set()
        for v, pos, neg in ((sx, "forward", "back"), (sy, "left", "right"), (d[2], "up", "down")):
            if v > tol / 2:
                held.add(pos)
            elif v < -tol / 2:
                held.add(neg)
        return frozenset(held)

    # ------------------------------------------------------------------ hand back
    def finish(self, force: bool = False) -> FinishResult:
        """Hand back to typed commands. Refused (manual control stays active) with the block in the gripper, unless
        ``force`` (the driver left): then the gripper opens where it is first. The arm rises, opens and returns
        home facing its station; the block must then be seen at exactly one station."""
        world = self._world()
        if self.active and any(world.finger_contacts()) and not force:
            return FinishResult(False, None, "put the block down first (open the gripper)", stats=self.stats())
        out = FinishResult(False, None, forced=force)
        if any(world.finger_contacts()):
            self.env.controller.actuate_gripper(False, steps=RELEASE_TICKS)
        self.active = False
        out.rehome_ok = self._switch.rehome()
        out.stats = self.stats()
        if not out.rehome_ok:
            out.reason = "the arm did not settle at home"
            return out
        look = self.executor.look()
        if look.station is None:
            out.reason = look.problem or "the block is not at any station"
            return out
        problem = self.startable(look.station)
        if problem is not None:
            out.reason = problem
            return out
        out.block_at, out.ok = look.station, True
        return out

    def startable(self, station: str) -> str | None:
        """None if a command can start from the block as station ``station``'s camera sees it, else why not."""
        env = self.env
        det = env.cameras.detect(station)
        if det is None:
            return f"station {station[-1]}'s camera does not see the block"
        if not spawn_region(env.cfg).contains(np.asarray(det.position[:2], float)):
            return f"the block is outside station {station[-1]}'s pick area"
        if float(det.position[2]) > env.cfg.object.size + FLAT_Z_MARGIN:     # the detector sees the top face
            return "the block is not lying flat"
        return None


__all__ = ["FinishResult", "ManualControl", "ManualError", "ManualStatus"]
