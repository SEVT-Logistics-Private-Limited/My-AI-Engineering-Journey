"""R1: the field is where the map says, its plants show what they really are, and the same seed gives the same field."""

import math
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import mujoco
import numpy as np
import pytest
import yaml
from house_fetch.robot import Robot

from farm_robot import labels
from farm_robot.camera import FieldCamera, pixels
from farm_robot.field import CONFIG, BadField, Field
from farm_robot.genetics import GENES, GROWTH, TRAITS, draw, genes, grow, true_scores
from farm_robot.world import FieldWorld

PROJECT = Path(__file__).resolve().parents[1]
SETTINGS = yaml.safe_load(CONFIG.read_text())


def farmora(rows: int = 3, per_row: int = 4, **population) -> dict:
    """The field map as Farmora's server answers it."""
    a = {"id": 12, "name": "Okra F2", "rows": rows, "plants_per_row": per_row, "row_spacing_cm": 90, "plant_spacing_cm": 60} | population
    return {"population": a, "plants": [
        {"plant_code": f"POP{a['id']}-R{r}-P{p}", "row_no": r, "plant_no": p, "status": "pending",
         "x_m": (p - 1) * a["plant_spacing_cm"] / 100, "y_m": (r - 1) * a["row_spacing_cm"] / 100}
        for r in range(1, rows + 1) for p in range(1, per_row + 1)]}


@pytest.fixture(scope="module")
def world() -> FieldWorld:
    w = FieldWorld(Field.load(rows=3, plants_per_row=4), 10000, markers=2, packets=1)
    w.reset()
    return w


# -- the map ---------------------------------------------------------------------------------------------------------


def test_settings_and_farmoras_map_give_the_same_field():
    a, b = Field.load(rows=3, plants_per_row=4), Field.from_map(farmora())
    assert (a.plants, a.markers, a.home, a.ground, a.name) == (b.plants, b.markers, b.home, b.ground, b.name)


def test_row_2_is_on_the_right_of_a_robot_that_follows_the_plants():
    f = Field.load()
    first, second, other_row = (next(p for p in f.plants if (p.row, p.no) == at) for at in ((1, 1), (1, 2), (2, 1)))
    ahead = np.array([second.x - first.x, second.y - first.y])
    to_row_2 = np.array([other_row.x - first.x, other_row.y - first.y])
    assert ahead[0] * to_row_2[1] - ahead[1] * to_row_2[0] < 0          # clockwise: to the right
    assert other_row.y < f.lane_y(1) < first.y                          # and lane 1 lies between the two rows


@pytest.mark.parametrize("change, says", [
    (lambda m: m["population"].update(row_spacing_cm=None), "the map has no row_spacing_cm"),
    (lambda m: m["plants"][0].pop("x_m"), "POP12-R1-P1 has no place on the map"),
    (lambda m: m["plants"].pop(5), "row 2, plant 2 is missing"),
    (lambda m: m["plants"][1].update(plant_code="POP12-R1-P1"), "2 plants have the code POP12-R1-P1"),
    (lambda m: m["plants"][1].update(y_m=0.9), "POP12-R1-P2 is not where its row and number say"),
    (lambda m: m["plants"][1].update(plant_no=9), "row 1, plant 9 is not in a field of 3 x 4"),
])
def test_a_map_that_cannot_be_right_is_refused(change, says):
    m = farmora()
    change(m)
    with pytest.raises(BadField, match=says):
        Field.from_map(m)


@pytest.mark.parametrize("rows, per_row", [(5, 20), (20, 50), (3, 4)])
def test_floor_markers(rows, per_row):
    f = Field.load(rows=rows, plants_per_row=per_row)
    for lane in range(1, rows + 1):
        xs = [k.x for k in f.markers if k.y == f.lane_y(lane)]
        assert xs[0] == pytest.approx(-0.5) and xs[-1] == pytest.approx(f.length + 0.5)
        assert np.allclose(np.diff(xs), xs[1] - xs[0]) and 0.5 < xs[1] - xs[0] <= 0.7 + 1e-9
    at, ids = np.array([[k.x, k.y] for k in f.markers]), np.array([k.id for k in f.markers])
    assert set(ids) <= set(range(50))
    apart = np.linalg.norm(at[:, None] - at[None], axis=2)
    same = (ids[:, None] == ids[None]) & (apart > 0)
    assert not same.any() or apart[same].min() > 5                      # R2 believes a marker up to 50 cm from where it expects it


