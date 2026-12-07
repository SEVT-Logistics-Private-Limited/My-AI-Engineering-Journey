"""Named zones (Plan B, B1): config rules, geometry, the scene, the zone success rule, perception."""

import numpy as np
import pybullet as p
import pytest
import yaml

from pickplace.camera import RGBDCamera
from pickplace.config import DEFAULT_CONFIG_PATH, ConfigError, load_config
from pickplace.env_place import PickPlaceEnv
from pickplace.perception import ColorObjectDetector
from pickplace.sim import Scene
from pickplace.task import PlaceOutcome, PlacementState, evaluate_placement, spawn_region
from pickplace.teleop import scene_description
from pickplace.zones import Zone, zones_from_config

NAMES = ["GREEN_ZONE", "BLUE_ZONE", "PURPLE_ZONE"]


def write(tmp_path, mutate):
    data = yaml.safe_load(DEFAULT_CONFIG_PATH.read_text())
    mutate(data)
    path = tmp_path / "cfg.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


# ------------------------------------------------------------------- config
def test_default_scene_has_three_named_zones(cfg):
    assert [z.name for z in cfg.scene.zones] == NAMES
    assert cfg.scene.objects == ["RED_BLOCK"]
    assert set(zones_from_config(cfg)) == set(NAMES)


@pytest.mark.parametrize("mutate, message", [
    (lambda d: d["scene"]["zones"][1].update(name="GREEN_ZONE"), "unique"),
    (lambda d: d["scene"]["zones"][0].update(name="green zone"), "UPPER_CASE"),
    (lambda d: d["scene"]["zones"][0].update(name="RED_BLOCK"), "differ from every object"),
    (lambda d: d["scene"]["zones"][0].update(center=[0.30, 0.0]), "inside the region the place skill"),
    (lambda d: d["scene"]["zones"][0].update(center=[0.47, 0.19]), "inside the region the place skill"),
    (lambda d: d["scene"]["zones"][0].update(size=[0.04, 0.04]), "twice place.goal_tolerance"),
    (lambda d: d["scene"]["zones"][0].update(size=[0.30, 0.10]), "spawn region"),
    (lambda d: d["scene"]["zones"][0].update(color=[0.9, 0.1, 0.1, 1.0]), "red-ish"),
    (lambda d: d["scene"]["zones"][0].update(color=[0.9, 0.3, 0.5, 1.0]), "red-ish"),     # pink: still near red
    (lambda d: d["scene"]["zones"][1].update(center=[0.47, -0.05]), "overlap"),
    (lambda d: d["scene"]["zones"][0].update(color=[1.0, 0.5]), "color is"),
    (lambda d: d["planning"].update(slow_after_s=9.0), "slow_after_s"),
    (lambda d: d["planning"].update(keep_warm_s=-1.0), "keep_warm_s"),
])
def test_bad_zone_configs_are_rejected(tmp_path, mutate, message):
    with pytest.raises(ConfigError, match=message):
        load_config(write(tmp_path, mutate))


def test_zones_are_optional_and_must_be_a_list(tmp_path):
    assert load_config(write(tmp_path, lambda d: d["scene"].update(zones=[]))).scene.zones == []
    with pytest.raises(ConfigError, match="expected a list"):
        load_config(write(tmp_path, lambda d: d["scene"].update(zones={"a": 1})))


def test_every_zone_is_inside_the_region_the_place_skill_was_trained_on(cfg):
    ws, tol = cfg.workspace, cfg.place.goal_tolerance
    for z in zones_from_config(cfg).values():
        assert np.all(z.center >= [ws.object_x[0] + tol, ws.object_y[0] + tol])
        assert np.all(z.center <= [ws.object_x[1] - tol, ws.object_y[1] - tol])


# ----------------------------------------------------------------- geometry
def test_zone_contains_its_square_edges_included():
    z = Zone("Z", np.array([0.5, 0.0]), np.array([0.10, 0.10]), (0, 1, 0, 1))
    assert z.contains([0.5, 0.0]) and z.contains([0.55, 0.05]) and z.contains([0.45, -0.05, 0.3])
    assert not z.contains([0.5501, 0.0]) and not z.contains([0.5, -0.0501])
    assert z.distance([0.5, 0.1]) == pytest.approx(0.1)
    assert z.describe()["center"] == [0.5, 0.0]


# -------------------------------------------------------------------- scene
def test_scene_without_zones_is_unchanged(cfg):
    with Scene(cfg) as scene:
        assert scene.zones == {} and p.getNumBodies(physicsClientId=scene.client) == 3


