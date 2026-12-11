"""Phase 3: the station world (drop zones), the masked station cameras and the four-camera search (FIND)."""

import math

import numpy as np
import pybullet as p
import pytest

from pickplace.config import load_config
from pickplace.perception import world_to_pixel
from pickplace.sim import Scene
from pickplace_abcd.adapters import FramedScene
from pickplace_abcd.cameras import FindResult, StationCameras
from pickplace_abcd.env import StationPickPlaceEnv
from pickplace_abcd.frames import to_world
from pickplace_abcd.stations import load_layout, neighbour_masks
from pickplace_abcd.world import draw_stations, drop_zone


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def layout():
    return load_layout()


@pytest.fixture(scope="module")
def world(cfg, layout):
    scene = Scene(cfg, coupled_fingers=True)
    framed = {s.name: FramedScene(scene, s.theta, decorate=lambda sc: draw_stations(sc, layout))
              for s in layout.stations}
    yield scene, framed, StationCameras(layout, cfg, scene.client)
    scene.close()


def _box_centre(layout) -> np.ndarray:
    return np.array([np.mean(layout.frame.object_x), np.mean(layout.frame.object_y)])


# ---------------------------------------------------------------- the station world
def test_zone_bodies_are_visual_only(cfg, layout):
    with Scene(cfg, coupled_fingers=True) as scene:
        ids = draw_stations(scene, layout)
        assert len(ids) == len(layout.stations)
        for body in ids:
            assert p.getCollisionShapeData(body, -1, physicsClientId=scene.client) == ()
            assert p.getDynamicsInfo(body, -1, physicsClientId=scene.client)[0] == 0.0


def test_drop_zone_is_the_same_square_at_every_station(layout):
    zones = [drop_zone(layout, s) for s in layout.stations]
    for z in zones[1:]:
        np.testing.assert_array_equal(z.center, zones[0].center)
        np.testing.assert_array_equal(z.size, zones[0].size)
    assert len({z.rgba for z in zones}) == len(zones)                 # one colour per station


def test_station_world_leaves_the_physics_bit_identical(cfg):
    """The drawn zones add bodies but no collision: the same actions give bit-identical observations."""
    envs = [StationPickPlaceEnv(cfg, station="STATION_A", obs_source="ground_truth", station_world=w)
            for w in (True, False)]
    try:
        obs = [e.reset(seed=10000)[0] for e in envs]
        np.testing.assert_array_equal(*obs)
        assert envs[0].scene.robot_id == envs[1].scene.robot_id and envs[0].scene.object_id == envs[1].scene.object_id
        rng = np.random.default_rng(10000)
        for _ in range(40):
            action = rng.uniform(-1, 1, size=4).astype(np.float32)
            obs = [e.step(action)[0] for e in envs]
            np.testing.assert_array_equal(*obs)
    finally:
        for e in envs:
            e.close()


# ---------------------------------------------------------------- masks
@pytest.mark.parametrize("name", ["STATION_A", "STATION_B", "STATION_C", "STATION_D"])
def test_mask_blacks_out_neighbours_and_never_the_own_box(world, cfg, layout, name):
    scene, framed, cams = world
    framed[name].reset()
    cam = cams.camera(name)
    station = layout.station(name)
    if not neighbour_masks(layout, station, cfg):
        assert cam.mask is None
        return
    assert cam.mask.any()
    assert not cam.capture().rgb[cam.mask].any()                       # masked pixels are black
    # The own box grown by the cube's reach, floor to cube top, must stay visible (polygon corners and edges).
    reach = cfg.object.size * math.sqrt(2) / 2
    (x0, x1), (y0, y1) = layout.frame.object_x, layout.frame.object_y
    K = cam.intrinsics
    for t in np.linspace(0, 1, 21):
        for xy in ([x0 - reach + t * (x1 - x0 + 2 * reach), y0 - reach], [x0 - reach + t * (x1 - x0 + 2 * reach), y1 + reach],
                   [x0 - reach, y0 - reach + t * (y1 - y0 + 2 * reach)], [x1 + reach, y0 - reach + t * (y1 - y0 + 2 * reach)]):
            for z in (0.0, cfg.object.size):
                px = world_to_pixel(np.r_[xy, z], K, cam.T_world_cam)
                if px is None:
                    continue
                u, v = int(px[0]), int(px[1])
                if 0 <= v < K.height and 0 <= u < K.width:
                    assert not cam.mask[v, u], (name, xy, z)


# ---------------------------------------------------------------- FIND
@pytest.mark.parametrize("name", ["STATION_A", "STATION_B", "STATION_C", "STATION_D"])
def test_find_names_the_station_holding_the_block(world, cfg, layout, name):
    scene, framed, cams = world
    fs = framed[layout.names[(layout.names.index(name) + 1) % 4]]         # the arm faces another station
    fs.reset()
    centre = _box_centre(layout)
    framed[name].place_object(centre, 0.3)
    scene.step(10)
    found = cams.find()
    assert found.station == name and found.problem is None, found.seen_at
    np.testing.assert_allclose(found.detection.position[:2], framed[name].object_state().position[:2], atol=0.005)


def test_find_reports_an_empty_world(world, layout):
    scene, framed, cams = world
    framed[layout.names[0]].reset()
    scene.place_object(np.array([3.0, 3.0]), 0.0)                    # world frame, outside every camera's view
    found = cams.find()
    assert found.station is None and found.detection is None
    assert found.problem == "no block at any station"


def test_find_result_names_no_station_when_two_cameras_see_a_block():
    hit = object()
    r = FindResult({"STATION_A": hit, "STATION_B": None, "STATION_C": hit, "STATION_D": None})
    assert r.station is None and r.detection is None
    assert r.problem == "block seen at 2 stations: STATION_A, STATION_C"
    one = FindResult({"STATION_A": None, "STATION_B": hit})
    assert one.station == "STATION_B" and one.detection is hit and one.problem is None


# ---------------------------------------------------------------- env wiring
def test_set_station_masks_the_env_camera_and_draws_its_zone(cfg, layout):
    env = StationPickPlaceEnv(cfg, station="STATION_B", obs_source="ground_truth")
    try:
        st = layout.station("STATION_B")
        assert len(env.camera.masks) == len(neighbour_masks(layout, st, cfg))
        assert set(env.scene.zones) == {"STATION_B"}
        env.set_station("FRONT")
        assert env.camera.mask is None and env.scene.zones == {}
    finally:
        env.close()


def test_drop_zone_lands_at_the_station_in_the_world(layout):
    """The zone's world position is its station-frame position turned by the station's angle."""
    for s in layout.stations:
        z = drop_zone(layout, s)
        turned = complex(*to_world(z.center, s.theta)) / complex(*z.center)
        assert math.isclose(abs(turned), 1.0, abs_tol=1e-12)
        assert math.isclose(math.remainder(np.angle(turned) - s.theta, 2 * math.pi), 0.0, abs_tol=1e-12)
