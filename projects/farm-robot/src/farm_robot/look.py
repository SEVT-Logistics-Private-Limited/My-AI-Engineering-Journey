"""The two photos of a plant: taken, checked, measured, and joined into one picture for Farmora.

Everything here uses only what the robot has: its pictures, the map, and where it believes it stands.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import cv2
import numpy as np
from house_fetch.camera import Picture
from house_fetch.robot import Skill, wait

from . import labels
from .camera import FieldCamera, pixels
from .drive import FieldRobot, glide, move_arm
from .field import Field, Plant
from .lanes import Leg

SLICE_M, BIN_M = 0.01, 0.005            # the stem is looked for in slices of this height, and to this width
LOW, HIGH = "low", "high"


class PlantCamera(FieldCamera):
    """The wrist camera. In the photo positions of the arm it is turned by a quarter: its photos are turned back upright."""

    def take(self) -> Picture:
        return upright(super().take())


def upright(shot: Picture) -> Picture:
    """The same picture with the side up that is highest in the world."""
    right, up, back = shot.axes.T
    if abs(right[2]) <= abs(up[2]):
        return shot
    k, axes = (1, (-up, right, back)) if right[2] > 0 else (-1, (up, -right, back))
    h, w = shot.depth.shape
    f = h / 2 / math.tan(shot.fovy / 2)
    return Picture(np.rot90(shot.rgb, k).copy(), np.rot90(shot.depth, k).copy(), shot.eye, np.column_stack(axes), 2 * math.atan(w / 2 / f))


@dataclass(frozen=True)
class Stem:
    """What one photo shows of the stem."""
    x: float                            # its place along the row
    top: float                          # height of its highest point in this photo
    seen: float                         # share of it that is not hidden, from the lower edge of the photo to the top
    column: float                       # where it is in the photo: 0 left, 1 right
    goes_on: bool                       # it reaches the upper edge
    hidden: bool                        # something in front of it begins where it seems to end


@dataclass(frozen=True)
class Look:
    plant: Plant
    photos: dict[str, Picture]
    height: float | None = None         # metres; None if it could not be measured
    too_tall: bool = False              # taller than the high photo: not scored
    problems: tuple[str, ...] = ()      # of the last try. Empty: every check passed
    tries: int = 1


def photograph(robot: FieldRobot, camera: PlantCamera, leg: Leg, plant: Plant) -> Skill:
    """Both photos of the plant the robot stands beside, checked. Returns a ``Look``; if ``problems`` is not empty, this plant could
    not be photographed."""
    s = robot.settings["look"]
    for i in range(s["tries"]):
        photos: dict[str, Picture] = {}
        poses = robot.photo_arm[leg.side]
        first = HIGH if robot.arm_at(poses[HIGH]) else LOW              # the arm moves only once for each plant
        for kind in (first, LOW if first == HIGH else HIGH):
            yield from move_arm(robot, poses[kind])
            yield from wait(s["wait"])
            photos[kind] = camera.take()
        look, aside = check(robot, plant, photos)
        look = replace(look, tries=i + 1)
        if not look.problems or i + 1 == s["tries"]:
            return look
        if aside is None:                                               # can't be seen: first from one side, then from the other
            aside = plant.x + (s["aside"] if i == 0 else -s["aside"]) - robot.pose[0]
        if abs(aside) > 0.001:
            yield from glide(robot, leg, float(robot.pose[0]) + aside)
    raise AssertionError("the settings allow no try")


def check(robot: FieldRobot, plant: Plant, photos: dict[str, Picture]) -> tuple[Look, float | None]:
    """Judges both photos together. Also says how far the robot must move along the lane for a better photo; None: it is not known."""
    s, problems = robot.settings["look"], []
    dark = [k for k in (LOW, HIGH) if photos[k].rgb.mean() < s["darkest"]]
    if dark:
        return Look(plant, photos, problems=tuple(f"the {k} photo is black" for k in dark)), 0.0
    low, high = (find_stem(photos[k], plant, s) for k in (LOW, HIGH))
    if low is None or low.seen < s["stem_seen"]:
        problems.append("the stem can't be seen in the low photo")
    if high is None and low and pixels(photos[HIGH], np.array([[low.x, plant.y, low.top]]))[0, 1] < photos[HIGH].depth.shape[0] - s["edge"]:
        problems.append("the stem can't be seen in the high photo")     # a plant that ends below it is no problem
    if not label_inside(photos[LOW], plant, robot):
        problems.append("the label is not in the low photo")
    found = [v for v in (low, high) if v]
    if any(not 1 / 3 <= v.column <= 2 / 3 for v in found):
        return Look(plant, photos, problems=(*problems, "the plant is not in the middle")), found[0].x - float(robot.pose[0])
    if found and found[-1].hidden:
        problems.append("the top of the plant is hidden")
    if problems:
        return Look(plant, photos, problems=tuple(problems)), None
    if high and high.goes_on:
        return Look(plant, photos, too_tall=True), None
    return Look(plant, photos, height=found[-1].top), None


def find_stem(shot: Picture, plant: Plant, s: dict) -> Stem | None:
    """The upright line near the plant's place on the map that is there in most heights. Leaves and pods cross only a few."""
    h, w = shot.depth.shape
    rows, cols = (v.ravel() for v in np.mgrid[0:h:2, 0:w:2])
    points = shot.points(rows, cols)
    near = s["near_stem"]
    close = (np.abs(points[:, :2] - (plant.x, plant.y)) < near).all(1) & (points[:, 2] > 0)
    points, rows, cols = points[close], rows[close], cols[close]
    if not len(points):
        return None
    across = np.minimum(((points[:, 0] - plant.x + near) / BIN_M).astype(int), round(2 * near / BIN_M) - 1)
    up = (points[:, 2] / SLICE_M).astype(int)
    there = np.zeros((across.max() + 1, up.max() + 1), bool)
    there[across, up] = True
    often = there.sum(1)
    x = plant.x - near + BIN_M * (np.flatnonzero(often >= 0.8 * often.max()).mean() + 0.5)
    mine = np.abs(points[:, 0] - x) < 2 * BIN_M
    if not mine.any():
        return None
    points, rows, cols, up = points[mine], rows[mine], cols[mine], up[mine]
    i = int(points[:, 2].argmax())
    above = shot.depth[max(rows[i] - s["edge"], 0):max(rows[i] - 2, 1), cols[i]]
    return Stem(float(x), float(points[i, 2]), len(np.unique(up)) / (up.max() - up.min() + 1), float(np.median(cols)) / w,
                bool(rows[i] < s["edge"]), bool(np.median(above) < shot.depth[rows[i], cols[i]] - SLICE_M))