def test_scene_draws_zones_as_visual_only_patches(cfg):
    with Scene(cfg, zones=True) as scene:
        assert p.getNumBodies(physicsClientId=scene.client) == 3 + len(NAMES)
        # Same body ids for the plane, robot and cube as without zones: controllers cache them.
        assert (scene.plane_id, scene.robot_id, scene.object_id) == (0, 1, 2)
        for body in range(3, 3 + len(NAMES)):
            assert p.getCollisionShapeData(body, -1, physicsClientId=scene.client) == ()
            assert p.getVisualShapeData(body, physicsClientId=scene.client)[0][3][2] == pytest.approx(0.001)
        scene.reset()                                    # a rebuild draws them again, once
        assert p.getNumBodies(physicsClientId=scene.client) == 3 + len(NAMES)


def test_cube_and_arm_pass_through_a_zone(cfg):
    with Scene(cfg, zones=True) as scene:
        z = scene.zones["GREEN_ZONE"]
        scene.place_object(z.center, 0.0)
        scene.step(60)
        assert scene.object_state().position[2] == pytest.approx(cfg.object.size / 2, abs=1e-3)   # rests on the floor
        assert np.linalg.norm(scene.object_velocity()) < 1e-3


def test_perception_is_as_accurate_with_zones_on_the_floor(cfg):
    """Regression check (B1): the camera finds the cube just as accurately, anywhere, including on a zone."""
    errors = {}
    for zones in (False, True):
        with Scene(cfg, zones=zones) as scene:
            cam, det = RGBDCamera(cfg.camera, scene.client), ColorObjectDetector(cfg.perception)
            rng = np.random.default_rng(7)
            spots = [scene.zones[n].center for n in NAMES] if zones else [np.array(c) for c in
                     [(0.47, -0.12), (0.47, 0.12), (0.58, 0.0)]]
            spots += [np.array([rng.uniform(*cfg.workspace.object_x), rng.uniform(*cfg.workspace.object_y)])
                      for _ in range(12)]
            errs = []
            for xy in spots:
                scene.place_object(xy, 0.3)
                scene.step(30)
                f = cam.capture()
                d = det.detect(f.rgb, f.depth, cam.intrinsics, cam.T_world_cam)
                assert d is not None, f"cube not found at {xy}"
                errs.append(np.linalg.norm(d.position - (scene.object_state().position + [0, 0, cfg.object.size / 2])))
            errors[zones] = np.array(errs)
    assert errors[True].max() < 0.005
    np.testing.assert_allclose(errors[True], errors[False], atol=1e-4)      # the zones change nothing


def test_the_detector_ignores_an_empty_scene_full_of_zones(cfg):
    with Scene(cfg, zones=True) as scene:
        scene.place_object(np.array([5.0, 5.0]), 0.0)
        cam = RGBDCamera(cfg.camera, scene.client)
        f = cam.capture()
        assert ColorObjectDetector(cfg.perception).detect(f.rgb, f.depth, cam.intrinsics, cam.T_world_cam) is None


def test_the_browser_is_told_about_the_zones(cfg):
    desc = scene_description(cfg, "place")
    assert [z["name"] for z in desc["zones"]] == NAMES
    assert all(len(z["rgba"]) == 4 and len(z["center"]) == 2 for z in desc["zones"])
    assert scene_description(cfg, "lift")["zones"] == []


# ------------------------------------------------------------ the success rule
def state(**kw) -> PlacementState:
    base = dict(was_lifted=True, release_height=0.005, steps_without_contact=5,
                object_position=np.array([0.47, -0.12, 0.02]), speed=0.0, tilt=0.0,
                pick_xy=np.array([0.47, -0.10]), goal_xy=np.array([0.47, -0.12]))
    return PlacementState(**{**base, **kw})


def test_zone_rule_accepts_inside_the_zone_even_when_the_cube_barely_moved(cfg):
    zone = zones_from_config(cfg)["GREEN_ZONE"]
    region = spawn_region(cfg)
    assert evaluate_placement(state(), cfg.place, region) is PlaceOutcome.TOO_CLOSE       # the usual rule
    assert evaluate_placement(state(), cfg.place, region, zone) is PlaceOutcome.SUCCESS


