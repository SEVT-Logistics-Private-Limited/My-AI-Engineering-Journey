"""R1: the layout is read and checked, the world matches it, and resets are repeatable."""

import copy
import math

import mujoco
import numpy as np
import pytest

from house_fetch.arm import TUCK
from house_fetch.house import DROP, FETCH_ROOMS, BadHouse, House, to_robot
from house_fetch.world import World


def test_the_given_layout_is_accepted(house):
    assert set(house.surfaces) == {"drop_table", "kitchen_low_table", "counter_south", "bedside_1", "bed_1", "study_table",
                                   "floor_pick"}
    assert house.surfaces["study_table"].tilt == pytest.approx(math.radians(30))
    assert house.surfaces["counter_south"].tilt == pytest.approx(math.radians(45))
    assert house.surfaces["study_table"].grip_height == 0.055 and house.surfaces["bed_1"].grip_height == 0.050
    assert [s.name for s in house.fetch_surfaces("KITCHEN", 1)] == ["kitchen_low_table"]
    assert len(house.fetch_surfaces("KITCHEN")) == 2


def bad(house, change):
    d = copy.deepcopy(house.source)
    change(d)
    with pytest.raises(BadHouse) as e:
        House.from_dict(d)
    return " | ".join(e.value.problems)


def test_five_bad_layouts_are_refused(house):
    def move(name, box):
        return lambda d: d["furniture"][name].update(box=box)
    assert "furniture overlaps: sofa and centre_table" in bad(house, move("centre_table", [0.5, 1.9, 1.1, 2.7]))
    assert "door too narrow: kitchen" in bad(house, lambda d: d["doors"]["kitchen"].update(span=[2.6, 3.3]))
    assert "outside reach: bed_1" in bad(house, lambda d: d["spawn"].update(bed_1=[1.10, 7.05, 2.40, 7.60]))
    assert "furniture has a block colour: sofa" in bad(house, lambda d: d["furniture"]["sofa"].update(colour=[0.8, 0.1, 0.1]))
    assert "furniture stands in a wall: sofa" in bad(house, move("sofa", [0.0, 1.3, 0.9, 3.2]))


def test_more_refusals(house):
    assert "hang over the edge: bedside_1" in bad(house, lambda d: d["spawn"].update(bedside_1=[2.73, 8.65, 3.12, 8.90]))
    assert "one drop slot per block" in bad(house, lambda d: d["drop_slots"].pop("SLOT_3"))


def test_the_cameras_on_the_ceiling_must_see_every_place(house):
    assert set(house.ceiling) == set(FETCH_ROOMS)
    assert "cannot see all of counter_south: part of it is outside" in bad(house, lambda d: d["ceiling_cameras"].update(view_deg=60))
    tall = bad(house, lambda d: d["furniture"].update(shelf={"box": [6.75, 2.0, 7.0, 2.1], "h": 2.0}))
    assert "cannot see all of counter_south: shelf is in the way" in tall


def test_an_80_cm_door_is_wide_enough_and_the_hall_opening_stays(house):
    narrow = House.load(robot_door_width=0.80)
    a, b = narrow.doors["kitchen"].span
    assert b - a == pytest.approx(0.80)
    assert narrow.doors["hall_opening"].span == house.doors["hall_opening"].span


def test_the_world_matches_the_drawing(house):
    m = World(house).model
    for name, f in house.furniture.items():
        g, (x0, y0, x1, y1) = m.geom(name), f["box"]
        assert np.allclose(g.pos, [(x0 + x1) / 2, (y0 + y1) / 2, f["h"] / 2])
        assert np.allclose(g.size, [(x1 - x0) / 2, (y1 - y0) / 2, f["h"] / 2])
    walls = house.walls()
    assert len(walls) == sum(m.geom(i).name.startswith("wall_") for i in range(m.ngeom))
    for d in house.doors.values():                                  # every door is a real hole of its full width
        for u in (d.span[0] + 0.01, sum(d.span) / 2, d.span[1] - 0.01):
            x, y = (d.at, u) if d.axis == "x" else (u, d.at)
            assert not any(w[0] < x < w[2] and w[1] < y < w[3] for w in walls), d.name
        x, y = (d.at, d.span[0] - 0.02) if d.axis == "x" else (d.span[0] - 0.02, d.at)
        assert any(w[0] < x < w[2] and w[1] < y < w[3] for w in walls), d.name


def test_same_seed_same_state_and_other_seed_other_state(house):
    a, b = World(house), World(house)
    a.reset(10007, arm=TUCK)
    b.reset(10001, arm=TUCK)
    b.reset(10007, arm=TUCK)
    assert np.array_equal(a.data.qpos, b.data.qpos) and np.array_equal(a.data.qvel, b.data.qvel)
    b.reset(10008, arm=TUCK)
    assert not np.array_equal(a.data.qpos, b.data.qpos)


def test_a_rolled_block_has_an_angle(house):
    w = World(house)
    p, q = w.reset(5, arm=TUCK)[0], np.zeros(4)
    for roll in (0, 90, 180, 270):
        for axes in ("zxy", "zyx"):
            mujoco.mju_euler2Quat(q, np.radians([20, roll, 0]), axes)
            w.data.qpos[w.block_q[p.block] + 3:w.block_q[p.block] + 7] = q
            mujoco.mj_forward(w.model, w.data)
            assert math.degrees(w.block_yaw(p.block)) == pytest.approx(20, abs=0.01)


def test_a_thousand_resets_settle_upright_inside_their_area(house):
    w = World(house)
    colours = set()
    for seed in range(10000, 11000):
        stage = 1 + seed % 2
        blocks = w.reset(seed, {r: house.stage_surface(r, stage).name for r in FETCH_ROOMS}, arm=TUCK)
        assert sorted(p.room for p in blocks) == sorted(FETCH_ROOMS)
        assert len({p.block for p in blocks}) == 3
        colours.add(tuple(p.block for p in blocks))
        for p in blocks:
            s = house.surfaces[p.surface]
            (x, y, z), _ = w.block_pose(p.block)
            assert s.spawn[0] - 0.001 <= x <= s.spawn[2] + 0.001 and s.spawn[1] - 0.001 <= y <= s.spawn[3] + 0.001, seed
            assert w.block_upright(p.block) and w.block_still(p.block), seed
            assert abs(z - s.height - 0.02) < 0.001, seed
    assert len(colours) == 6                                        # every assignment of colours to rooms happens


def test_blocks_lie_within_the_planned_distance_ahead(house):
    for s in house.surfaces.values():
        for x in s.spawn[::2]:
            for y in s.spawn[1::2]:
                assert 0.36 <= to_robot(s, x, y)[0] <= 0.72
    assert house.home[2] == house.surfaces[DROP].heading
