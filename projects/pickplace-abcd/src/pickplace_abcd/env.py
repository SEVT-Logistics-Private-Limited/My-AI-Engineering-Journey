"""StationPickPlaceEnv: the live ``PickPlaceEnv`` working at any station.

A subclass of the live environment that swaps in the three adapters (``FramedScene``, ``StationController``,
``FramedCamera``). Everything the environment computes (observations, workspace clamps, the spawn region, the goal,
the success rule) then lives in the station's frame, which is today's front box, so the v10 skills and pipelines
run unchanged at every station.

    env = StationPickPlaceEnv(cfg, station="STATION_B", obs_source="ground_truth")
    obs, info = env.reset(seed=50000)            # the cube spawns in station B's box

``station="FRONT"`` is the live front box (0 degrees): with it, and ``station_world=False``, the environment is
bit-identical to the live one (equivalence test E1).

The station world (``station_world=True``, the default) draws the four stations' drop zones on the floor; each
station's camera masks out its neighbours' boxes (decision D5a); ``env.cameras.find()`` searches all four cameras;
``reset(options={"target_zone": station})`` targets the active station's drop zone.
"""

from __future__ import annotations

import math

from pickplace.config import Config
from pickplace.env_place import PickPlaceEnv
from pickplace.pipeline import PickPipeline

from .adapters import FramedCamera, FramedScene
from .cameras import StationCameras
from .controller import StationController
from .stations import Layout, load_layout, neighbour_masks
from .world import draw_stations, drop_zone

FRONT = "FRONT"


class StationPickPlaceEnv(PickPlaceEnv):
    def __init__(self, cfg: Config | None = None, station: str = FRONT, layout: Layout | None = None,
                 station_world: bool = True, **kwargs):
        if kwargs.get("zones"):
            raise ValueError("zones=True draws the live front-box zones; the station world draws the stations' own")
        if kwargs.get("gui"):
            raise ValueError("gui is not supported: the live GUI camera is aimed at the front box")
        super().__init__(cfg, **kwargs)
        self.layout = layout if layout is not None else load_layout()
        live_scene = self.scene
        self.station_world = station_world
        self.scene = FramedScene(live_scene, decorate=self._draw_world if station_world else None)
        self.controller = StationController(self.scene)
        self.camera = FramedCamera(self.cfg.camera, live_scene.client)
        self.cameras = StationCameras(self.layout, self.cfg, live_scene.client)
        # The only live object that captured the old references in __init__.
        self._picker = PickPipeline(self.scene, self.camera, controller=self.controller)
        self.station = FRONT
        self.set_station(station)

    def _draw_world(self, scene) -> None:
        draw_stations(scene, self.layout)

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
            theta, masks, zones = 0.0, [], {}
        elif name in self.layout.names:
            st = self.layout.station(name)
            theta, masks = st.theta, neighbour_masks(self.layout, st, self.cfg)
            zones = {name: drop_zone(self.layout, st)} if self.station_world else {}
        else:
            raise ValueError(f"unknown station {name!r}; use one of {self.stations}")
        self.set_theta(theta, masks, zones)
        self.station = name

    def set_theta(self, theta: float, masks=(), zones=None) -> None:
        """Face an arbitrary angle (radians). For tests and audits; tasks use ``set_station``.

        Refuses an angle where the release motions (the audited joint-1 excursion) could come within the safety
        margin of the joint-1 limit, the same rule ``stations.validate`` applies to the layout.
        """
        lim = self.layout.limits
        max_deg = lim.joint1_limit_deg - lim.margin_deg - lim.joint1_excursion_deg
        if not math.isfinite(theta) or abs(math.degrees(theta)) > max_deg + 1e-9:
            raise ValueError(f"theta {theta!r} rad is outside +-{max_deg:.2f} deg (joint-1 limit - margin - excursion)")
        self.scene.set_theta(theta, zones)
        self.controller.set_theta(theta)
        self.camera.set_theta(theta, masks, self.cfg.object.size)
