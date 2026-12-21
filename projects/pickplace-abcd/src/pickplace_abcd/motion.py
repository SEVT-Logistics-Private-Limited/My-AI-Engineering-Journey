"""Scripted joint-1 moves. ``turn_to`` (Phase 4): face a station before picking there. ``swing`` (Phase 5): carry the
held block to another station and hand over to the place skill there (its notes are on ``swing``).

``turn_to`` starts from the tucked home pose, empty-handed, and rotates joint 1 only, on a minimum-jerk profile
(zero speed and acceleration at both ends); joints 2-7 are held at home. Its limits are enforced in code on every
control tick, never left to a success rate (decision D6, ``failures.Stage``):

    before moving  the arm is at home (joints 2-7) and still        else stop: turn  "not at home"
                   the target is within the joint-1 limit - margin   else stop: limit (nothing moves)
    every tick     joint 1 (measured) within the limit - margin      else stop: limit
                   joint-1 speed (measured) <= max_speed             else stop: turn  "speed"
                   joints 2-7 within home_tolerance of home          else stop: turn  "drift"
                   no contact with anything                          else stop: turn  "contact"
    at the end     joint 1 within arrive_tolerance and still         else stop: turn  "did not arrive"

"No contact" means none at all, with one exception: the live Panda model's wrist link (``panda_link7``) and hand
(``panda_hand``) touch in every pose (decision D6 in ``docs/design.md``). Everything else counts: floor, cube,
the robot's other links. A stop commands every joint to hold where it is and returns the labelled result.

The profile peaks at ``profile_fraction`` x ``max_speed`` (54 of 60 deg/s), so the measured speed, which lags the
command slightly, stays below the hard limit with margin.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pybullet as p
from pickplace.kinematics import top_down_orientation
from pickplace.sim import ARM_JOINTS, EE_LINK, FINGER_JOINTS

from .failures import Stage
from .frames import to_world

WRIST_LINK, HAND_LINK = 6, 8         # panda_link7, panda_hand in pybullet_data's franka_panda/panda.urdf
ALLOWED_SELF_CONTACT = frozenset({frozenset({WRIST_LINK, HAND_LINK})})
MIN_JERK_PEAK = 1.875                # peak of d/ds (10 s^3 - 15 s^4 + 6 s^5), at s = 1/2
MIN_JERK_PEAK_ACC = 5.7735           # peak of d2/ds2, at s = 1/2 -+ sqrt(3)/6
STILL_DEG_S = 0.5                    # "still": joint-1 speed below this


@dataclass(frozen=True)
class TurnLimits:
    max_speed_deg_s: float           # hard limit on the measured joint-1 speed
    profile_fraction: float          # the profile's peak speed as a fraction of max_speed_deg_s
    home_tolerance_deg: float        # joints 2-7 vs home, before and during the turn
    arrive_tolerance_deg: float      # joint 1 vs the target at the end
    settle_ticks: int                # control ticks allowed after the profile to arrive and come to rest

    @staticmethod
    def from_dict(d: dict) -> TurnLimits:
        t = TurnLimits(float(d["max_speed_deg_s"]), float(d["profile_fraction"]), float(d["home_tolerance_deg"]),
                       float(d["arrive_tolerance_deg"]), int(d["settle_ticks"]))
        if not (t.max_speed_deg_s > 0 and 0 < t.profile_fraction < 1 and t.home_tolerance_deg > 0
                and t.arrive_tolerance_deg > 0 and t.settle_ticks >= 1):
            raise ValueError(f"turn limits out of range: {t}")
        return t

    @property
    def profile_speed(self) -> float:
        """The profile's peak joint-1 speed, rad/s."""
        return math.radians(self.max_speed_deg_s * self.profile_fraction)


def min_jerk(s: np.ndarray | float) -> np.ndarray | float:
    """Minimum-jerk position, 0 -> 1 as s goes 0 -> 1, with zero speed and acceleration at both ends."""
    return s ** 3 * (10 - 15 * s + 6 * s * s)


