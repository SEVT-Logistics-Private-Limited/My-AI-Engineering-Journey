"""R3: the two photos of a plant, every check of a photo, the measured height, and the three kinds of light."""

import math
from dataclasses import replace

import cv2
import numpy as np
import pytest
from house_fetch.robot import run

from farm_robot.camera import pixels
from farm_robot.drive import FieldRobot, FieldWhere
from farm_robot.field import Field
from farm_robot.lanes import Leg
from farm_robot.look import HIGH, LOW, PlantCamera, check, joined, label_place, photograph
from farm_robot.world import FieldWorld


class Bench:
    """A robot beside a plant of a small field, arm in the low photo position."""

    def __init__(self, seed: int = 10000, row: int = 1, light: str = "noon", **plant):
        settings = Field.load(rows=2, plants_per_row=4).settings
        settings["plant"] |= plant
        f = Field.load(rows=2, plants_per_row=4)
        self.field = replace(f, settings=settings)
        self.world = FieldWorld(self.field, seed, light=light)
        self.robot = FieldRobot(self.world)
        self.camera = PlantCamera(self.robot)
        self.plant = next(p for p in f.plants if (p.row, p.no) == (row, 2))
        self.leg = Leg(row, 1 if row % 2 else -1, (self.plant,))
        self.stand()

    def stand(self, ahead: float = 0.0) -> None:
        """Beside the plant, or this far further along the row. The robot knows where it stands."""
        pose = self.plant.x + ahead, self.field.lane_y(self.leg.row), 0.0 if self.leg.way > 0 else math.pi
        self.world.reset(start=pose, arm=self.robot.photo_arm[self.leg.side][LOW])
        self.robot.start(1)
        self.robot.reset(pose)
        self.robot.where = FieldWhere(self.robot, pose, 1)
        self.robot.lane = self.leg.row

    def photograph(self):
        return run(self.robot, photograph(self.robot, self.camera, self.leg, self.plant))

    @property
    def height(self) -> float:
        return self.world.truth[self.plant.code].height


def taken(monkeypatch, bench: Bench, change) -> list[int]:
    """Every picture goes through ``change(number, picture)``."""
    take, n = bench.camera.take, []

    def go():
        n.append(len(n))
        return change(n[-1], take())
    monkeypatch.setattr(bench.camera, "take", go)
    return n


@pytest.mark.parametrize("row", [1, 2])
@pytest.mark.parametrize("light", list(Field.load().settings["light"]))
def test_both_photos_pass_and_show_what_the_plan_says(row, light):
    b = Bench(row=row, light=light)
    look = b.photograph()
    assert look.problems == () and look.tries == 1 and not look.too_tall
    assert abs(look.height - b.height) < 0.005
    shows = {}
    for kind, shot in look.photos.items():
        h, w = shot.depth.shape
        assert (w, h) == (960, 1280) and shot.axes[2, 1] > 0.8                          # upright
        stem = np.array([[b.plant.x, b.plant.y, z / 100] for z in range(1, 200)])
        column, line = pixels(shot, stem).T
        inside = (line > 0) & (line < h)
        shows[kind] = stem[inside, 2].min(), stem[inside, 2].max()
        assert np.abs(column[inside] - w / 2).max() < w / 6
    assert shows[LOW][0] < 0.24 and shows[LOW][1] > 0.90 and shows[HIGH][0] < 0.82 and shows[HIGH][1] > 1.27
    for shot in look.photos.values():                                                   # a point of the picture is where the map says
        col, row_ = pixels(shot, label_place(shot, b.plant, b.field)[0][None])[0].round().astype(int)
        if 0 < row_ < 1280:
            assert shot.points(np.array([row_]), np.array([col]))[0] == pytest.approx(label_place(shot, b.plant, b.field)[0], abs=0.005)


def test_the_next_plant_starts_where_the_arm_is():
    b = Bench()
    assert b.photograph().tries == 1 and b.robot.arm_at(b.robot.photo_arm["left"][HIGH])
    before = b.robot.time
    assert b.photograph().tries == 1 and b.robot.arm_at(b.robot.photo_arm["left"][LOW])
    assert b.robot.time - before < 2.5


