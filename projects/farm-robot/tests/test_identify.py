"""R4: no result without the right label at the plant's place, in any light, and what happens with a missing, covered or wrong one."""

import math
from dataclasses import replace

import numpy as np
import pytest
from house_fetch.failures import Stop
from house_fetch.robot import run

from farm_robot import gates, identify, labels
from farm_robot.camera import pixels
from farm_robot.drive import FieldRobot, FieldWhere
from farm_robot.field import Field
from farm_robot.identify import read_label, visit
from farm_robot.lanes import Leg
from farm_robot.look import LOW, PlantCamera, label_place
from farm_robot.world import FieldWorld

SEED = 20100


class Bench:
    """A robot beside plant 3 of a small field, arm in the low photo position."""

    def __init__(self, light: str = "noon", row: int = 1, **world):
        self.field = Field.load(rows=2, plants_per_row=5)
        self.world = FieldWorld(self.field, SEED, light=light, **world)
        self.robot, self.plant = FieldRobot(self.world), self.at(row, 3)
        self.camera, self.leg = PlantCamera(self.robot), Leg(row, 1 if row % 2 else -1, (self.plant,))
        self.stand()

    def at(self, row: int, no: int):
        return next(p for p in self.field.plants if (p.row, p.no) == (row, no))

    def stand(self, off: tuple = (0, 0, 0)) -> None:
        """Beside the plant, and this far from where the robot believes it stands."""
        pose = self.plant.x, self.field.lane_y(self.leg.row), 0.0 if self.leg.way > 0 else math.pi
        self.world.reset(start=tuple(np.add(pose, off)), arm=self.robot.photo_arm[self.leg.side][LOW])
        self.robot.start(1)
        self.robot.reset(pose)
        self.robot.where = FieldWhere(self.robot, pose, 1)
        self.robot.lane = self.leg.row

    def visit(self):
        return run(self.robot, visit(self.robot, self.camera, self.leg, self.plant))


@pytest.mark.parametrize("row", [1, 2])
@pytest.mark.parametrize("light", list(Field.load().settings["light"]))
def test_the_right_label_is_read_in_every_light_also_from_25_mm_beside_its_place(light, row):
    b = Bench(light, row)
    for off in ((0, 0, 0), (0.025, 0, math.radians(0.7)), (-0.02, 0.015, math.radians(-0.7))):
        b.stand(off)
        seen = b.visit()
        assert not seen.skipped and seen.look.tries == 1 and seen.look.height


def test_half_in_the_shade_the_label_needs_a_limit_of_its_own():
    code = labels.draw("POP12-R1-P2", 4)
    picture = np.kron(code, np.ones((8, 8), np.uint8)) // 4 * 3 + 20
    picture[:, 100:] //= 4                                      # white in the shade is darker than black in the sun would be grey
    assert labels.read(picture, (0.2, 0.25, 0.15, 0.35)) == "POP12-R1-P2"
    assert labels.read(np.zeros((50, 50), np.uint8), (0.2,)) is None


def test_the_neighbours_label_in_the_same_photo_is_never_read():
    b = Bench(hung={"POP12-R1-P3": None})
    shot = b.camera.take()
    assert read_label(shot, b.plant, b.robot) is None
    near = b.at(1, 2)
    place = pixels(shot, label_place(shot, near, b.field)[0][None])[0]
    assert not 0 < place[0] < shot.depth.shape[1] or read_label(shot, near, b.robot) == near.code


def test_without_its_label_a_plant_is_skipped_after_three_tries_from_three_places():
    b = Bench(hung={"POP12-R1-P3": None})
    stood = []
    take = b.camera.take
    b.camera.take = lambda: stood.append(b.world.base_pose()[0] - b.plant.x) or take()
    seen = b.visit()
    assert seen.skipped == "identity" and "label is not in the low photo" in seen.why
    assert stood[::2] == pytest.approx([0, 0.05, -0.05], abs=0.01)