def turn_profile(q_from: float, q_to: float, peak_speed: float, dt: float,
                 peak_acc: float | None = None) -> np.ndarray:
    """Joint-1 targets, one per control tick of ``dt`` seconds, from ``q_from`` (excluded) to ``q_to`` (exactly, last)
    with a peak speed of at most ``peak_speed`` rad/s (and acceleration of at most ``peak_acc`` rad/s^2, if given).
    Empty if there is nothing to turn."""
    if peak_speed <= 0 or dt <= 0 or (peak_acc is not None and peak_acc <= 0):
        raise ValueError("peak_speed, peak_acc and dt must be positive")
    d = float(q_to) - float(q_from)
    if d == 0.0:
        return np.empty(0)
    t = MIN_JERK_PEAK * abs(d) / peak_speed
    if peak_acc is not None:
        t = max(t, math.sqrt(MIN_JERK_PEAK_ACC * abs(d) / peak_acc))
    n = max(1, math.ceil(t / dt))                     # whole ticks: the peaks only drop
    q = float(q_from) + d * min_jerk(np.arange(1, n + 1) / n)
    q[-1] = float(q_to)
    return q


@dataclass
class Joint1Stats:
    """What a joint-1 move measured (filled in tick by tick)."""
    ticks: int = 0                   # control ticks moved
    peak_speed_deg_s: float = 0.0    # measured joint 1
    peak_acc_deg_s2: float = 0.0     # measured joint 1 (difference of two tick speeds)
    max_lag_deg: float = 0.0         # measured joint 1 behind the profile
    max_drift_deg: float = 0.0       # measured joints 2-7 away from where they are held


@dataclass
class TurnResult(Joint1Stats):
    ok: bool = False
    start_deg: float = float("nan")
    target_deg: float = float("nan")
    stage: Stage | None = None       # TURN or LIMIT when not ok
    reason: str = ""
    final_deg: float = float("nan")
    contacts: list[str] = field(default_factory=list)   # the contacts that stopped it

    def label(self) -> str:
        return "ok" if self.ok else f"{self.stage}: {self.reason}"


def robot_contacts(robot: int, client: int) -> list[str]:
    """Every contact the robot has except the allowed wrist self-contact, as 'robot link a - body b link c'."""
    out = []
    for c in p.getContactPoints(bodyA=robot, physicsClientId=client):
        if c[2] == robot and frozenset({c[3], c[4]}) in ALLOWED_SELF_CONTACT:
            continue
        out.append(f"robot link {c[3]} - body {c[2]} link {c[4]}")
    return sorted(set(out))


def read_joints(scene) -> tuple[np.ndarray, np.ndarray]:
    """Arm joint positions and speeds (7 each), measured."""
    states = [p.getJointState(scene.robot_id, j, physicsClientId=scene.client) for j in ARM_JOINTS]
    return np.array([s[0] for s in states]), np.array([s[1] for s in states])


def command_joints(scene, q: np.ndarray) -> None:
    """Position targets for the 7 arm joints, at the live controller's force."""
    p.setJointMotorControlArray(scene.robot_id, ARM_JOINTS, p.POSITION_CONTROL, targetPositions=list(map(float, q)),
                                forces=[scene.cfg.robot.arm_max_force] * len(ARM_JOINTS),
                                physicsClientId=scene.client)


def solve_pose(env, target: np.ndarray, yaw: float, tol: float, iters: int) -> tuple[np.ndarray, float]:
    """Joint targets (radians) that put the hand at ``target`` with wrist ``yaw`` (both in the active station's
    frame), and how far from ``target`` they put it (m). One call of the live solver is not enough when the wrist
    turns: with the wrist rest pose in its null space it lands 11.5 mm off for a 3.75 degree turn (270 mm for 90).
    So it is re-run from its own answer (the joints set to it, forward kinematics read) until the hand lands within
    ``tol``, at most ``iters`` times; the world is saved before and restored after, so nothing moves."""
    ctl, scene, theta = env.controller, env.scene, env.theta
    w = yaw + theta
    world_target, orn = to_world(np.asarray(target, float), theta), top_down_orientation(w)
    sid = p.saveState(physicsClientId=scene.client)
    try:
        for _ in range(iters):
            q = np.asarray(ctl.solve_ik(world_target, orn, w), float)
            for j, v in zip(ARM_JOINTS, q):
                p.resetJointState(scene.robot_id, j, float(v), physicsClientId=scene.client)
            pos = p.getLinkState(scene.robot_id, EE_LINK, computeForwardKinematics=True,
                                 physicsClientId=scene.client)[4]
            err = float(np.linalg.norm(np.asarray(pos, float) - world_target))
            if err <= tol:
                break
    finally:
        p.restoreState(sid, physicsClientId=scene.client)
        p.removeState(sid, physicsClientId=scene.client)
    return q, err