def test_zone_rule_is_about_the_square_not_the_goal_tolerance(cfg):
    zone, region = zones_from_config(cfg)["GREEN_ZONE"], spawn_region(cfg)
    edge = state(object_position=np.array([0.47 + 0.045, -0.12 - 0.045, 0.02]))          # 6.4 cm off centre, inside
    assert evaluate_placement(edge, cfg.place, region, zone) is PlaceOutcome.SUCCESS
    out = state(object_position=np.array([0.47 + 0.06, -0.12, 0.02]))
    assert evaluate_placement(out, cfg.place, region, zone) is PlaceOutcome.MISSED_GOAL


@pytest.mark.parametrize("kw, outcome", [
    (dict(was_lifted=False), PlaceOutcome.NOT_LIFTED),
    (dict(release_height=None, steps_without_contact=0), PlaceOutcome.NOT_RELEASED),
    (dict(release_height=0.09), PlaceOutcome.RELEASED_TOO_HIGH),
    (dict(speed=0.5), PlaceOutcome.NOT_AT_REST),
    (dict(tilt=0.7), PlaceOutcome.TOPPLED),
])
def test_zone_rule_keeps_every_other_condition(cfg, kw, outcome):
    zone = zones_from_config(cfg)["GREEN_ZONE"]
    assert evaluate_placement(state(**kw), cfg.place, spawn_region(cfg), zone) is outcome


# ------------------------------------------------------------- the place env
@pytest.fixture(scope="module")
def env(cfg):
    e = PickPlaceEnv(cfg, obs_source="ground_truth", zones=True)
    yield e
    e.close()


@pytest.mark.parametrize("name", NAMES)
def test_target_zone_reset_sets_the_goal_and_keeps_the_cube_away(env, cfg, name):
    for seed in range(5):
        obs, info = env.reset(seed=seed, options={"target_zone": name})
        zone = env.target_zone
        assert zone.name == name == info["zone"]
        np.testing.assert_allclose(info["goal"][:2], zone.center)
        np.testing.assert_allclose(obs[10:13], [*zone.center, cfg.object.size / 2], atol=1e-6)   # what the policy sees
        assert zone.distance(info["object_position"]) >= cfg.place.min_distance + cfg.place.goal_tolerance - 1e-9
        assert info["outcome"] == "not_lifted"


def test_a_plain_reset_is_unchanged_and_drops_the_zone(env):
    env.reset(seed=1, options={"target_zone": "BLUE_ZONE"})
    _, info = env.reset(seed=1)
    assert env.target_zone is None and info["zone"] is None
    with PickPlaceEnv(env.cfg, obs_source="ground_truth") as plain:        # same seed, no zones drawn: same goal
        _, ref = plain.reset(seed=1)
    np.testing.assert_allclose(info["goal"], ref["goal"])
    np.testing.assert_allclose(info["object_position"], ref["object_position"])


def test_unknown_zone_and_non_scratch_starts_are_refused(env, cfg):
    with pytest.raises(ValueError, match="unknown zone"):
        env.reset(seed=0, options={"target_zone": "RED_ZONE"})
    with PickPlaceEnv(cfg, obs_source="ground_truth") as plain:
        with pytest.raises(ValueError, match="unknown zone"):                 # zones=False: nothing to target
            plain.reset(seed=0, options={"target_zone": "GREEN_ZONE"})
    with PickPlaceEnv(cfg, obs_source="ground_truth", start="in_hand", zones=True) as training:
        with pytest.raises(ValueError, match="scratch"):
            training.reset(seed=0, options={"target_zone": "GREEN_ZONE"})


def test_the_scripted_baseline_placing_in_the_zone_succeeds_under_the_zone_rule(env, cfg):
    """Ground truth check of the whole zone episode, without any learned policy."""
    from pickplace.pipeline import PickPipeline

    env.reset(seed=4, options={"target_zone": "PURPLE_ZONE"})
    pick = PickPipeline(env.scene, env.camera, controller=env.controller).pick()
    assert pick.success
    env._update_task_state()                       # the env latches "lifted" while it is being stepped
    assert env._lifted
    zone = env.target_zone
    hover = cfg.place.hover_height
    env.controller.move_linear(np.r_[zone.center, hover])
    env.controller.move_linear(np.r_[zone.center, cfg.object.size / 2 + cfg.place.place_z_offset])
    env.controller.set_gripper(closed=False)
    env._target = env.controller.ee_position()
    env._gripper_closed = False
    outcome = None
    for _ in range(40):
        env.scene.step(cfg.sim.control_substeps)
        _, _, terminated, _, info = env.step(np.array([0, 0, 0, -1.0]))
        outcome = info["outcome"]
        if info["is_success"]:
            break
    assert outcome == "success", outcome