# -- what the plants are like ----------------------------------------------------------------------------------------


def test_genes_do_not_depend_on_the_number_of_the_population():
    a, b = grow(Field.from_map(farmora()), 7), grow(Field.from_map(farmora(id=99)), 7)
    assert [t.scores for t in a.values()] == [t.scores for t in b.values()]
    assert [t.scores for t in a.values()] != [t.scores for t in grow(Field.from_map(farmora()), 8).values()]


def test_the_best_plants_have_better_children():
    f, seed = Field.load(rows=20, plants_per_row=50), 10000
    parents = grow(f, seed)
    assert all(1 <= s <= 9 for t in parents.values() for s in t.scores.values())
    best = sorted(parents.values(), key=lambda t: -sum(t.scores.values()))[:40]
    children = [true_scores(draw(seed, 3, p, GROWTH), genes(draw(seed, 3, p, GENES), best[i % 40].genes)) for i, p in enumerate(f.plants)]
    before, after = (np.mean([[s[k] for k in TRAITS] for s in group]) for group in ([t.scores for t in parents.values()], children))
    assert before == pytest.approx(5.0, abs=0.1)
    assert after > before + 0.5


def test_the_same_seed_gives_the_same_field_twice(world):
    again = FieldWorld(Field.load(rows=3, plants_per_row=4), 10000, markers=2, packets=1)
    other = FieldWorld(Field.load(rows=3, plants_per_row=4), 10001, markers=2, packets=1)
    for name in ("geom_pos", "geom_quat", "geom_size", "geom_rgba", "geom_dataid", "mesh_vert", "tex_data"):
        assert np.array_equal(getattr(world.model, name), getattr(again.model, name)), name
    assert world.model.ngeom != other.model.ngeom or not np.array_equal(world.model.geom_rgba, other.model.geom_rgba)


def test_a_plant_shows_its_scores(world):
    m = world.model
    for p in world.field.plants:
        t, leaf = world.truth[p.code], np.mean([m.geom(f"leaf_{p.code}_{i}").rgba[:3] for i in range(8)], axis=0)
        stem = m.geom(f"stem_{p.code}")
        assert stem.pos[2] + stem.size[1] + stem.size[0] == pytest.approx(0.70 + 0.0625 * (t.scores["vigour"] - 1))
        assert sum(m.geom(i).name.startswith(f"pod_{p.code}_") for i in range(m.ngeom)) == t.scores["pods_per_plant"]
        assert leaf[0] / leaf[1] == pytest.approx(0.4 + (9 - t.scores["yvmv_resistance"]) / 8 * 0.675, abs=0.15)     # yellower


# -- the model -------------------------------------------------------------------------------------------------------


def test_only_stem_stake_and_label_are_solid(world):
    m = world.model
    for kind, solid in {"stem_": 1, "stake_": 1, "arm_POP": 1, "bar_": 1, "label_": 1, "leaf_": 0, "pod_": 0, "labels_": 0,
                        "floor_marker_": 0}.items():
        found = [m.geom(i).contype[0] for i in range(m.ngeom) if m.geom(i).name.startswith(kind)]
        assert found and set(found) == {solid}, kind


@pytest.mark.parametrize("side, what", [(0.0, None), (0.45 - 0.24, "stem_POP12-R1-P2"), (-0.45 + 0.24, "stem_POP12-R2-P2")])
def test_touching_a_plant_is_noticed(world, side, what):
    world.reset(start=(world.field.plants[1].x, world.field.lane_y(1) + side, 0.0))
    touching = world.forbidden()
    assert touching is None if what is None else what in world.describe(touching)
    world.reset()