def hold_here(scene) -> None:
    """Stop: every joint holds where it is."""
    command_joints(scene, read_joints(scene)[0])


def rotate_joint1(scene, hold: np.ndarray, target_q1: float, profile: np.ndarray, *, settle_ticks: int,
                  arrive_deg: float, max_speed_deg_s: float, max_acc_deg_s2: float | None, q_max: float,
                  drift_max_deg: float, check: Callable[[], tuple[Stage, str] | None],
                  stats: Joint1Stats, on_step: Callable[[], None] | None = None,
                  speed_stage: Stage = Stage.TURN) -> tuple[Stage, str] | None:
    """Drive joint 1 along ``profile`` then hold ``target_q1``, joints 2-7 held at ``hold[1:]``, checking every
    control tick: the joint-1 limit (``limit``), speed and acceleration, drift of joints 2-7 and then ``check()``
    (``speed_stage``). None once joint 1 is within ``arrive_deg`` of the target and still; else (stage, reason),
    with the arm left to the caller to hold."""
    cfg = scene.cfg
    dt = cfg.sim.time_step * cfg.sim.control_substeps
    q, _ = read_joints(scene)
    prev, prev_speed = q[0], 0.0
    arrive, still = math.radians(arrive_deg), math.radians(STILL_DEG_S)
    n = len(profile)
    for k in range(n + settle_ticks):
        q1_cmd = float(profile[k]) if k < n else float(target_q1)
        command_joints(scene, np.r_[q1_cmd, hold[1:]])
        scene.step(cfg.sim.control_substeps)
        stats.ticks += 1
        if on_step is not None:
            on_step()
        q, qd = read_joints(scene)
        speed = (q[0] - prev) / dt
        acc = (speed - prev_speed) / dt
        prev, prev_speed = q[0], speed
        stats.peak_speed_deg_s = max(stats.peak_speed_deg_s, math.degrees(abs(speed)))
        stats.peak_acc_deg_s2 = max(stats.peak_acc_deg_s2, math.degrees(abs(acc)))
        stats.max_lag_deg = max(stats.max_lag_deg, math.degrees(abs(q[0] - q1_cmd)))
        drift = math.degrees(float(np.max(np.abs(q[1:] - hold[1:]))))
        stats.max_drift_deg = max(stats.max_drift_deg, drift)
        if abs(q[0]) > q_max:
            return Stage.LIMIT, f"joint 1 at {math.degrees(q[0]):.2f} deg passed the limit - margin"
        if math.degrees(abs(speed)) > max_speed_deg_s:
            return speed_stage, f"speed {math.degrees(abs(speed)):.2f} deg/s > {max_speed_deg_s:g}"
        if max_acc_deg_s2 is not None and math.degrees(abs(acc)) > max_acc_deg_s2:
            return speed_stage, f"acceleration {math.degrees(abs(acc)):.1f} deg/s^2 > {max_acc_deg_s2:g}"
        if drift > drift_max_deg:
            return speed_stage, f"drift: a joint of 2-7 moved {drift:.3f} deg from where it is held"
        breach = check()
        if breach is not None:
            return breach
        if k >= n - 1 and abs(q[0] - target_q1) <= arrive and abs(qd[0]) <= still:
            return None
    return speed_stage, f"did not arrive within {settle_ticks} settle ticks"


