import inspect
import math

import numpy as np
import pybullet as p
import pytest

from pickplace.camera import RGBDCamera
from pickplace.config import load_config
from pickplace.env_place import PickPlaceEnv
from pickplace.kinematics import PandaController, top_down_orientation
from pickplace.sim import ARM_JOINTS, Scene
from pickplace_abcd import frames as F
from pickplace_abcd.adapters import FramedCamera, FramedScene, turned_camera_config
from pickplace_abcd.controller import StationController
from pickplace_abcd.env import FRONT, StationPickPlaceEnv
from pickplace_abcd.stations import load_layout

THETA_B = math.radians(130)


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture()
def scene(cfg):
    s = Scene(cfg, coupled_fingers=True)
    yield s
    s.close()


def _public(cls_or_obj):
    return {n for n in dir(cls_or_obj) if not n.startswith("_")}


# ------------------------------------------------------------- boundary classification
def test_every_live_scene_member_is_classified(scene):
    """A member added to the live Scene must be classified (converted or frame-invariant) before it is used."""
    unclassified = _public(scene) - FramedScene.FRAME_INVARIANT - FramedScene.CONVERTED
    assert not unclassified, f"classify these live Scene members in FramedScene: {sorted(unclassified)}"


def test_every_live_controller_method_is_classified():
    live = {n for n, _ in inspect.getmembers(PandaController, inspect.isfunction) if not n.startswith("_")}
    unclassified = live - StationController.FRAME_INVARIANT - StationController.CONVERTED
    assert not unclassified, f"classify these live PandaController methods: {sorted(unclassified)}"
    for name in StationController.CONVERTED:
        assert getattr(StationController, name) is not getattr(PandaController, name), name


def test_every_live_camera_member_is_provided(scene, cfg):
    live = _public(RGBDCamera(cfg.camera, scene.client))
    framed = _public(FramedCamera(cfg.camera, scene.client))
    assert live <= framed, f"FramedCamera lacks {sorted(live - framed)}"


def test_unclassified_scene_member_raises(scene):
    framed = FramedScene(scene, THETA_B)
    with pytest.raises(AttributeError, match="not known to be frame-invariant"):
        framed.__enter__  # noqa: B018 - a live member that is deliberately not passed through
    assert framed.robot_id == scene.robot_id                       # frame-invariant members pass through


def test_framed_scene_refuses_live_zones(cfg):
    with Scene(cfg, zones=True) as s:
        if s.zones:
            with pytest.raises(ValueError, match="zones=False"):
                FramedScene(s)


# ------------------------------------------------------------------------- scene
@pytest.mark.parametrize("deg", [0.0, 45.0, 130.0, -130.0, -45.0])
def test_place_and_read_back_in_the_station_frame(scene, deg):
    theta = math.radians(deg)
    framed = FramedScene(scene, theta)
    framed.place_object(np.array([0.5, 0.1]), 0.3)
    st, world = framed.object_state(), scene.object_state()
    assert np.allclose(st.position[:2], [0.5, 0.1], atol=1e-12)
    assert abs(st.yaw - 0.3) < 1e-9
    assert np.allclose(world.position[:2], F.to_world([0.5, 0.1], theta), atol=1e-12)
    assert abs(F.wrap(world.yaw - (0.3 + theta))) < 1e-9
    assert abs(framed.object_tilt() - scene.object_tilt()) == 0.0


def test_randomize_draws_like_the_live_scene(scene, cfg):
    """Same numbers in the same order as the live draw: at 0 deg bit-identical, at B the same station-frame spot."""
    live = scene.randomize_object(np.random.default_rng(7), yaw_range=cfg.rl.object_yaw_range)
    at0 = FramedScene(scene, 0.0).randomize_object(np.random.default_rng(7), yaw_range=cfg.rl.object_yaw_range)
    assert at0.position.tobytes() == live.position.tobytes() and at0.yaw == live.yaw
    at_b = FramedScene(scene, THETA_B).randomize_object(np.random.default_rng(7), yaw_range=cfg.rl.object_yaw_range)
    assert np.allclose(at_b.position, live.position, atol=1e-12)
    assert abs(at_b.yaw - live.yaw) < 1e-9


def test_velocity_turns_with_the_station(scene):
    framed = FramedScene(scene, THETA_B)
    framed.place_object(np.array([0.5, 0.0]), 0.0)
    p.resetBaseVelocity(scene.object_id, [0.3, 0.0, 0.1], [0, 0, 0], physicsClientId=scene.client)
    assert np.allclose(framed.object_velocity(), F.to_station([0.3, 0.0, 0.1], THETA_B), atol=1e-12)


