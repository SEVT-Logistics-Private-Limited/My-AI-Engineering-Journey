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

Turn, then pick (Phase 4): ``reset(seed=..., options={"turn_from": "STATION_A"})`` builds the world with the cube in
the active station's box and the arm at home facing ``turn_from`` (a station or ``"FRONT"``), then turns joint 1 to
the active station with ``motion.turn_to`` before the live reset continues (perception primed, wrist aligned, hand
to its start above the box). The turn draws nothing from the seed's generator, so the cube, the goal and the hand's
start are the same as without it. ``env.last_turn`` holds the turn's result; a stopped turn raises ``TurnError``
(stage ``turn`` or ``limit``) with the arm held where it stopped.

Swing (Phase 5): ``motion.swing`` carries the held block to another station and calls ``rebase(name)`` there: the
env's frame becomes that station's mid-episode (see ``rebase``).
"""

from __future__ import annotations

import math

import numpy as np
from pickplace.config import Config
from pickplace.env_place import PickPlaceEnv
from pickplace.pipeline import PickPipeline

from .adapters import FramedCamera, FramedScene
from .cameras import StationCameras
from .controller import StationController
from .frames import to_station, to_world
from .motion import TurnResult, turn_to
from .stations import Layout, load_layout, neighbour_masks
from .world import draw_stations, drop_zone

FRONT = "FRONT"


class TurnError(RuntimeError):
    """The turn to the station stopped (``result.stage`` is ``turn`` or ``limit``); the arm holds where it stopped."""

    def __init__(self, result: TurnResult):
        super().__init__(f"turn {result.start_deg:.1f} -> {result.target_deg:.1f} deg stopped: {result.label()}")
        self.result = result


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
        self.last_turn: TurnResult | None = None
        self._turn_pending = False
        self._keep_object = False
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

    def station_theta(self, name: str) -> float:
        if name == FRONT:
            return 0.0
        if name in self.layout.names:
            return self.layout.station(name).theta
        raise ValueError(f"unknown station {name!r}; use one of {self.stations}")

    def reset(self, *, seed: int | None = None, options: dict | None = None):
        options = dict(options or {})
        turn_from = options.pop("turn_from", None)
        keep = bool(options.pop("keep_object", False))
        if turn_from is not None and self.start != "scratch":
            raise ValueError(f"turn_from needs start='scratch' (the arm starts at home); this env has {self.start!r}")
        if keep and (self.start != "scratch" or options.get("target_zone") is not None):
            raise ValueError("keep_object starts a pick from the world as it is: start='scratch', no target_zone")
        self.last_turn = None
        self._turn_pending = turn_from is not None
        self._keep_object = keep
        self.scene.arm_theta = self.station_theta(turn_from) if turn_from is not None else None
        try:
            return super().reset(seed=seed, options=options or None)
        finally:
            self.scene.arm_theta, self._turn_pending, self._keep_object = None, False, False

    def _reset_object(self, yaw_range: list[float] | None = None) -> None:
        """The live draw, or with ``keep_object`` (Phase 7: each command starts from the world the last one left)
        the world as it is: nothing rebuilt or moved, the arm wherever it stands (a ``turn_from`` turn first
        checks that it is at home), the block's start height taken where it rests now."""
        if not getattr(self, "_keep_object", False):
            super()._reset_object(yaw_range)
            return
        self._object_z0 = float(self.scene.object_state().position[2])

    def _reset_arm(self) -> None:
        if self._turn_pending:
            self._turn_pending = False
            self.last_turn = self.turn_to_station()
            if not self.last_turn.ok:
                raise TurnError(self.last_turn)
        super()._reset_arm()

    def turn_to_station(self, on_step=None) -> TurnResult:
        """``motion.turn_to`` from the home pose (at any joint-1 angle) to face the active station."""
        lim, home = self.layout.limits, self.cfg.robot.home_joints
        return turn_to(self.scene.world, home, home[0] + self.theta, self.layout.turn, lim.joint1_limit_deg,
                       lim.margin_deg, on_step)

    def rebase(self, name: str) -> None:
        """The arm has been turned about joint 1 from the current station to ``name`` (the swing): work in
        ``name``'s frame from now on.

        The adapters (scene, controller, camera with its masks, zones) switch to ``name``. Of the env's stored
        positions, the ones fixed in the world (pick spot, goal, a free-standing object estimate) are re-expressed
        in the new frame. The ones carried with the arm need nothing: turned with the station frame, a held
        block's offset from the hand, the hand's target and the wrist yaw keep their station-frame values. The
        commanded target is then the hand's measured position. ``reprime`` refreshes the estimate from the new
        station's camera once the arm has settled.
        """
        if self._zone is not None:
            raise ValueError("rebase with a target zone: the zone of the old station is not axis-aligned in the new "
                             "frame; set the target at the new station instead (Phase 6)")
        old = self.theta
        self.set_station(name)
        new = self.theta

        def move(v: np.ndarray) -> np.ndarray:
            v = np.asarray(v, float)
            out = to_station(to_world(np.r_[v, 0.0] if v.shape == (2,) else v, old), new)
            return out[:2] if v.shape == (2,) else out

        self._pick_xy = move(self._pick_xy)
        self._goal = move(self._goal)
        est = self.estimator
        if not est.attached:
            if est.position is not None:
                est.position = move(est.position)
            self._object_estimate = move(self._object_estimate)
        self._target = self.controller.ee_position()

    def reprime(self) -> None:
        """After a rebase, with the arm settled: one camera update from the new station (a held block's estimate
        follows the hand), and the commanded target at the hand."""
        if self.obs_source == "perception":
            self._update_estimate()
        self._target = self.controller.ee_position()

    def set_station(self, name: str) -> None:
        """Work at another station from the next ``reset`` on (the arm is put at home facing it).

        Between episodes. Mid-episode, after the swing has carried the arm there, use ``rebase``.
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
