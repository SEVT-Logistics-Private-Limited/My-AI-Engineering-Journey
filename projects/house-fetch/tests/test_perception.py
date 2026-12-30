"""R3: colours, position and rotation from one wrist picture; three looks that must agree; never a false find."""

import math

import mujoco
import numpy as np
import pytest

from house_fetch import find, gates, perception
from house_fetch.arm import TUCK
from house_fetch.failures import Stop
from house_fetch.house import BLOCK_RGB, FETCH_ROOMS, FLOOR_PICK
from house_fetch.perception import Seen, agree, classify_rgb
from house_fetch.robot import run
from house_fetch.world import FLOOR_RGB, WALL_RGB


def test_colour_rule_in_light_and_shade(house):
    for block, rgb in BLOCK_RGB.items():
        for light in (0.35, 0.6, 1.0):
            assert classify_rgb(tuple(light * c for c in rgb)) == block
    for rgb in (WALL_RGB, FLOOR_RGB, (0, 0, 0), (1, 1, 1), (0.05, 0.05, 0.06), *[f["colour"] for f in house.furniture.values()]):
        assert classify_rgb(tuple(rgb)) is None


def test_one_wrist_picture(kit):
    p = kit.camera.take()
    assert p.rgb.shape == (240, 320, 3) and p.depth.shape == (240, 320)
    assert 0.02 < p.depth.min() < 1.0 and p.rgb.std() > 5


@pytest.mark.parametrize("name", ["kitchen_low_table", "bedside_1", "study_table", "counter_south", "bed_1", FLOOR_PICK])
def test_find_is_right_within_a_millimetre(name):
    for seed in (10200, 10201, 10202):
        r = gates.look(seed, surface=name)
        assert r.ok and r.numbers["error mm"] < 1.0 and r.numbers["turn deg"] < 2.0, r


@pytest.mark.parametrize("room", FETCH_ROOMS)
def test_the_camera_above_sees_a_block_at_every_place(bench, kit, room):
    """One picture, before the robot sets off. Also while the robot stands in front of the block, its arm folded (H57)."""
    h, w = kit.house, kit.world
    for i, (name, x, y) in enumerate(gates.spots(h, room)):
        s, p = h.surfaces[name], next(p for p in w.placements if p.room == room)
        gates.put_block(bench, p.block, x, y, s.height, 0.35 * i)
        w.set_robot((*s.stop(find.in_front_of(h, s, find.to_robot(s, x, y)[1]).slide), s.heading), TUCK)
        mujoco.mj_forward(w.model, w.data)
        there = find.from_above(kit, room, h.fetch_surfaces(room))
        assert [(t.name, seen.block) for t, seen in there] == [(name, p.block)], (x, y)
        assert math.hypot(there[0][1].x - x, there[0][1].y - y) < 0.005


def test_an_empty_room_is_empty_from_above(bench, kit):
    bench.reset(10212, empty=FETCH_ROOMS)
    assert not any(find.from_above(kit, r, kit.house.fetch_surfaces(r)) for r in FETCH_ROOMS)


def test_an_empty_surface_is_empty():
    for seed in (10210, 10211, 10212):
        r = gates.look_empty(seed, surfaces=("kitchen_low_table", "bed_1", "counter_south"))
        assert r.ok, r


def test_looks_cover_every_allowed_spot(kit):
    for s in list(kit.house.surfaces.values())[1:]:
        near, far, half = find.footprint(s)
        views = find.looks(kit, s)
        left = [find.to_robot(s, x, y)[1] for x in s.spawn[::2] for y in s.spawn[1::2]]
        for want in np.linspace(min(left), max(left), 50):
            assert any(abs(want - v.slide - v.left) <= half - find.MARGIN_M + 1e-9 for v in views), (s.name, want)
        assert far - near > s.spawn[3] - s.spawn[1]


def seen(x=1.0, y=2.0, yaw=0.0, block="RED_BLOCK", whole=True):
    return Seen(block, x, y, 0.54, yaw, whole, 500)


def test_three_looks_must_agree():
    assert agree([seen(), seen(1.001), seen(yaw=0.01)]).x == 1.0
    q = agree([seen(yaw=math.radians(44.5)), seen(yaw=math.radians(-44.8)), seen(yaw=math.radians(44.9))])
    assert abs(abs(math.degrees(q.yaw)) - 45) < 0.6                 # -45 and 45 are the same for a cube
    assert agree([seen(), seen(1.02), seen()]) is None
    assert agree([seen(), seen(yaw=0.3), seen()]) is None
    assert agree([seen(), seen(block="BLUE_BLOCK"), seen()]) is None
    assert agree([seen(), seen(whole=False), seen()]) is None


def test_looks_that_never_agree_stop_with_perception(kit, monkeypatch):
    s = kit.house.surfaces["kitchen_low_table"]
    b = gates.bench()
    gates.at_surface(b, 10220, s.name)
    real, n = perception.detect, [0]

    def wobble(picture, height):
        n[0] += 1
        return [Seen(x.block, x.x + 0.01 * (n[0] % 3), x.y, x.top, x.yaw, x.whole, x.pixels) for x in real(picture, height)]
    monkeypatch.setattr(find, "detect", wobble)
    with pytest.raises(Stop, match="do not agree") as e:
        run(kit.robot, find.find(kit, s))
    assert e.value.label == "perception"
