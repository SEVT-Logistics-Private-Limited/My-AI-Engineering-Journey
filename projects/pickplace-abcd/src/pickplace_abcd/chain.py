"""The full chain (Phase 6): pick at station a, carry to station b, place in b's drop zone.

    pick     the release pick at a (``ABCDRelease.picker``: learned pick + recoveries, F2/F8)
    re-seat  the transport grasp (``reseat``, F9)
    swing    ``motion.swing`` to b, rebase to b's frame, hand-over above b's zone
    place    release (``place="planned"``): the live hybrid controller's planned place at b's zone centre, checked by
             the robot (camera, arm home) and redone at most 3 times (``ABCDRelease.place``: F4, F5). It starts
             from wherever the hand is, so it needs no trained start.
             Extra (``place="learned"``, not release): the live place skill and its supervisor from the hand-over,
             which the swing leaves inside the skill's trained start; the env scores it against b's zone. Only at
             the ``learned_stations`` (decision D5b: the learned controllers stay off the back stations).
    check    the block is at b and nowhere else: the live success rule (released low, fingers clear, at rest,
             upright, and with the planned place within ``place.goal_tolerance`` of the zone centre, which is
             inside the zone) plus simulator truth that its centre is in b's zone and in no other station's box.
             The robot's own view is recorded too: a search over all four cameras must see it at b only.

Every failure carries its stage label (``failures.Stage``); everything after the swing is ``place``.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
from pickplace.place_recovery import SupervisedPlace
from pickplace.task import spawn_region

from .failures import Stage
from .frames import to_station
from .motion import swing
from .pick import LOST_SIGHT
from .release import ABCDRelease, Episode
from .reseat import reseat
from .world import drop_zone

HOLD = np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float32)     # one env step that moves nothing, gripper closed


@dataclass
class ChainEpisode:
    pair: str
    seed: int
    place_mode: str
    outcome: str = "success"         # "success" or the failing stage's label
    reason: str = ""
    phase: str = ""                  # pick, reseat, swing, place, check
    pick_recoveries: list[str] = field(default_factory=list)
    reseat: dict = field(default_factory=dict)
    swing: dict = field(default_factory=dict)
    place: dict = field(default_factory=dict)
    replaces: list[str] = field(default_factory=list)
    let_go_retries: int = 0                                   # F10 (planned place)
    at_stations: list[str] = field(default_factory=list)     # simulator truth: whose box holds the block at the end
    seen_at: list[str] = field(default_factory=list)          # the robot's search over all four cameras
    seconds: float = 0.0

    def fail(self, stage: Stage | str, reason: str, phase: str) -> ChainEpisode:
        self.outcome, self.reason, self.phase = str(stage), reason, phase
        return self


class ABCDChain:
    """Run full-chain episodes on one ``StationPickPlaceEnv`` (camera or ground truth)."""

    def __init__(self, env, lift_model, place_model=None, on_step=None):
        self.env, self.cfg, self.layout = env, env.cfg, env.layout
        self.release = ABCDRelease(env, lift_model, on_step)
        self.place_policy = (lambda o: place_model.predict(o, deterministic=True)[0]) if place_model else None
        self.on_step = on_step

    def run(self, a: str, b: str, seed: int, place: str = "planned") -> ChainEpisode:
        if place not in ("planned", "learned") or (place == "learned" and self.place_policy is None):
            raise ValueError(f"place must be 'planned' or 'learned' (with a place model), not {place!r}")
        if place == "learned" and b not in self.layout.learned_stations:
            raise ValueError(f"the learned place runs only at {self.layout.learned_stations} (decision D5b), not {b}")
        t0 = time.perf_counter()
        ep = ChainEpisode(f"{a[-1]}>{b[-1]}", seed, place)
        try:
            return self._run(ep, a, b, seed, place)
        finally:
            ep.seconds = time.perf_counter() - t0

    def _run(self, ep: ChainEpisode, a: str, b: str, seed: int, place: str) -> ChainEpisode:
        self.env.set_station(a)
        obs, info = self.env.reset(seed=seed)
        return self.carry(ep, obs, info, b, place)

    def carry(self, ep: ChainEpisode, obs, info, b: str, place: str = "planned") -> ChainEpisode:
        """Everything after the env's reset at the pick station: pick, re-seat, swing to ``b``, place, check.

        The executor (Phase 7) calls this after its own reset (the world kept, a turn to the pick station)."""
        env, lay = self.env, self.layout
        picker = self.release.picker
        run = picker.run(obs, info)
        ep.pick_recoveries = list(run.recoveries) + list(picker.tips)
        if run.gave_up or not picker.done(run.info):
            reason = run.gave_up or "not held up"
            return ep.fail(Stage.PERCEPTION if reason == LOST_SIGHT else Stage.GRASP, reason, "pick")

        rs = reseat(env)
        ep.reseat = {"retries": rs.retries, "tips": rs.tips, "width_mm": 1000 * rs.width}
        if not rs.ok:
            return ep.fail(rs.stage, rs.reason, "reseat")

        sw = swing(env, b, lay.swing, lay.limits.joint1_limit_deg, lay.limits.margin_deg, on_step=self.on_step)
        ep.swing = {"rotate_deg": sw.rotate_deg, "max_slip_mm": 1000 * sw.max_slip_m, "phase": sw.phase,
                    "peak_speed_deg_s": sw.peak_speed_deg_s, "shortest_deg": sw.shortest_deg, "long_way": sw.long_way}
        if not sw.ok:
            return ep.fail(sw.stage, sw.reason, f"swing {sw.phase}")

        zone = drop_zone(lay, lay.station(b))
        if place == "planned":
            done = self._planned_place(ep, run, zone)
        else:
            done = self._learned_place(ep, zone)
        if not done:
            return ep
        return self._final_check(ep, b, zone)

    # ------------------------------------------------------------------ place at b
    def _planned_place(self, ep: ChainEpisode, run, zone) -> bool:
        env = self.env
        placed = self.release.place(run, np.asarray(zone.center, float), np.asarray(env._pick_xy, float),
                                    Episode("success"))
        ep.replaces = list(placed.replaces)
        ep.let_go_retries = placed.let_go_retries
        ep.pick_recoveries += list(placed.pick_recoveries)
        r = placed.result
        if r is not None:
            ep.place = {"outcome": r.outcome.value, "distance_to_goal_mm": 1000 * r.distance_to_goal,
                        "tilt_deg": float(np.degrees(r.tilt)), "release_height_mm":
                        None if r.release_height is None else 1000 * r.release_height,
                        "camera_goal_error_mm": 1000 * r.camera_goal_error}
        if placed.gave_up or r is None or not r.success:
            ep.fail(Stage.PLACE, placed.gave_up or (r.outcome.value if r else "no place"), "place")
            return False
        return True

    def _learned_place(self, ep: ChainEpisode, zone) -> bool:
        """The place skill from the hand-over (not release): goal = b's zone centre, the env's rule with b's zone."""
        env = self.env
        env._goal = np.r_[zone.center, self.cfg.object.size / 2]
        env._zone = zone
        obs, _, _, _, info = env.step(HOLD)
        placer = SupervisedPlace(env, self.release.picker.policy, self.place_policy,
                                 self.cfg.place.rl.max_episode_steps)
        run = placer.run(obs, info)
        ep.replaces = list(run.recoveries)
        info = run.info
        ep.place = {"outcome": info["outcome"], "distance_to_goal_mm": 1000 * info["distance_to_goal"],
                    "tilt_deg": float(np.degrees(info["tilt"])), "kept_closed": placer.kept_closed}
        if run.gave_up or not info.get("is_success"):
            ep.fail(Stage.PLACE, run.gave_up or info["outcome"], "place")
            return False
        return True

    # ------------------------------------------------------------------ the block is at b and nowhere else
    def _final_check(self, ep: ChainEpisode, b: str, zone) -> ChainEpisode:
        env, lay = self.env, self.layout
        world = env.scene.world.object_state().position
        box = spawn_region(self.cfg)
        ep.at_stations = [s.name for s in lay.stations if box.contains(to_station(world, s.theta)[:2])]
        in_zone = zone.contains(to_station(world, lay.station(b).theta)[:2])
        ep.seen_at = list(env.cameras.find().seen_at)
        if ep.at_stations != [b] or not in_zone:
            return ep.fail(Stage.PLACE, f"block at {ep.at_stations or 'no station'}, in {b}'s zone: {in_zone}",
                           "check")
        if ep.seen_at != [b]:
            return ep.fail(Stage.PERCEPTION, f"the search sees the block at {ep.seen_at or 'no station'}", "check")
        ep.phase = "done"
        return ep
