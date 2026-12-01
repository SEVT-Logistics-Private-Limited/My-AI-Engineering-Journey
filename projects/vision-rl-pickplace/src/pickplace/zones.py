"""Named zones: flat coloured squares on the floor that an instruction can send the block to.

Pure geometry, no simulator: ``Zone`` knows where it is and whether a point is inside it.
``scene.zones`` in the config defines them; ``sim.Scene`` draws them as visual-only patches
and the browser's 3D view draws them from the scene message.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .config import Config

ZONE_THICKNESS = 0.001        # drawn this thin: the robot and the cube pass through (no collision shape)


@dataclass(frozen=True)
class Zone:
    name: str
    center: np.ndarray        # x, y
    size: np.ndarray          # edge lengths along x and y
    rgba: tuple[float, float, float, float]

    def contains(self, xy) -> bool:
        """Whether a point (a cube's centre) is inside the square, edges included."""
        return bool(np.all(np.abs(np.asarray(xy, float)[:2] - self.center) <= self.size / 2 + 1e-9))

    def distance(self, xy) -> float:
        """Metres from a point to the zone's centre."""
        return float(np.linalg.norm(np.asarray(xy, float)[:2] - self.center))

    def describe(self) -> dict:
        """For the browser's scene message."""
        return {"name": self.name, "center": [round(float(c), 4) for c in self.center],
                "size": [round(float(s), 4) for s in self.size], "rgba": list(self.rgba)}


def zones_from_config(cfg: Config) -> dict[str, Zone]:
    return {z.name: Zone(z.name, np.array(z.center, float), np.array(z.size, float), tuple(z.color))
            for z in cfg.scene.zones}


__all__ = ["ZONE_THICKNESS", "Zone", "zones_from_config"]