def test_a_label_that_is_there_but_can_not_be_read_is_tried_from_both_sides_then_skipped(monkeypatch):
    b = Bench()
    stood, answers = [], [None, None, None]
    monkeypatch.setattr(identify, "read_label", lambda *a: stood.append(b.world.base_pose()[0] - b.plant.x) or answers.pop(0))
    seen = b.visit()
    assert seen.skipped == "identity" and stood == pytest.approx([0, 0.05, -0.05], abs=0.01)
    answers[:] = [None, b.plant.code]
    assert not b.visit().skipped


def test_a_plant_that_can_not_be_photographed_is_skipped_as_photo():
    b = Bench()
    take = b.camera.take
    b.camera.take = lambda: replace(take(), rgb=np.zeros((1280, 960, 3), np.uint8))
    assert b.visit().skipped == "photo"


def test_exchanged_labels_stop_the_robot_after_it_has_read_a_floor_marker_again():
    b = Bench(hung={"POP12-R1-P3": "POP12-R1-P4", "POP12-R1-P4": "POP12-R1-P3"})
    read = b.robot.where.read
    with pytest.raises(Stop) as stop:
        b.visit()
    assert stop.value.label == "identity" and "POP12-R1-P3 hangs the label of POP12-R1-P4" in stop.value.reason
    assert b.robot.where.read > read and abs(b.world.base_pose()[0] - b.plant.x) < 0.02


@pytest.mark.parametrize("answers, ends", [
    (["POP12-R1-P4", "right"], "goes on"), (["POP12-R1-P4", None, None, None], "none could be read"),
    ([None, None, "POP12-R1-P4", "POP12-R2-P3"], "and before that of POP12-R1-P4"), ([None, "POP12-R1-P4", None, "right"], "goes on")])
def test_every_way_the_readings_can_go(monkeypatch, answers, ends):
    b = Bench()
    answers = [b.plant.code if a == "right" else a for a in answers]
    monkeypatch.setattr(identify, "read_label", lambda *a: answers.pop(0))
    if ends == "goes on":
        assert not b.visit().skipped
    else:
        with pytest.raises(Stop, match=ends):
            b.visit()
    assert not answers


@pytest.mark.parametrize("off", [-0.6, 0.6])
def test_a_robot_that_is_wrong_by_a_whole_plant_gives_no_result(off):
    b = Bench()
    b.stand((off, 0, 0))
    with pytest.raises(Stop) as stop:
        b.visit()
    assert stop.value.label == "identity" and f"POP12-R1-P{4 if off > 0 else 2}" in stop.value.reason


def test_a_robot_that_is_wrong_by_half_a_plant_finds_its_place_or_gives_no_result():
    for off in (-0.3, -0.15, 0.1, 0.15, 0.3, 0.45):
        b = Bench()
        b.stand((off, 0, 0))
        try:
            seen = b.visit()
        except Stop:
            continue
        assert seen.skipped or abs(b.world.base_pose()[0] - b.plant.x) < 0.2


def test_a_label_behind_a_leaf_is_never_read_wrongly():
    b, rng, read = Bench(), np.random.default_rng(1), 0
    for i in range(24):
        a, far = rng.uniform(-math.pi, math.pi), rng.uniform(0.05, 0.09) if i % 2 else 0.0
        gates.put_leaf(b.world, b.plant, (far * math.cos(a), far * math.sin(a)), rng.uniform(0.01, 0.05), rng.uniform(-math.pi, math.pi))
        code = read_label(b.camera.take(), b.plant, b.robot)
        assert code is None or (i % 2 and code == b.plant.code)
        read += code is not None
    assert 3 <= read <= 11                                      # some leaves cover only a corner


@pytest.mark.parametrize("fault, seed", [("covered", SEED + 2), ("exchanged", SEED + 5)])
def test_a_robot_that_trusts_its_position_instead_of_the_label_fails_the_gate(monkeypatch, fault, seed):
    """Seeds of practice. In the one with a leaf it hangs close to the label and covers all of it."""
    monkeypatch.setattr(identify, "read_label", lambda shot, plant, robot: plant.code)
    result = gates.names(seed, fault=fault)
    assert not result.ok and result.label in ("identity", "limit")