def test_reset_turns_the_arm_to_face_the_station(scene, cfg):
    framed = FramedScene(scene, THETA_B)
    framed.reset()
    q = [p.getJointState(scene.robot_id, j, physicsClientId=scene.client)[0] for j in ARM_JOINTS]
    expected = list(cfg.robot.home_joints)
    expected[0] += THETA_B
    assert np.allclose(q, expected, atol=1e-12)
    framed.step(20)                                       # the turned pose is held, not dragged back to the front
    q1 = p.getJointState(scene.robot_id, ARM_JOINTS[0], physicsClientId=scene.client)[0]
    assert abs(q1 - expected[0]) < 1e-6


def test_goal_marker_lands_in_the_world_at_the_station(scene):
    framed = FramedScene(scene, THETA_B)
    body = framed.add_goal_marker(np.array([0.55, -0.05]))
    pos, _ = p.getBasePositionAndOrientation(body, physicsClientId=scene.client)
    assert np.allclose(pos[:2], F.to_world([0.55, -0.05], THETA_B), atol=1e-9)


# -------------------------------------------------------------------- controller
def test_station_ee_pose_matches_the_front(cfg):
    """After the same reset, the hand seen from station B is where the front hand is."""
    with Scene(cfg, coupled_fingers=True) as front_scene, Scene(cfg, coupled_fingers=True) as b_scene:
        front, b = FramedScene(front_scene, 0.0), FramedScene(b_scene, THETA_B)
        front.reset(), b.reset()
        cf, cb = StationController(front, 0.0), StationController(b, THETA_B)
        (pf, of), (pb, ob) = cf.ee_pose(), cb.ee_pose()
        assert np.allclose(pf, pb, atol=1e-8)
        # PyBullet's link frames carry float32-level rounding (measured 7e-8 here, about 4e-6 deg).
        assert min(np.abs(of - ob).max(), np.abs(of + ob).max()) < 1e-6


def test_move_to_reaches_a_station_frame_target(scene, cfg):
    framed = FramedScene(scene, THETA_B)
    framed.reset_robot()
    ctl = StationController(framed, THETA_B)
    target = np.array([0.55, 0.05, 0.15])
    assert ctl.move_to(target, 0.2)
    assert np.linalg.norm(ctl.ee_position() - target) < cfg.grasp.position_tolerance
    world = PandaController.ee_pose(ctl)[0]                        # the live method on the same robot: world frame
    assert np.linalg.norm(world - F.to_world(target, THETA_B)) < cfg.grasp.position_tolerance
    # The inherited ee_position goes through the override, so it reads the station frame.
    assert np.allclose(ctl.ee_position(), F.to_station(world, THETA_B), atol=1e-12)


def test_move_home_faces_the_station(scene, cfg):
    framed = FramedScene(scene, THETA_B)
    framed.reset_robot()
    ctl = StationController(framed, THETA_B)
    ctl.move_to(np.array([0.5, 0.0, 0.2]), 0.0)
    assert ctl.move_home()
    expected = np.array(cfg.robot.home_joints)
    expected[0] += THETA_B
    assert np.max(np.abs(ctl.joint_positions() - expected)) < 0.02
    assert scene.cfg.robot.home_joints == cfg.robot.home_joints     # the live config is not changed


def test_ik_rest_pose_faces_the_station(scene):
    ctl = StationController(FramedScene(scene), THETA_B)
    assert ctl._rest[0] == THETA_B
    ctl.set_theta(0.0)
    assert ctl._rest == PandaController(scene)._rest


def test_station_ik_is_the_front_solution_turned(scene, cfg):
    """E-IK in miniature (the gate script runs 1,000 targets per station)."""
    from pickplace_abcd.equivalence import ik_equivalence

    for r in ik_equivalence([45.0, 130.0, -130.0, -45.0], 25, 10000, cfg):
        assert r.passed, r


