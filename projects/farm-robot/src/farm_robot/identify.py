"""Which plant is it? Only the label at its place says so, never the robot's position alone.

The label is read only where it must be: in the whole photo it would sometimes be the neighbour's. Everything here uses only what the
robot has: its photos, the map, and where it believes it stands.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from house_fetch.camera import Picture
from house_fetch.failures import Stop
from house_fetch.robot import Skill

from . import labels
from .drive import FieldRobot, glide, stand_still
from .field import Plant
from .lanes import Leg
from .look import LOW, Look, PlantCamera, label_place, photograph

IDENTITY, PHOTO = "identity", "photo"   # labels of a failure (plan, section 7.2)
NO_LABEL = "the label is not in the low photo"      # from ``look.check``


class WrongPlant(Stop):
    """A safe stop: twice another plant's label where this plant's must be. House Fetch has no word for it."""

    def __init__(self, reason: str):
        Exception.__init__(self, f"{IDENTITY}: {reason}")
        self.label, self.reason = IDENTITY, reason


@dataclass(frozen=True)
class Seen:
    """What the robot has of a plant. Its photos and height may only be used if ``skipped`` is empty: then the label with its code is
    in these very photos."""
    plant: Plant
    look: Look
    skipped: str = ""                   # "identity" or "photo"
    why: str = ""


def visit(robot: FieldRobot, camera: PlantCamera, leg: Leg, plant: Plant) -> Skill:
    """Photos of the plant the robot stands beside, and the proof that it is this plant. Returns ``Seen``; raises ``WrongPlant``."""
    aside, tries = robot.settings["look"]["aside"], robot.settings["identity"]["tries"]
    other, unread = "", 0
    while True:
        look = yield from photograph(robot, camera, leg, plant)
        code = None if look.problems else read_label(look.photos[LOW], plant, robot)
        if code == plant.code:
            return Seen(plant, look)
        if code is not None:
            if other:
                raise WrongPlant(f"at the place of {plant.code} hangs the label of {code}"
                                 + (f", and before that of {other}" if other != code else ""))
            other = code
            yield from find_place(robot, leg, plant)
            continue
        unread += 1
        if look.problems or unread == tries:                    # with a problem it has tried several times already
            if other:
                raise WrongPlant(f"at the place of {plant.code} hung the label of {other}, and then none could be read")
            if look.problems:
                return Seen(plant, look, IDENTITY if NO_LABEL in look.problems else PHOTO, "; ".join(look.problems))
            return Seen(plant, look, IDENTITY, "its label can't be read")
        yield from glide(robot, leg, plant.x + (aside if unread == 1 else -aside))


def read_label(shot: Picture, plant: Plant, robot: FieldRobot) -> str | None:
    """The code that hangs where the label of this plant must be, or None."""
    s, label, (h, w) = robot.settings["identity"], robot.world.field.settings["label"], shot.depth.shape
    corners = label_place(shot, plant, robot.world.field)[1]
    wide, middle = label["code"] * (1 + 2 * label["rim_modules"] / labels.MODULES), corners.mean(0)
    part = middle + (corners - middle) * (1 + 2 * s["around"] / wide)
    (x0, y0), (x1, y1) = np.clip(part.min(0), 0, (w, h)).astype(int), np.clip(np.ceil(part.max(0)), 0, (w, h)).astype(int)
    return labels.read(shot.rgb[y0:y1, x0:x1], s["limits"])


def find_place(robot: FieldRobot, leg: Leg, plant: Plant) -> Skill:
    """Another plant's label: is the robot where it believes it is? To the nearest place from where it can read a floor marker of this
    lane, and back to the plant."""
    f, s = robot.world.field, robot.settings
    middle, most = sum(s["floor"]["reads"]) / 2, s["lane"]["turn_at"]
    places = [x for k in f.markers if k.y == f.lane_y(leg.row) and -most <= (x := k.x - leg.way * middle) <= f.length + most]
    yield from stand_still(robot)
    yield from glide(robot, leg, min(places, key=lambda x: abs(x - plant.x)))
    robot.where.look()
    yield from glide(robot, leg, plant.x)