def label_inside(shot: Picture, plant: Plant, robot: FieldRobot) -> bool:
    """Is the whole label in the photo, and is something at its place?"""
    look, (h, w) = robot.settings["look"], shot.depth.shape
    middle, corners = label_place(shot, plant, robot.world.field)
    e = look["edge"]
    if not ((corners > e) & (corners < (w - e, h - e))).all():
        return False
    col, row = pixels(shot, middle[None])[0].round().astype(int)
    return bool(np.linalg.norm(shot.points(np.array([row]), np.array([col]))[0] - middle) < look["label_off"])


def label_place(shot: Picture, plant: Plant, field: Field) -> tuple[np.ndarray, np.ndarray]:
    """Where the label of this plant must be: its middle on the map, and its four corners in the photo (column, row)."""
    s = field.settings["label"]
    half = s["code"] * (labels.MODULES + 2 * s["rim_modules"]) / labels.MODULES / 2
    middle = np.array([plant.x, plant.y - s["out"], s["height"]])
    return middle, pixels(shot, middle + [(a * half, 0, b * half) for a in (-1, 1) for b in (-1, 1)])


def joined(look: Look, quality: int) -> bytes:
    """One JPEG for Farmora, which takes one photo for each observation: the low photo on the left, the high one on the right."""
    both = np.hstack([look.photos[LOW].rgb, look.photos[HIGH].rgb])
    ok, data = cv2.imencode(".jpg", both[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("the photos could not be joined")
    return data.tobytes()
