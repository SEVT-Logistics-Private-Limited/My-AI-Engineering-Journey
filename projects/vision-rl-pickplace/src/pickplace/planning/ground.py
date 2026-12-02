"""Grounding: turn the plan's names into places in this scene.

* an object name -> where the camera puts it now (``perception.py``'s estimate; a ground-truth
  switch, ``planning.grounding: truth``, helps when debugging: it separates "the planner was
  wrong" from "the camera was wrong")
* a location name -> the centre of the zone with that name (``scene.zones``)

and checks that the target is reachable. Nothing here moves the arm.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol

import numpy as np

from ..config import Config
from ..zones import Zone
from .names import the

if TYPE_CHECKING:        # steps are read by their ``action``: this module needs no pydantic at run time
    from .spec import Step

Grounding = Literal["camera", "truth"]


class GroundingError(Exception):
    """A name that cannot be turned into a reachable place, with a message for the person at the page."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class Located:
    position: np.ndarray       # the object's centre, world frame
    seen: bool                 # the camera sees it in the newest frame (False: not visible right now)
    source: str                # "camera" or "truth"


class SceneView(Protocol):
    """What grounding needs to know about a running scene (``teleop.PickPlaceSim`` implements it)."""

    def locate(self, name: str, source: Grounding) -> Located | None: ...


def ground_location(name: str, zones: dict[str, Zone], cfg: Config) -> Zone:
    """The zone called ``name``, if it exists and its centre can be reached."""
    zone = zones.get(name)
    if zone is None:
        raise GroundingError("unknown_location", f"There is no {name.lower().replace('_', ' ')} in this scene.")
    check_reachable(zone.center, cfg, the(name))
    return zone


def ground_object(name: str, scene: SceneView, cfg: Config, source: Grounding = "camera") -> np.ndarray:
    """Where ``name`` is now: its centre, from the camera (or the simulator, with ``source="truth"``)."""
    found = scene.locate(name, source)
    if found is None:
        raise GroundingError("unknown_object", f"I can't see {the(name)}: it isn't in this scene.")
    if not found.seen:
        raise GroundingError("not_visible", f"I can't see {the(name)}: the camera doesn't find it.")
    check_reachable(found.position, cfg, the(name))
    return np.asarray(found.position, float)


def check_reachable(xy, cfg: Config, what: str = "the target") -> None:
    """Raise unless the point is inside the area the hand may move over (``workspace.ee_low/ee_high``)."""
    ws = cfg.workspace
    x, y = float(xy[0]), float(xy[1])
    if not (ws.ee_low[0] <= x <= ws.ee_high[0] and ws.ee_low[1] <= y <= ws.ee_high[1]):
        raise GroundingError("unreachable", f"I can't reach {what}: it is at ({x:.2f}, {y:.2f}), outside my workspace.")


def ground_plan(steps: list[Step], zones: dict[str, Zone], cfg: Config) -> Zone:
    """The static part of grounding, before anything moves: the zone the plan's PLACE names.

    Objects are grounded later, by the camera, when FIND runs (they may move or be hidden until then).
    """
    place = [s for s in steps if s.action == "PLACE"]
    if len(place) != 1:
        raise GroundingError("one_place", "I can run plans with exactly one PLACE.")
    return ground_location(place[0].location, zones, cfg)


__all__ = ["Grounding", "GroundingError", "Located", "SceneView", "check_reachable", "ground_location",
           "ground_object", "ground_plan"]
