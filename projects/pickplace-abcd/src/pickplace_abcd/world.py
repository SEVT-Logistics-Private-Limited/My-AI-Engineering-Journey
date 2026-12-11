"""The station world: the four stations' drop zones drawn on the floor.

Visual only, like the live zones: no collision shape and no mass, so the robot and the cube pass through them and
the physics is unchanged. Drawn after the plane, robot and cube, so their body ids do not change. Never red
(``stations.validate`` refuses a red-ish colour), so the colour detector ignores them.
"""

from __future__ import annotations

import numpy as np
import pybullet as p

from pickplace.sim import Scene
from pickplace.zones import ZONE_THICKNESS, Zone

from .frames import to_world
from .stations import Layout, Station


def drop_zone(layout: Layout, station: Station) -> Zone:
    """A station's drop zone in its own frame: the same square at every station."""
    fr = layout.frame
    return Zone(station.name, np.array(fr.drop_center, float), np.array(fr.drop_size, float), tuple(station.rgba))


def draw_stations(scene: Scene, layout: Layout) -> list[int]:
    """Draw every station's drop zone in the world; returns the body ids. Call after every ``scene.reset()``."""
    ids = []
    for s in layout.stations:
        zone = drop_zone(layout, s)
        cx, cy = to_world(zone.center, s.theta)
        vis = p.createVisualShape(
            p.GEOM_BOX, halfExtents=[zone.size[0] / 2, zone.size[1] / 2, ZONE_THICKNESS / 2],
            rgbaColor=list(zone.rgba), physicsClientId=scene.client,
        )
        ids.append(p.createMultiBody(
            baseMass=0, baseCollisionShapeIndex=-1, baseVisualShapeIndex=vis,
            basePosition=[float(cx), float(cy), ZONE_THICKNESS / 2],
            baseOrientation=p.getQuaternionFromEuler([0.0, 0.0, s.theta]), physicsClientId=scene.client,
        ))
    return ids
