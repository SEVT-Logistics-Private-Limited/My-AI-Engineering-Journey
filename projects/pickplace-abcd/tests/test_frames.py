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