def turn_to(scene, home: np.ndarray, target_q1: float, limits: TurnLimits, joint1_limit_deg: float,
            margin_deg: float, on_step: Callable[[], None] | None = None) -> TurnResult:
    """Rotate joint 1 of ``scene``'s robot (a live ``Scene``, world frame) from the home pose to ``target_q1``
    (radians, absolute), holding joints 2-7 at ``home`` (7 values; ``home[0]`` is ignored). See the module notes
    for the checks. ``on_step`` runs after every control tick (video, recording)."""
    cfg = scene.cfg
    dt = cfg.sim.time_step * cfg.sim.control_substeps
    home = np.asarray(home, float)
    q_max = math.radians(joint1_limit_deg - margin_deg)
    q, qd = read_joints(scene)
    res = TurnResult(start_deg=math.degrees(q[0]), target_deg=math.degrees(target_q1))

    def stop(stage: Stage, reason: str) -> TurnResult:
        hold_here(scene)
        res.stage, res.reason, res.final_deg = stage, reason, math.degrees(read_joints(scene)[0][0])
        return res

    if not math.isfinite(target_q1) or abs(target_q1) > q_max + 1e-12:
        return stop(Stage.LIMIT, f"target {math.degrees(target_q1):.2f} deg is outside the joint-1 limit - margin "
                                 f"(+-{math.degrees(q_max):.2f})")
    drift = float(np.max(np.abs(q[1:] - home[1:])))
    if drift > math.radians(limits.home_tolerance_deg) or abs(qd[0]) > math.radians(STILL_DEG_S):
        res.max_drift_deg = math.degrees(drift)
        return stop(Stage.TURN, "not at home: joints 2-7 off home or joint 1 moving")

    def no_contact() -> tuple[Stage, str] | None:
        contacts = robot_contacts(scene.robot_id, scene.client)
        if contacts:
            res.contacts = contacts
            return Stage.TURN, "contact: " + "; ".join(contacts)
        return None

    breach = rotate_joint1(scene, home, target_q1, turn_profile(q[0], target_q1, limits.profile_speed, dt),
                           settle_ticks=limits.settle_ticks, arrive_deg=limits.arrive_tolerance_deg,
                           max_speed_deg_s=limits.max_speed_deg_s, max_acc_deg_s2=None, q_max=q_max,
                           drift_max_deg=limits.home_tolerance_deg, check=no_contact, stats=res, on_step=on_step)
    if breach is not None:
        return stop(*breach)
    res.ok, res.final_deg = True, math.degrees(read_joints(scene)[0][0])
    return res


# ------------------------------------------------------------------ the swing (Phase 5)
@dataclass(frozen=True)
class SwingLimits:
    carry_height: float              # hand height for the swing (inside the place skill's held_height_range)
    handover_height: float           # hand height at the end, above the target zone's centre
    max_speed_deg_s: float           # hard limits on the measured joint-1 speed and acceleration
    max_acc_deg_s2: float
    profile_fraction: float          # the profile's peaks as a fraction of the limits
    arrive_tolerance_deg: float
    rotate_settle_ticks: int         # ticks allowed after the profile to arrive and come to rest
    settle_ticks: int                # ticks held at the hand-over point before the rebase
    max_slip: float                  # metres the block may move in the hand
    drift_tolerance_deg: float       # joints 2-7 vs where they are held during the rotation
    handover_hand_z: tuple[float, float]    # the place skill's trained "above the goal" start: hand height ...
    handover_xy_tolerance: float            # ... and hand within this of the goal along x and y

    @staticmethod
    def from_dict(d: dict) -> SwingLimits:
        s = SwingLimits(float(d["carry_height"]), float(d["handover_height"]), float(d["max_speed_deg_s"]),
                        float(d["max_acc_deg_s2"]), float(d["profile_fraction"]), float(d["arrive_tolerance_deg"]),
                        int(d["rotate_settle_ticks"]), int(d["settle_ticks"]), float(d["max_slip"]),
                        float(d["drift_tolerance_deg"]), tuple(float(v) for v in d["handover_hand_z"]),
                        float(d["handover_xy_tolerance"]))
        lo, hi = s.handover_hand_z
        if not (s.max_speed_deg_s > 0 and s.max_acc_deg_s2 > 0 and 0 < s.profile_fraction < 1
                and s.arrive_tolerance_deg > 0 and s.rotate_settle_ticks >= 1 and s.settle_ticks >= 0
                and s.max_slip > 0 and s.drift_tolerance_deg > 0 and s.handover_xy_tolerance > 0
                and 0 < lo <= s.handover_height <= hi < s.carry_height):
            raise ValueError(f"swing limits out of range: {s}")
        return s


