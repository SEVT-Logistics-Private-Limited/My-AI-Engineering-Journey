"""The arm on its own: where the hand is for given joints, and joints for a wanted hand pose (mink).

Hand poses are in the robot's frame: x forward, y left, z up from the floor, origin at the base's centre. A hand
points down, tilted forward by ``tilt`` and turned by ``yaw`` about the vertical; the fingers close sideways.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import mink
import mujoco
import numpy as np

from .world import ARM_JOINTS, BASE_JOINTS, ROBOT_XML

# The arm folded over the base, hand down (the model's own "retract" pose). A held block stays within 20 cm of the
# robot's centre, inside the 34 cm driving circle. Checked by tests/test_arm.py.
TUCK = np.array([0.0, -0.34906585, 3.14159265, -2.54818071, 0.0, -0.87266463, 1.57079633])
# Hand out in front of the robot: the middle of the space it works in, and where the search for joints starts.
READY = np.array([0.0, 0.25, 3.14159265, -1.15, 0.0, -1.4, 1.57079633])
POS_TOL_M = 0.0005
ROT_TOL = math.radians(0.3)
STOP_MARGIN = math.radians(1)           # no joint is ever told to go onto its hard stop
SETTLED_RAD = math.radians(0.3)         # the seventh joint is free: a solution counts once it has settled too (H2)


@dataclass(frozen=True)
class Hand:
    """A wanted hand pose: grip point and direction."""

    x: float
    y: float
    z: float
    yaw: float = 0.0
    tilt: float = 0.0

    @property
    def pos(self) -> np.ndarray:
        return np.array([self.x, self.y, self.z])

    @property
    def rot(self) -> np.ndarray:
        """Columns: finger closing direction (left), second axis, pointing direction."""
        st, ct, sy, cy = math.sin(self.tilt), math.cos(self.tilt), math.sin(self.yaw), math.cos(self.yaw)
        point = np.array([st * cy, st * sy, -ct])
        close = np.array([-sy, cy, 0.0])
        return np.column_stack([close, np.cross(point, close), point])

    def back(self, distance: float) -> Hand:
        """The same hand moved back against its pointing direction."""
        p = self.pos - distance * self.rot[:, 2]
        return replace(self, x=float(p[0]), y=float(p[1]), z=float(p[2]))

    def up(self, distance: float) -> Hand:
        return replace(self, z=self.z + distance)

    def toward(self, other: Hand, s: float) -> Hand:
        """A pose part of the way to another (straight line, s from 0 to 1)."""
        def mix(a: float, b: float) -> float:
            return a + (b - a) * s
        return Hand(*(mix(getattr(self, k), getattr(other, k)) for k in ("x", "y", "z", "yaw", "tilt")))


class Arm:
    """Kinematics of the seven arm joints, on a small model without wheels, fingers or house."""

    def __init__(self) -> None:
        spec = mujoco.MjSpec.from_file(str(ROBOT_XML))
        for group in ("keys", "actuators", "equalities", "tendons", "excludes"):
            while len(items := getattr(spec, group)):
                spec.delete(items[0])
        for j in [j for j in spec.joints if j.name not in ARM_JOINTS]:
            spec.delete(j)
        self.model = spec.compile()
        assert self.model.nq == 7, "only the arm joints may be left"
        assert not any(j in ARM_JOINTS for j in BASE_JOINTS)
        self.model.jnt_range[self.model.jnt_limited > 0] += (STOP_MARGIN, -STOP_MARGIN)
        self.config = mink.Configuration(self.model)
        self.hand = mink.FrameTask("pinch_site", "site", position_cost=10.0, orientation_cost=3.0, lm_damping=1e-4)
        self.posture = mink.PostureTask(self.model, cost=1e-3)
        self.posture.set_target(READY)
        self.stay = [mink.ConfigurationLimit(self.model)]

    def fk(self, q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        self.config.update(np.asarray(q, float))
        t = self.config.get_transform_frame_to_world("pinch_site", "site")
        return t.translation().copy(), t.rotation().as_matrix().copy()

    def _aim(self, hand: Hand) -> None:
        self.hand.set_target(mink.SE3.from_rotation_and_translation(mink.SO3.from_matrix(hand.rot), hand.pos))

    def error(self, q: np.ndarray, hand: Hand) -> tuple[float, float]:
        """How far joints ``q`` are from a hand pose: metres and radians."""
        p, r = self.fk(q)
        c = (np.trace(r.T @ hand.rot) - 1) / 2
        return float(np.linalg.norm(p - hand.pos)), math.acos(min(1.0, max(-1.0, c)))

    def solve(self, hand: Hand, q0: np.ndarray | None = None) -> np.ndarray | None:
        """Joints for a hand pose, near ``q0`` if possible; None if the arm cannot reach it."""
        starts = [READY, TUCK, READY + [0, 0.5, 0, 0.5, 0, -0.3, 0], READY - [0, 0.5, 0, 0.7, 0, -0.5, 0]]
        for start in [q0, *starts] if q0 is not None else starts:
            if (q := self.descend(hand, start)) is not None:
                return q
        return None

    def descend(self, hand: Hand, start: np.ndarray, rounds: int = 120, drift: float | None = None) -> np.ndarray | None:
        """Joints for a hand pose, found by moving from ``start``; None if that does not arrive.

        Seven joints for six directions: one motion is left over that does not move the hand. It goes toward READY, at most
        ``drift`` in one call if that is given. A person's hand moves need that: at the wrist's limit the joints would
        otherwise jump through that motion at full speed (docs/failures.md, H15)."""
        q = np.asarray(start, float).copy()
        self._aim(hand)
        self.posture.set_target(READY if drift is None else q + np.clip(READY - q, -drift, drift))
        best, stale = np.inf, 0
        for _ in range(rounds):
            self.config.update(q)
            v = mink.solve_ik(self.config, [self.hand, self.posture], 1.0, "daqp", 1e-6, limits=self.stay)
            move = np.clip(v, -0.3, 0.3)
            q = np.asarray(self.config.integrate(move, 1.0))
            p, r = self.error(q, hand)
            if p < POS_TOL_M and r < ROT_TOL and np.abs(move).max() < SETTLED_RAD:
                return q
            stale = 0 if p + 0.2 * r < best - 1e-5 else stale + 1
            best = min(best, p + 0.2 * r)
            if stale > 15:
                break
        return None