def test_what_lies_in_the_tray_may_touch_it(world):
    robot = Robot(world)
    for i, n in enumerate(world.load):
        world.put(n, (world.field.home[0] - 0.157, world.field.home[1] + 0.11 * (i - 1), 0.335))
    mujoco.mj_forward(world.model, world.data)
    for _ in range(50):
        robot.tick()
    assert world.data.ncon and world.forbidden() is None and robot.touched is None
    for n in world.load:
        assert 0.33 < world.block_pose(n)[0][2] < 0.37                  # still in the tray
    world.reset()


def test_the_folded_arm_does_not_touch_the_tray(world):
    world.reset()
    assert world.forbidden() is None


# -- pictures --------------------------------------------------------------------------------------------------------


def test_labels_hold_long_codes_and_refuse_longer_ones():
    for code in ("POP12-R3-P10", "POP1234567-R200-P100"):
        assert labels.read(np.kron(labels.draw(code, 4), np.ones((6, 6), np.uint8))) == code
    with pytest.raises(ValueError, match="too long"):
        labels.draw("POP1234567-R200-P1000", 4)


def test_a_label_outside_the_photo_is_not_read():
    assert labels.read(np.zeros((0, 40, 3), np.uint8)) is None


def test_pictures_have_shadows_and_measure_right(world):
    camera, p = FieldCamera(Robot(world)), world.field.plants[1]
    eye = (p.x, p.y - 0.57, 0.95)
    shot = camera.take_from(eye, (p.x, p.y, 0.62))
    assert shot.rgb.shape == (960, 1280, 3)
    assert camera.scene.flags[mujoco.mjtRndFlag.mjRND_SHADOW]
    corner = np.array([p.x + 0.03, p.y - 0.20, 0.62 + 0.03])            # a point on the label
    u, v = np.rint(pixels(shot, corner[None])[0]).astype(int)
    assert np.allclose(shot.points(np.array([v]), np.array([u]))[0], corner, atol=0.002)
    light = world.model.light_castshadow.copy()
    world.model.light_castshadow[:] = 0
    plain = camera.take_from(eye, (p.x, p.y, 0.62))
    world.model.light_castshadow[:] = light
    camera.close()
    assert (plain.rgb.astype(int).sum(2) - shot.rgb.astype(int).sum(2) > 60).mean() > 0.01


def test_far_plants_are_left_out_and_nothing_else_changes():
    w = FieldWorld(Field.load(rows=2, plants_per_row=12), 10000)
    w.reset()
    camera = FieldCamera(Robot(w))
    groups, p = w.model.geom_group.copy(), w.field.plants[0]
    camera.take_from((p.x, p.y - 0.57, 0.95), (p.x, p.y, 0.62))
    near = camera.scene.ngeom
    camera.within = math.inf
    camera.take_from((p.x, p.y - 0.57, 0.95), (p.x, p.y, 0.62))
    camera.close()
    assert near < 0.7 * camera.scene.ngeom and np.array_equal(groups, w.model.geom_group)


# -- the check of the whole field ------------------------------------------------------------------------------------


def test_the_check_passes_for_a_good_field():
    run = subprocess.run([sys.executable, "scripts/verify_field.py", "--rows", "3", "--plants", "5", "--seed", "10002"], cwd=PROJECT,
                         capture_output=True, text=True)
    assert run.returncode == 0 and "\n0 problems" in run.stdout, run.stdout + run.stderr


@pytest.mark.parametrize("change, says", [
    (lambda s: s["plant"].update(leaf_reach=0.25), "of lane 1 free instead of"),
    (lambda s: s["label"].update(out=0.40, height=0.25), "the robot at"),
    (lambda s: s["label"].update(code=0.012), "reads None"),
    (lambda s: s["markers"].update(size=0.66), "overlap"),
])
def test_the_check_finds_a_bad_field(change, says):
    sys.path.insert(0, str(PROJECT / "scripts"))
    from verify_field import problems, unread

    settings = deepcopy(SETTINGS)
    change(settings)
    w = FieldWorld(Field.from_map(farmora(2, 3), settings), 10000)
    w.reset()
    assert any(says in line for line in [*(line for _, _, bad in problems(w) for line in bad), *unread(w, w.field.plants)])
