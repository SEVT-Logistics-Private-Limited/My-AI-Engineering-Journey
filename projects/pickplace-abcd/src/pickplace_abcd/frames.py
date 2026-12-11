"""World <-> station frame: a rotation about the robot base's vertical axis.

A station at angle ``theta`` is today's front box turned by ``theta`` about the base joint. Its frame is the
world frame turned by the same angle, so a skill acting in the station frame sees exactly the front box:

    to_station(p, theta) = R(-theta) . p        to_world(p, theta) = R(theta) . p

Only x and y turn; z (heights) and the gripper command are unchanged. Yaws shift by ``theta`` and wrap to
[-pi, pi). At ``theta == 0`` every function returns its input unchanged (cos 0 = 1 and sin 0 = 0 exactly), so a
station at 0 degrees is bit-identical to the live front box.
"""

from __future__ import annotations

import math

import numpy as np

TWO_PI = 2.0 * math.pi


def wrap(angle):
    """An angle (or array of angles) wrapped to [-pi, pi).

    Angles already in range are returned unchanged, bit for bit: ``(a + pi) % 2pi - pi`` would round them.
    """
    if np.ndim(angle):
        a = np.asarray(angle, dtype=float)
        return np.where((a >= -math.pi) & (a < math.pi), a, (a + math.pi) % TWO_PI - math.pi)
    a = float(angle)
    return a if -math.pi <= a < math.pi else (a + math.pi) % TWO_PI - math.pi


def _rotate_xy(p, theta: float) -> np.ndarray:
    """Rotate the x/y part of a point (or the last axis of an array of points) by ``theta``; z passes through."""
    p = np.asarray(p, dtype=float)
    if p.shape[-1] not in (2, 3):
        raise ValueError(f"expected points with 2 or 3 coordinates, got shape {p.shape}")
    c, s = math.cos(theta), math.sin(theta)
    out = p.copy()
    out[..., 0] = c * p[..., 0] - s * p[..., 1]
    out[..., 1] = s * p[..., 0] + c * p[..., 1]
    return out


def to_station(p, theta: float) -> np.ndarray:
    """A world point (x, y[, z]) in the frame of the station at angle ``theta`` (radians)."""
    return _rotate_xy(p, -theta)


def to_world(p, theta: float) -> np.ndarray:
    """A station-frame point (x, y[, z]) in the world frame."""
    return _rotate_xy(p, theta)


def yaw_to_station(yaw: float, theta: float) -> float:
    """A world yaw seen from the station at ``theta``."""
    return wrap(yaw - theta)


def yaw_to_world(yaw: float, theta: float) -> float:
    """A station-frame yaw in the world frame."""
    return wrap(yaw + theta)


def action_to_world(action, theta: float) -> np.ndarray:
    """A station-frame action [dx, dy, dz, grip] in the world frame: only dx, dy turn."""
    a = np.asarray(action, dtype=float)
    out = a.copy()
    out[..., :2] = _rotate_xy(a[..., :2], theta)
    return out


def action_to_station(action, theta: float) -> np.ndarray:
    """A world action [dx, dy, dz, grip] in the station frame."""
    return action_to_world(action, -theta)


def quat_to_world(q, theta: float) -> np.ndarray:
    """A station-frame orientation (quaternion x, y, z, w) in the world frame: turned by ``theta`` about z.

    Left-multiplies by the rotation about z; at ``theta == 0`` that is the identity, exactly.
    """
    x, y, z, w = (float(v) for v in q)
    s, c = math.sin(theta / 2), math.cos(theta / 2)
    return np.array([c * x - s * y, c * y + s * x, c * z + s * w, c * w - s * z])


def quat_to_station(q, theta: float) -> np.ndarray:
    """A world orientation (quaternion x, y, z, w) seen from the station at ``theta``."""
    return quat_to_world(q, -theta)


def transform_to_station(T, theta: float) -> np.ndarray:
    """A 4x4 world pose (``T_world_x``) as a pose in the station frame: ``R(-theta) . T``."""
    T = np.asarray(T, dtype=float)
    if T.shape != (4, 4):
        raise ValueError(f"expected a 4x4 transform, got shape {T.shape}")
    out = T.copy()
    out[:3, :3] = to_station(T[:3, :3].T, theta).T      # each column (an axis direction) turns
    out[:3, 3] = to_station(T[:3, 3], theta)
    return out


def deg(theta_deg: float) -> float:
    """Degrees to radians (station angles are configured in degrees)."""
    return math.radians(theta_deg)