@dataclass(frozen=True)
class TurnChoice:
    """Which way joint 1 turns between two stations (radians, signed)."""
    delta: float | None              # the turn taken; None when neither way stays inside the limit
    shortest: float                  # the shorter way round, whether or not it is allowed
    long_way: bool                   # the shorter way is blocked by the joint-1 limit, so the turn takes the other

    @property
    def why(self) -> str:
        if not self.long_way:
            return ""
        return (f"the short way ({abs(math.degrees(self.shortest)):.0f} deg) passes behind the robot, where its "
                f"base joint stops; it turns {abs(math.degrees(self.delta)):.0f} deg the other way")


def choose_turn(q_from: float, theta_a: float, theta_b: float, q_max: float) -> TurnChoice:
    """The way round from station heading ``theta_a`` to ``theta_b`` for joint 1 starting at ``q_from``: the shorter
    of the two ways that keeps joint 1 within +-``q_max`` for the whole turn. Joint 1 moves monotonically from
    ``q_from`` to ``q_from + delta``, so the turn stays inside the limit exactly when both ends do. The Panda's joint 1
    cannot turn through the back (+-166 deg), so between stations either side of the back the shorter way can be
    blocked; then the other way is taken and ``long_way`` says so (it is never silent)."""
    plain = theta_b - theta_a                       # one of the two ways round, kept bit for bit (no rounding)
    other = plain - math.copysign(2 * math.pi, plain) if plain else 0.0
    short, long_ = (plain, other) if abs(plain) <= abs(other) else (other, plain)
    for delta in (short, long_):
        if abs(q_from) <= q_max and abs(q_from + delta) <= q_max:
            return TurnChoice(delta, short, delta == long_ and long_ != short)
    return TurnChoice(None, short, False)


@dataclass
class SwingResult(Joint1Stats):
    ok: bool = False
    from_station: str = ""
    to_station: str = ""
    stage: Stage | None = None       # GRASP (precondition), TRANSIT, LIMIT or PLAN when not ok
    reason: str = ""
    phase: str = ""                  # where it ended: check, up, centre, rotate, lower, handover, settle, done
    rotate_deg: float = 0.0          # joint 1, signed
    shortest_deg: float = 0.0        # the shorter way round, signed (equal to rotate_deg unless long_way)
    long_way: bool = False           # the shorter way is past the joint-1 limit, so it turned the other way
    max_slip_m: float = 0.0          # how far the block moved in the hand (simulator truth)
    handover_hand: tuple[float, float, float] | None = None    # hand position at the hand-over, target frame
    contacts: list[str] = field(default_factory=list)

    def label(self) -> str:
        return "ok" if self.ok else f"{self.stage}: {self.reason} ({self.phase})"


GRIPPER_LINKS = frozenset({HAND_LINK, *FINGER_JOINTS})   # palm + fingers: the hold itself (F7)


def carry_contacts(robot: int, cube: int, client: int) -> list[str]:
    """Contacts of the arm and the held block other than gripper-block (the hold) and the wrist self-contact.

    A deep but valid hold seats the block against the palm (link 8) as well as the fingers (F7), so palm-block
    contact is the grasp, not a collision. Every other arm link touching anything, and the block touching any
    other body, is a violation."""
    out = []
    for c in p.getContactPoints(bodyA=robot, physicsClientId=client):
        if c[2] == robot and frozenset({c[3], c[4]}) in ALLOWED_SELF_CONTACT:
            continue
        if c[2] == cube and c[3] in GRIPPER_LINKS:
            continue
        out.append(f"robot link {c[3]} - body {c[2]} link {c[4]}")
    for c in p.getContactPoints(bodyA=cube, physicsClientId=client):
        if c[2] != robot:
            out.append(f"block - body {c[2]} link {c[4]}")
    return sorted(set(out))


