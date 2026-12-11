import copy
import math

import numpy as np
import pytest
import yaml

from pickplace.config import load_config
from pickplace_abcd import stations as S


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture()
def data():
    with S.DEFAULT_LAYOUT_PATH.open() as fh:
        return yaml.safe_load(fh)


def _problems(data, cfg):
    return S.validate(S.layout_from_dict(data), cfg)


def _set(data, station, **fields):
    d = copy.deepcopy(data)
    for s in d["stations"]:
        if s["name"] == station:
            s.update(fields)
    return d


def test_the_chosen_layout_is_valid(cfg):
    layout = S.check(S.load_layout(), cfg)
    assert layout.names == ["STATION_A", "STATION_B", "STATION_C", "STATION_D"]
    assert layout.station("STATION_B").angle_deg == 130 and layout.station("STATION_C").angle_deg == -130


# ---- five (and more) deliberately bad layouts, each refused for its own reason
def test_overlapping_boxes_are_refused(data, cfg):
    problems = _problems(_set(data, "STATION_D", angle_deg=20), cfg)
    assert any("STATION_A and STATION_D: boxes" in p for p in problems)


def test_a_station_too_far_back_is_refused(data, cfg):
    problems = _problems(_set(data, "STATION_B", angle_deg=135), cfg)
    assert any("STATION_B: angle 135" in p and "joint-1 limit" in p for p in problems)


def test_a_red_zone_is_refused(data, cfg):
    problems = _problems(_set(data, "STATION_A", rgba=[0.85, 0.12, 0.10, 1.0]), cfg)
    assert any("STATION_A: zone colour" in p for p in problems)


def test_a_drop_zone_outside_the_box_minus_the_tolerance_is_refused(data, cfg):
    d = copy.deepcopy(data)
    d["station_frame"]["drop_zone"]["center"] = [0.60, 0.0]       # 0.60 + 0.05 > 0.65 - 0.03
    assert any("drop zone" in p for p in _problems(d, cfg))


def test_a_camera_seeing_another_box_is_refused_without_masks(data, cfg):
    d = copy.deepcopy(data)
    d["mask_neighbours"] = False
    problems = _problems(d, cfg)
    assert "STATION_A's camera can see STATION_B's box (mask_neighbours is off)" in problems
    assert "STATION_D's camera can see STATION_C's box (mask_neighbours is off)" in problems
    assert not any("STATION_A's camera can see STATION_D" in p for p in problems)     # 90 deg apart: clear


def test_the_fully_learned_controller_is_refused_at_a_back_station(data, cfg):
    d = copy.deepcopy(data)
    d["learned_stations"] = ["STATION_A", "STATION_B"]
    problems = _problems(d, cfg)
    assert any("learned_stations: STATION_B" in p for p in problems)
    assert not any("learned_stations: STATION_A" in p for p in problems)


def test_duplicate_and_malformed_names_are_refused(data, cfg):
    d = _set(data, "STATION_D", name="STATION_A")
    assert any("unique" in p for p in _problems(d, cfg))
    d = _set(data, "STATION_D", name="KITCHEN")
    assert any("KITCHEN" in p for p in _problems(d, cfg))


def test_a_mask_over_the_own_box_is_refused(data, cfg):
    # Stations 60 deg apart: the boxes' gap is too small and the masks reach into the own box.
    problems = _problems(_set(data, "STATION_D", angle_deg=-15), cfg)
    assert any("neighbour mask would hide part of its own box" in p for p in problems)


def test_check_lists_every_problem(data, cfg):
    d = _set(_set(data, "STATION_A", rgba=[0.9, 0.1, 0.1, 1.0]), "STATION_B", angle_deg=150)
    with pytest.raises(S.LayoutError) as exc:
        S.check(S.layout_from_dict(d), cfg)
    assert "STATION_A: zone colour" in str(exc.value) and "STATION_B: angle 150" in str(exc.value)


def test_malformed_yaml_is_a_layout_error(data):
    d = copy.deepcopy(data)
    del d["limits"]
    with pytest.raises(S.LayoutError):
        S.layout_from_dict(d)


# ---- geometry
def test_polygon_distance():
    sq = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], float)
    assert S.polygon_distance(sq, sq + [2.0, 0]) == pytest.approx(1.0)
    assert S.polygon_distance(sq, sq + [0.5, 0.5]) == 0.0
    assert S.polygon_distance(sq, sq + [2.0, 2.0]) == pytest.approx(math.sqrt(2))


def test_camera_footprint_matches_the_live_camera(cfg):
    fp = S.camera_footprint(cfg)
    half_x = cfg.camera.eye[2] * math.tan(math.radians(cfg.camera.fov_deg / 2))
    half_y = half_x * cfg.camera.width / cfg.camera.height
    assert np.allclose(np.sort(fp[:, 0]), [0.525 - half_x] * 2 + [0.525 + half_x] * 2)
    assert np.allclose(np.sort(fp[:, 1]), [-half_y] * 2 + [half_y] * 2)


def test_masks_are_slivers_at_the_image_edge(cfg):
    layout = S.load_layout()
    fp = S.camera_footprint(cfg)
    for st in layout.stations:
        masks = S.neighbour_masks(layout, st, cfg)
        assert len(masks) == 1                           # only the 85-degree neighbour reaches into view
        assert np.all(np.abs(masks[0][:, 1]) >= 0.35)   # the box's far edge, at the image's side edge
        assert S.polygon_distance(layout.frame.box(), masks[0]) > 0.1
    assert fp.shape == (4, 2)