def test_live_ik_ignores_the_rest_pose_canary(scene, cfg):
    """Canary: today PyBullet ignores the live controller's rest pose (7 values for a 9-joint robot), so the IK at
    a station equals the front solution turned with or without StationController's rest-pose override. If this
    starts failing, the live solver honours rest poses and the override (and E-IK) become essential."""
    live = PandaController(scene)
    pos, orn = np.array([0.5, 0.1, 0.15]), top_down_orientation(0.3)
    sols = []
    for rest0 in (0.0, 1.0):
        for j, v in zip(ARM_JOINTS, cfg.robot.home_joints):
            p.resetJointState(scene.robot_id, j, v, physicsClientId=scene.client)
        live._rest[0] = rest0
        sols.append(live.solve_ik(pos, orn, 0.3))
    assert np.array_equal(sols[0], sols[1])


# ------------------------------------------------------------------------ camera
def test_camera_sees_the_station_as_the_live_camera_sees_the_front(scene, cfg):
    live = RGBDCamera(cfg.camera, scene.client)
    at0 = FramedCamera(cfg.camera, scene.client, 0.0)
    assert at0.T_world_cam.tobytes() == live.T_world_cam.tobytes()
    at_b = FramedCamera(cfg.camera, scene.client, THETA_B)
    assert np.allclose(at_b.T_world_cam, live.T_world_cam, atol=1e-12)       # station frame: the front pose
    true_eye = at_b.true_T_world_cam[:3, 3]
    assert np.allclose(true_eye, F.to_world(cfg.camera.eye, THETA_B), atol=1e-12)
    assert at_b.intrinsics == live.intrinsics


def test_turned_camera_config_turns_eye_target_and_up(cfg):
    turned = turned_camera_config(cfg.camera, THETA_B)
    for field in ("eye", "target", "up"):
        assert np.allclose(getattr(turned, field), F.to_world(getattr(cfg.camera, field), THETA_B), atol=1e-12)
    assert turned.fov_deg == cfg.camera.fov_deg and turned.width == cfg.camera.width


def test_camera_set_theta_follows_the_station(scene, cfg):
    cam = FramedCamera(cfg.camera, scene.client, 0.0)
    cam.set_theta(THETA_B)
    assert np.allclose(cam.true_T_world_cam[:3, 3], F.to_world(cfg.camera.eye, THETA_B), atol=1e-12)


# --------------------------------------------------------------------------- env
@pytest.fixture(scope="module")
def envs(cfg):
    live = PickPlaceEnv(cfg, obs_source="ground_truth")
    st = StationPickPlaceEnv(cfg, obs_source="ground_truth", station_world=False)
    yield live, st
    live.close(), st.close()


def test_front_station_env_is_bit_identical_to_live(envs):
    live, st = envs
    st.set_station(FRONT)
    rng = np.random.default_rng(3)
    for seed in (10000, 10001):
        a, _ = live.reset(seed=seed)
        b, _ = st.reset(seed=seed)
        assert a.tobytes() == b.tobytes()
        for _ in range(30):
            act = rng.uniform(-1, 1, 4).astype(np.float32)
            ra, rb = live.step(act), st.step(act)
            assert ra[0].tobytes() == rb[0].tobytes() and ra[1] == rb[1] and ra[2:4] == rb[2:4]


@pytest.mark.parametrize("name", ["STATION_A", "STATION_B", "STATION_C", "STATION_D"])
def test_station_env_spawns_in_its_own_box(envs, name):
    live, st = envs
    st.set_station(name)
    obs, info = st.reset(seed=10002)
    front, _ = live.reset(seed=10002)
    assert np.allclose(obs[4:7], front[4:7], atol=1e-5)               # the cube, in the station frame
    assert np.allclose(info["goal"], live._goal)                       # same goal, station frame
    world = st.scene.world.object_state().position
    assert np.allclose(world[:2], F.to_world(obs[4:6].astype(float), st.theta), atol=1e-5)
    st.set_station(FRONT)


def test_station_names_and_limits(envs):
    _, st = envs
    assert st.stations == (FRONT, *load_layout().names)
    with pytest.raises(ValueError, match="unknown station"):
        st.set_station("STATION_Z")
    with pytest.raises(ValueError, match="outside"):
        st.set_theta(math.radians(150))
    with pytest.raises(ValueError, match="outside"):
        st.set_theta(float("nan"))
    assert st.station == FRONT and st.theta == 0.0                     # a refused change leaves the station as it was


def test_station_env_refuses_zones_and_gui(cfg):
    with pytest.raises(ValueError, match="zones"):
        StationPickPlaceEnv(cfg, zones=True)
    with pytest.raises(ValueError, match="gui"):
        StationPickPlaceEnv(cfg, gui=True)
