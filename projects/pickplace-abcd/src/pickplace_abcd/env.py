"""StationPickPlaceEnv: the live ``PickPlaceEnv`` working at any station.

A subclass of the live environment that swaps in the three adapters (``FramedScene``, ``StationController``,
``FramedCamera``). Everything the environment computes (observations, workspace clamps, the spawn region, the goal,
the success rule) then lives in the station's frame, which is today's front box, so the v10 skills and pipelines
run unchanged at every station.

    env = StationPickPlaceEnv(cfg, station="STATION_B", obs_source="ground_truth")
    obs, info = env.reset(seed=50000)            # the cube spawns in station B's box

``station="FRONT"`` is the live front box (0 degrees): with it the environment is bit-identical to the live one
(equivalence test E1).
"""

from __future__ import annotations

import math

from pickplace.config import Config
from pickplace.env_place import PickPlaceEnv
from pickplace.pipeline import PickPipeline

from .adapters import FramedCamera, FramedScene
from .controller import StationController
from .stations import Layout, load_layout

FRONT = "FRONT"


class StationPickPlaceEnv(PickPlaceEnv):
    def __init__(self, cfg: Config | None = None, station: str = FRONT, layout: Layout | None = None, **kwargs):
        if kwargs.get("zones"):
            raise ValueError("zones are not supported yet: the stations' drop zones arrive with the station world")
        if kwargs.get("gui"):
            raise ValueError("gui is not supported: the live GUI camera is aimed at the front box")
        super().__init__(cfg, **kwargs)
        self.layout = layout if layout is not None else load_layout()
        live_scene = self.scene
        self.scene = FramedScene(live_scene)
        self.controller = StationController(self.scene)
        self.camera = FramedCamera(self.cfg.camera, live_scene.client)
        # The only live object that captured the old references in __init__.
        self._picker = PickPipeline(self.scene, self.camera, controller=self.controller)
        self.station = FRONT
        self.set_station(station)

    @property
    def stations(self) -> tuple[str, ...]:
        return (FRONT, *self.layout.names)

    @property
    def theta(self) -> float:
        """The current station's angle about the robot base, radians."""
        return self.scene.theta

    def set_station(self, name: str) -> None:
        """Work at another station from the next ``reset`` on (the arm is put at home facing it).

        Between episodes only: moving to a station mid-task, with the cube in hand, is the swing (Phase 5).
        """
        if name == FRONT:
            theta = 0.0
        elif name in self.layout.names:
            theta = self.layout.station(name).theta
        else:
            raise ValueError(f"unknown station {name!r}; use one of {self.stations}")
        self.set_theta(theta)
        self.station = name

    def set_theta(self, theta: float) -> None:
        """Face an arbitrary angle (radians). For tests and audits; tasks use ``set_station``.

        Refuses an angle where the release motions (the audited joint-1 excursion) could come within the safety
        margin of the joint-1 limit, the same rule ``stations.validate`` applies to the layout.
        """
        lim = self.layout.limits
        max_deg = lim.joint1_limit_deg - lim.margin_deg - lim.joint1_excursion_deg
        if not math.isfinite(theta) or abs(math.degrees(theta)) > max_deg + 1e-9:
            raise ValueError(f"theta {theta!r} rad is outside +-{max_deg:.2f} deg (joint-1 limit - margin - excursion)")
        self.scene.set_theta(theta)
        self.controller.set_theta(theta)
        self.camera.set_theta(theta)
