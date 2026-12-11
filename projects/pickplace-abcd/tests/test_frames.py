import math

import numpy as np
import pytest

from pickplace_abcd import frames as F

ANGLES = [0.0, math.radians(45), math.radians(-45), math.radians(120), math.radians(-120), math.pi / 2, 3.0, -3.1]


@pytest.mark.parametrize("theta", ANGLES)
def test_point_round_trip_is_exact_to_1e12(theta):
    rng = np.random.default_rng(0)
    pts = rng.uniform(-1, 1, size=(1000, 3))
    back = F.to_world(F.to_station(pts, theta), theta)
    assert np.max(np.abs(back - pts)) < 1e-12
    back2 = F.to_station(F.to_world(pts, theta), theta)
    assert np.max(np.abs(back2 - pts)) < 1e-12


def test_zero_is_the_identity_bit_for_bit():
    rng = np.random.default_rng(1)
    pts = rng.uniform(-1, 1, size=(1000, 3))
    acts = rng.uniform(-1, 1, size=(1000, 4))
    assert np.array_equal(F.to_station(pts, 0.0), pts)
    assert np.array_equal(F.to_world(pts, 0.0), pts)
    assert np.array_equal(F.action_to_world(acts, 0.0), acts)
    assert np.array_equal(F.action_to_station(acts, 0.0), acts)
    for y in rng.uniform(-math.pi, math.pi, 100):
        assert F.yaw_to_station(float(y), 0.0) == float(y)
        assert F.yaw_to_world(float(y), 0.0) == float(y)


def test_four_quarter_turns_return_to_the_start():
    p = np.array([0.525, 0.1, 0.3])
    q = p
    for _ in range(4):
        q = F.to_world(q, math.pi / 2)
    assert np.max(np.abs(q - p)) < 1e-12


def test_quarter_turn_direction():
    # The front box centre turned +90 degrees (counter-clockwise from above) lies on +y.
    assert np.allclose(F.to_world([0.525, 0.0, 0.1], math.pi / 2), [0.0, 0.525, 0.1], atol=1e-15)
    assert np.allclose(F.to_station([0.0, 0.525, 0.1], math.pi / 2), [0.525, 0.0, 0.1], atol=1e-15)


def test_z_and_gripper_are_unchanged():
    p = np.array([0.4, -0.2, 0.123456789])
    assert F.to_world(p, 1.0)[2] == p[2]
    a = np.array([0.1, 0.2, -0.3, 0.7])
    w = F.action_to_world(a, 1.0)
    assert w[2] == a[2] and w[3] == a[3]
    assert np.isclose(np.linalg.norm(w[:2]), np.linalg.norm(a[:2]))


def test_2d_points_work_too():
    assert np.allclose(F.to_world([1.0, 0.0], math.pi / 2), [0.0, 1.0], atol=1e-15)


def test_bad_shape_is_refused():
    with pytest.raises(ValueError):
        F.to_world([1.0, 2.0, 3.0, 4.0], 0.5)


@pytest.mark.parametrize("yaw,expected", [
    (math.pi, -math.pi), (-math.pi, -math.pi), (3 * math.pi, -math.pi), (math.pi - 1e-9, math.pi - 1e-9),
    (2 * math.pi, 0.0), (-2.5 * math.pi, -0.5 * math.pi), (0.0, 0.0),
])
def test_yaw_wrap_is_in_minus_pi_to_pi(yaw, expected):
    assert F.wrap(yaw) == pytest.approx(expected, abs=1e-12)
    assert -math.pi <= F.wrap(yaw) < math.pi


def test_yaw_shift_wraps_across_pi():
    # A cube at world yaw 170 degrees seen from the station at -120 degrees: 290 -> -70 degrees.
    assert math.degrees(F.yaw_to_station(math.radians(170), math.radians(-120))) == pytest.approx(-70)
    y = math.radians(30)
    for theta in ANGLES:
        assert F.wrap(F.yaw_to_world(F.yaw_to_station(y, theta), theta) - y) == pytest.approx(0, abs=1e-12)


def test_wrap_arrays():
    a = F.wrap(np.array([math.pi, -3 * math.pi, 0.5]))
    assert np.allclose(a, [-math.pi, -math.pi, 0.5])


# ---------------------------------------------------------------- orientations and poses
def _quat_yaw(yaw):
    return np.array([0.0, 0.0, math.sin(yaw / 2), math.cos(yaw / 2)])


def _quat_rpy(roll, pitch, yaw):
    """Quaternion (x, y, z, w) of the ZYX Euler angles, the convention PyBullet uses."""
    cr, sr, cp, sp = math.cos(roll / 2), math.sin(roll / 2), math.cos(pitch / 2), math.sin(pitch / 2)
    cy, sy = math.cos(yaw / 2), math.sin(yaw / 2)
    return np.array([sr * cp * cy - cr * sp * sy, cr * sp * cy + sr * cp * sy,
                     cr * cp * sy - sr * sp * cy, cr * cp * cy + sr * sp * sy])


@pytest.mark.parametrize("theta", ANGLES)
def test_quaternion_turn_adds_theta_to_yaw(theta):
    # The top-down grasp orientation (roll pi) at yaw y, turned by theta, is the same grasp at yaw y + theta.
    for yaw in (-0.7, 0.0, 0.3):
        q = F.quat_to_world(_quat_rpy(math.pi, 0.0, yaw), theta)
        expected = _quat_rpy(math.pi, 0.0, yaw + theta)
        assert min(np.abs(q - expected).max(), np.abs(q + expected).max()) < 1e-12   # q and -q: same rotation


@pytest.mark.parametrize("theta", ANGLES)
def test_quaternion_round_trip_and_unit_norm(theta):
    rng = np.random.default_rng(1)
    for _ in range(100):
        q = rng.normal(size=4)
        q /= np.linalg.norm(q)
        w = F.quat_to_world(q, theta)
        assert abs(np.linalg.norm(w) - 1.0) < 1e-12
        assert np.abs(F.quat_to_station(w, theta) - q).max() < 1e-12


def test_quaternion_identity_at_zero_is_bit_exact():
    q = np.array([0.1, -0.2, 0.3, 0.9])
    q /= np.linalg.norm(q)
    assert F.quat_to_station(q, 0.0).tobytes() == q.tobytes()


@pytest.mark.parametrize("theta", ANGLES)
def test_transform_to_station_matches_points(theta):
    rng = np.random.default_rng(2)
    yaw = 0.4
    R = np.array([[math.cos(yaw), -math.sin(yaw), 0], [math.sin(yaw), math.cos(yaw), 0], [0, 0, 1.0]])
    T = np.eye(4)
    T[:3, :3], T[:3, 3] = R, rng.uniform(-1, 1, 3)
    Ts = F.transform_to_station(T, theta)
    pts = rng.uniform(-1, 1, size=(50, 3))                       # points in the posed frame
    world = (T[:3, :3] @ pts.T).T + T[:3, 3]
    station = (Ts[:3, :3] @ pts.T).T + Ts[:3, 3]
    assert np.abs(station - F.to_station(world, theta)).max() < 1e-12
    assert np.abs(Ts[:3, :3] @ Ts[:3, :3].T - np.eye(3)).max() < 1e-12
    assert np.array_equal(Ts[3], [0, 0, 0, 1])


def test_transform_identity_at_zero_and_bad_shape():
    T = np.eye(4)
    T[:3, 3] = [0.525, 0.0, 0.75]
    assert F.transform_to_station(T, 0.0).tobytes() == T.tobytes()
    with pytest.raises(ValueError):
        F.transform_to_station(np.eye(3), 0.1)