def test_standing_beside_its_place_it_corrects_itself():
    b = Bench()
    b.stand(0.12)
    look = b.photograph()
    assert look.tries == 2 and look.problems == () and abs(b.world.base_pose()[0] - b.plant.x) < 0.02


def test_a_black_photo_is_taken_again_and_three_are_reported(monkeypatch):
    b = Bench()
    black = lambda shot: replace(shot, rgb=np.zeros_like(shot.rgb))                     # noqa: E731
    n = taken(monkeypatch, b, lambda i, shot: black(shot) if i == 1 else shot)
    look = b.photograph()
    assert look.tries == 2 and look.problems == () and len(n) == 4
    monkeypatch.undo()
    n = taken(monkeypatch, b, lambda i, shot: black(shot))
    look = b.photograph()
    assert look.tries == 3 and len(n) == 6 and look.height is None and "black" in look.problems[0]


def hide(shot, rows: slice):
    """Something 20 cm in front of the lens covers these lines of the photo."""
    rgb, depth = shot.rgb.copy(), shot.depth.copy()
    rgb[rows], depth[rows] = 120, 0.2
    return replace(shot, rgb=rgb, depth=depth)


def test_a_hidden_stem_label_or_top_is_noticed_and_looked_at_from_both_sides(monkeypatch):
    b = Bench()
    photos = b.photograph().photos
    label = pixels(photos[LOW], label_place(photos[LOW], b.plant, b.field)[0][None])[0, 1]
    top_kind = HIGH if b.height > 0.85 else LOW
    top = pixels(photos[top_kind], np.array([[b.plant.x, b.plant.y, b.height]]))[0, 1]
    for kind, rows, why in ((LOW, slice(None), "the stem can't be seen in the low photo"),
                            (LOW, slice(int(label) - 60, int(label) + 60), "the label is not in the low photo"),
                            (top_kind, slice(max(int(top) - 40, 0), int(top) + 40), "the top of the plant is hidden")):
        look, _ = check(b.robot, b.plant, photos | {kind: hide(photos[kind], rows)})
        assert why in look.problems and look.height is None
    stood = []
    taken(monkeypatch, b, lambda i, shot: stood.append(b.world.base_pose()[0] - b.plant.x) or hide(shot, slice(None)))
    assert b.photograph().problems
    assert stood[::2] == pytest.approx([0, 0.05, -0.05], abs=0.01)


def test_a_leaf_over_the_stem_at_the_edge_of_the_low_photo_does_not_make_the_plant_short():
    """This plant was measured 9 cm too short."""
    f = Field.load(rows=3, plants_per_row=10)
    world = FieldWorld(f, 10001)
    robot, p = FieldRobot(world), next(p for p in f.plants if p.code == "POP12-R1-P2")
    camera, photos, pose = PlantCamera(robot), {}, (p.x, f.lane_y(1), 0.0)
    for kind in (LOW, HIGH):
        world.reset(start=pose, arm=robot.photo_arm["left"][kind])
        robot.reset(pose)
        photos[kind] = camera.take()
    assert check(robot, p, photos)[0].height == pytest.approx(world.truth[p.code].height, abs=0.005)


def test_a_plant_that_is_too_tall_is_said_to_be_so_and_not_measured():
    look = Bench(height_lowest=1.35).photograph()
    assert look.too_tall and look.height is None and look.problems == ()


def test_farmora_gets_one_picture_with_the_low_photo_on_the_left():
    b = Bench()
    look = b.photograph()
    data = joined(look, b.robot.settings["look"]["jpeg"])
    both = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)[:, :, ::-1]
    assert both.shape == (1280, 1920, 3) and len(data) < 8_000_000
    for half, kind in ((both[:, :960], LOW), (both[:, 960:], HIGH)):
        assert np.abs(half.astype(int) - look.photos[kind].rgb).mean() < 4


def test_a_new_light_is_in_the_very_next_picture():
    def differ(a, b) -> float:                                      # the same scene drawn twice differs in a few single pixels
        return float(np.abs(a.rgb.astype(int) - b.rgb).mean())
    b = Bench()
    noon = b.camera.take()
    b.world.set_light("low sun")
    at_once, built = b.camera.take(), Bench(light="low sun").camera.take()
    assert differ(at_once, built) < 0.01 and differ(at_once, noon) > 10
