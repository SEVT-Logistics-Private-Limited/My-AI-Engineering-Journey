"""Scripted joint-1 moves. ``turn_to`` (Phase 4): face a station before picking there. ``swing`` follows in Phase 5.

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
from pickplace.sim import ARM_JOINTS

from .failures import Stage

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


def turn_profile(q_from: float, q_to: float, peak_speed: float, dt: float) -> np.ndarray:
    """Joint-1 targets, one per control tick of ``dt`` seconds, from ``q_from`` (excluded) to ``q_to`` (exactly, last)
    with a peak speed of at most ``peak_speed`` rad/s. Empty if there is nothing to turn."""
    if peak_speed <= 0 or dt <= 0:
        raise ValueError("peak_speed and dt must be positive")
    d = float(q_to) - float(q_from)
    if d == 0.0:
        return np.empty(0)
    n = max(1, math.ceil(MIN_JERK_PEAK * abs(d) / peak_speed / dt))       # whole ticks: the peak only drops
    q = float(q_from) + d * min_jerk(np.arange(1, n + 1) / n)
    q[-1] = float(q_to)
    return q


@dataclass
class TurnResult:
    ok: bool
    start_deg: float
    target_deg: float
    stage: Stage | None = None       # TURN or LIMIT when not ok
    reason: str = ""
    ticks: int = 0                   # control ticks moved (profile + settling)
    final_deg: float = float("nan")
    peak_speed_deg_s: float = 0.0    # measured joint 1
    max_lag_deg: float = 0.0         # measured joint 1 behind the profile
    max_drift_deg: float = 0.0       # measured joints 2-7 away from home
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


def turn_to(scene, home: np.ndarray, target_q1: float, limits: TurnLimits, joint1_limit_deg: float,
            margin_deg: float, on_step: Callable[[], None] | None = None) -> TurnResult:
    """Rotate joint 1 of ``scene``'s robot (a live ``Scene``, world frame) from the home pose to ``target_q1``
    (radians, absolute), holding joints 2-7 at ``home`` (7 values; ``home[0]`` is ignored). See the module notes
    for the checks. ``on_step`` runs after every control tick (video, recording)."""
    cfg, robot, client = scene.cfg, scene.robot_id, scene.client
    dt = cfg.sim.time_step * cfg.sim.control_substeps
    force = [cfg.robot.arm_max_force] * len(ARM_JOINTS)
    home = np.asarray(home, float)
    q_max = math.radians(joint1_limit_deg - margin_deg)

    def read() -> tuple[np.ndarray, np.ndarray]:
        states = [p.getJointState(robot, j, physicsClientId=client) for j in ARM_JOINTS]
        return np.array([s[0] for s in states]), np.array([s[1] for s in states])

    def command(q1: float, rest: np.ndarray) -> None:
        targets = np.r_[q1, rest]
        p.setJointMotorControlArray(robot, ARM_JOINTS, p.POSITION_CONTROL, targetPositions=targets.tolist(),
                                    forces=force, physicsClientId=client)

    q, qd = read()
    res = TurnResult(False, math.degrees(q[0]), math.degrees(target_q1))

    def stop(stage: Stage, reason: str) -> TurnResult:
        held, _ = read()
        command(held[0], held[1:])                    # hold where it is
        res.stage, res.reason, res.final_deg = stage, reason, math.degrees(held[0])
        return res

    if not math.isfinite(target_q1) or abs(target_q1) > q_max + 1e-12:
        return stop(Stage.LIMIT, f"target {math.degrees(target_q1):.2f} deg is outside the joint-1 limit - margin "
                                 f"(+-{math.degrees(q_max):.2f})")
    drift = float(np.max(np.abs(q[1:] - home[1:])))
    if drift > math.radians(limits.home_tolerance_deg) or abs(qd[0]) > math.radians(STILL_DEG_S):
        res.max_drift_deg = math.degrees(drift)
        return stop(Stage.TURN, "not at home: joints 2-7 off home or joint 1 moving")

    profile = turn_profile(q[0], target_q1, limits.profile_speed, dt)
    prev = q[0]
    vmax, drift_max = math.radians(limits.max_speed_deg_s), math.radians(limits.home_tolerance_deg)
    arrive, still = math.radians(limits.arrive_tolerance_deg), math.radians(STILL_DEG_S)
    n = len(profile)
    for k in range(n + limits.settle_ticks):
        q1_cmd = profile[k] if k < n else float(target_q1)
        command(q1_cmd, home[1:])
        scene.step(cfg.sim.control_substeps)
        res.ticks += 1
        if on_step is not None:
            on_step()
        q, qd = read()
        speed = abs(q[0] - prev) / dt
        prev = q[0]
        res.peak_speed_deg_s = max(res.peak_speed_deg_s, math.degrees(speed))
        res.max_lag_deg = max(res.max_lag_deg, math.degrees(abs(q[0] - q1_cmd)))
        drift = float(np.max(np.abs(q[1:] - home[1:])))
        res.max_drift_deg = max(res.max_drift_deg, math.degrees(drift))
        if abs(q[0]) > q_max:
            return stop(Stage.LIMIT, f"joint 1 at {math.degrees(q[0]):.2f} deg passed the limit - margin")
        if speed > vmax:
            return stop(Stage.TURN, f"speed {math.degrees(speed):.2f} deg/s > {limits.max_speed_deg_s:g}")
        if drift > drift_max:
            return stop(Stage.TURN, f"drift: a joint of 2-7 moved {math.degrees(drift):.3f} deg from home")
        contacts = robot_contacts(robot, client)
        if contacts:
            res.contacts = contacts
            return stop(Stage.TURN, "contact: " + "; ".join(contacts))
        if k >= n - 1 and abs(q[0] - target_q1) <= arrive and abs(qd[0]) <= still:
            res.ok, res.final_deg = True, math.degrees(q[0])
            return res
    return stop(Stage.TURN, f"did not arrive within {limits.settle_ticks} settle ticks")