def arm_contacts(robot: int, client: int) -> list[str]:
    """``robot_contacts`` less the gripper's own: fingers closed on nothing touch each other (and the palm). Every
    contact of the arm with anything else, or between other links, still counts. The empty-hand crane turn."""
    out = []
    for c in p.getContactPoints(bodyA=robot, physicsClientId=client):
        if c[2] == robot and (frozenset({c[3], c[4]}) in ALLOWED_SELF_CONTACT
                              or (c[3] in GRIPPER_LINKS and c[4] in GRIPPER_LINKS)):
            continue
        out.append(f"robot link {c[3]} - body {c[2]} link {c[4]}")
    return sorted(set(out))


def block_in_hand(scene) -> np.ndarray:
    """The block's centre in the hand's frame (the grasp-point link), simulator truth."""
    ee = p.getLinkState(scene.robot_id, EE_LINK, computeForwardKinematics=True, physicsClientId=scene.client)
    cube, _ = p.getBasePositionAndOrientation(scene.object_id, physicsClientId=scene.client)
    rot = np.array(p.getMatrixFromQuaternion(ee[5])).reshape(3, 3)
    return rot.T @ (np.asarray(cube) - np.asarray(ee[4]))


def swing(env, to_station: str, limits: SwingLimits, joint1_limit_deg: float, margin_deg: float,
          speed_factor: float = 1.0, on_step: Callable[[], None] | None = None) -> SwingResult:
    """Carry the held block from the station ``env`` works at to ``to_station`` (plan, Phase 5), and hand over to
    the place skill there: the env is rebased to ``to_station`` and its hand is above that station's drop zone.

    ``env`` is a ``StationPickPlaceEnv`` after a pick. Steps, each checked on every control tick:

        check     the block is held and lifted >= task.success_lift, else stop: grasp (nothing moves)
        up        straight up to ``carry_height``
        centre    straight, at carry height, to above this station's drop-zone centre
        rotate    joint 1 only, by the two stations' angle difference, minimum jerk (speed and acceleration
                  peaks at ``profile_fraction`` of the limits); joints 2-7 held. The hand moves on a circle at
                  constant height and radius and arrives above the target station's drop-zone centre.
        (rebase)  the env's frame becomes the target station's (``env.rebase``)
        lower     straight down to ``handover_height``
        handover  the hand is inside the place skill's trained "above the goal" start, else stop: transit
        settle    ``settle_ticks`` held there, then the estimator is re-primed from the target's camera

    Every tick: the block still grasped, moved less than ``max_slip`` in the hand, no contact except finger-block
    (and the live model's wrist self-contact), joint 1 within the limit - margin (``limit``); during the rotation
    also speed, acceleration and drift. A breach (``transit`` or ``limit``) holds every joint where it is.
    ``speed_factor`` scales the rotation's profile and its speed and acceleration limits (the margin test).
    """
    scene, ctl, cfg = env.scene.world, env.controller, env.cfg
    res = SwingResult(from_station=env.station, to_station=to_station)
    q_max = math.radians(joint1_limit_deg - margin_deg)
    stage = {"name": "check"}

    def stop(st: Stage, reason: str) -> SwingResult:
        hold_here(scene)
        res.stage, res.reason, res.phase = st, reason, stage["name"]
        return res

    if to_station == env.station:
        return stop(Stage.PLAN, f"the block is already at {to_station}")
    theta_a, theta_b = env.theta, env.station_theta(to_station)
    lift = float(scene.object_state().position[2]) - env._object_z0
    if not scene.is_grasped() or lift < cfg.task.success_lift:
        return stop(Stage.GRASP, f"block not held and lifted (grasped {scene.is_grasped()}, lift {lift:.3f} m)")
    slip0 = block_in_hand(scene)
    yaw = env.wrist_yaw                                   # station frame; a joint-1 rotation keeps it
    centre = np.asarray(env.layout.frame.drop_center, float)
    breach: list[tuple[Stage, str]] = []

    def carry_check() -> tuple[Stage, str] | None:
        if abs(read_joints(scene)[0][0]) > q_max:
            return Stage.LIMIT, f"joint 1 passed the limit - margin ({math.degrees(q_max):.1f} deg)"
        if not scene.is_grasped():
            return Stage.TRANSIT, "dropped: the fingers lost the block"
        slip = float(np.linalg.norm(block_in_hand(scene) - slip0))
        res.max_slip_m = max(res.max_slip_m, slip)
        if slip >= limits.max_slip:
            return Stage.TRANSIT, f"slip: the block moved {slip * 1000:.1f} mm in the hand"
        contacts = carry_contacts(scene.robot_id, scene.object_id, scene.client)
        if contacts:
            res.contacts = contacts
            return Stage.TRANSIT, "contact: " + "; ".join(contacts)
        return None

    def abort() -> bool:                                  # move_linear's per-tick hook
        res.ticks += 1
        if not breach:
            b = carry_check()
            if b is not None:
                breach.append(b)
        return bool(breach)

    def move(name: str, target: np.ndarray) -> SwingResult | None:
        stage["name"] = name
        reached = ctl.move_linear(target, yaw, on_step=on_step, should_abort=abort)
        if breach:
            return stop(*breach[0])
        if not reached:
            return stop(Stage.TRANSIT, f"did not reach {np.round(target, 3).tolist()}")
        return None

    hand = ctl.ee_position()
    for name, target in (("up", np.r_[hand[:2], limits.carry_height]), ("centre", np.r_[centre, limits.carry_height])):
        stopped = move(name, target)
        if stopped is not None:
            return stopped

    # Rotate: hold joints 2-7 where the controller holds them now (its IK for this pose), turn joint 1 only.
    stage["name"] = "rotate"
    world_yaw = yaw + theta_a
    hold = ctl.solve_ik(to_world(np.r_[centre, limits.carry_height], theta_a), top_down_orientation(world_yaw),
                        world_yaw)
    turn = choose_turn(float(hold[0]), theta_a, theta_b, q_max)    # the shorter way that joint 1 can take
    res.shortest_deg, res.long_way = math.degrees(turn.shortest), turn.long_way
    if turn.delta is None:
        res.rotate_deg = res.shortest_deg
        return stop(Stage.LIMIT, f"joint 1 at {math.degrees(float(hold[0])):.1f} deg cannot turn "
                                 f"{res.shortest_deg:.1f} deg either way without passing the limit - margin")
    delta = turn.delta
    target_q1 = float(hold[0]) + delta
    res.rotate_deg = math.degrees(delta)
    dt = cfg.sim.time_step * cfg.sim.control_substeps
    v = math.radians(limits.max_speed_deg_s * speed_factor)
    a = math.radians(limits.max_acc_deg_s2 * speed_factor)
    profile = turn_profile(float(hold[0]), target_q1, v * limits.profile_fraction, dt, a * limits.profile_fraction)
    b = rotate_joint1(scene, hold, target_q1, profile, settle_ticks=limits.rotate_settle_ticks,
                      arrive_deg=limits.arrive_tolerance_deg, max_speed_deg_s=limits.max_speed_deg_s * speed_factor,
                      max_acc_deg_s2=limits.max_acc_deg_s2 * speed_factor, q_max=q_max,
                      drift_max_deg=limits.drift_tolerance_deg, check=carry_check, stats=res, on_step=on_step,
                      speed_stage=Stage.TRANSIT)
    if b is not None:
        return stop(*b)

    env.rebase(to_station)                                # frames, stored positions: the target station's
    stopped = move("lower", np.r_[centre, limits.handover_height])
    if stopped is not None:
        return stopped
    stage["name"] = "handover"
    hand = ctl.ee_position()
    res.handover_hand = tuple(float(v) for v in hand)
    lo, hi = limits.handover_hand_z
    if not (np.all(np.abs(hand[:2] - centre) <= limits.handover_xy_tolerance) and lo <= hand[2] <= hi):
        return stop(Stage.TRANSIT, f"hand-over at {np.round(hand, 4).tolist()} is outside the trained start")
    stage["name"] = "settle"
    target = np.r_[centre, limits.handover_height]
    for _ in range(limits.settle_ticks):
        ctl.command_pose(target, yaw)
        scene.step(cfg.sim.control_substeps)
        if on_step is not None:
            on_step()
        if abort():
            return stop(*breach[0])
    env.reprime()
    stage["name"] = res.phase = "done"
    res.ok = True
    return res
