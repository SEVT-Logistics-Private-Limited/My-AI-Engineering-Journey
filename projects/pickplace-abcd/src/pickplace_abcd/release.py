"""The ABCD release episode: the live hybrid controller (learned pick, scripted place) with a pick check and a
place check, each followed by recovery (failures F2 and F4, docs/failures.md).

The live hybrid loop (``scripts/evaluate.py: evaluate_place_hybrid``) places once and reports the result. Its rare
misses all start with a cube held tilted (fingers on two edges, or a wide hold with the cube tipped 30-40 degrees):
set down like that, the cube lands on an edge or a corner, slips out of the fingers on the way down, or stops off
the goal. This episode adds:

* **Pick check** (``pick.ABCDPick``): an edge-to-edge hold is put down and picked again before the carry.
* **Place check**, from what a real arm knows, never simulator state:
  - the grasp was lost on the way (the live place aborts with ``dropped_in_transit``);
  - the camera, with the arm home, does not see the cube, sees it off the goal (by more than the goal tolerance
    less ``GOAL_MARGIN`` for the camera's error, as the live ``SupervisedPlace`` judges it), or sees its top higher
    than a flat cube's (``FLAT_Z_MARGIN``): it is resting on an edge or a corner.
* **Recovery**: back off, look, pick it up again (with the pick check) and place it again, at most
  ``MAX_REPLACES`` times. Each re-place is recorded with its reason, so nothing fails silently.

The success rule (simulator truth, as in every live evaluation) only scores the episode; it never steers it.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from pickplace.pick_recovery import PickRun, drive, held_up
from pickplace.pipeline import Outcome, PickPlacePipeline, PickPlaceResult, PickResult
from pickplace.place_recovery import GOAL_MARGIN, MAX_REPLACES

from .pick import ABCDPick

# A flat cube's top is seen at its size (centre estimate size/2, camera error about 2 mm); on an edge or a corner
# it stands at least 8 mm higher (a 40 mm cube at 15 degrees: 9 mm; on an edge: 17 mm).
FLAT_Z_MARGIN = 0.006

DROPPED, NOT_SEEN, OFF_GOAL, NOT_FLAT = "dropped", "not seen", "off goal", "not flat"


def check_place(result: PickPlaceResult, cfg) -> str | None:
    """None if the place looks done to the robot, else why it must be placed again (or ``PLACE_UNREACHABLE``,
    which no retry can fix)."""
    if result.outcome is Outcome.PLACE_UNREACHABLE:
        return Outcome.PLACE_UNREACHABLE.value
    if result.outcome is Outcome.DROPPED_IN_TRANSIT:          # set only by the grasp-lost abort, never by scoring
        return DROPPED
    if result.camera_position is None:
        return NOT_SEEN
    if result.camera_goal_error > float(cfg.place.goal_tolerance) - GOAL_MARGIN:
        return OFF_GOAL
    if float(result.camera_position[2]) > float(cfg.object.size) / 2 + FLAT_Z_MARGIN:
        return NOT_FLAT
    return None


@dataclass
class Episode:
    outcome: str
    result: PickPlaceResult | None = None
    pick_recoveries: list[str] = field(default_factory=list)
    replaces: list[str] = field(default_factory=list)         # why each re-place happened
    gave_up: str = ""
    steps: int = 0


class ABCDRelease:
    """Run one release episode on a ``PickPlaceEnv`` (live or station): pick, place, check, recover."""

    def __init__(self, env, model, on_step: Callable[[], None] | None = None, max_steps: int | None = None):
        if not env.cfg.rl.pick_recovery:
            raise ValueError("the ABCD release extends the live supervised pick: set rl.pick_recovery")
        self.env, self.cfg = env, env.cfg
        self.on_step = on_step or (lambda: None)
        policy = lambda o: model.predict(o, deterministic=True)[0]       # noqa: E731
        steps = max_steps or env.cfg.rl.max_episode_steps
        self.picker = ABCDPick(env, policy, held_up(env), steps, self.on_step)
        self.placer = PickPlacePipeline(env.scene, env.camera, on_step=self.on_step, controller=env.controller)

    def run(self, obs: np.ndarray, info: dict) -> Episode:
        run = self.picker.run(obs, info)
        ep = Episode("pick_failed", pick_recoveries=list(run.recoveries), steps=run.steps)
        if run.gave_up or not held_up(self.env)(run.info):
            ep.gave_up = run.gave_up or "not held up"
            return ep
        goal, pick_xy = np.asarray(info["goal"][:2], float), np.asarray(run.info["pick_xy"], float)
        while True:
            result = PickPlaceResult(Outcome.SUCCESS, PickResult(Outcome.SUCCESS), goal, pick_xy)
            result = self.placer.place(goal, result, yaw=self.env.wrist_yaw)    # carry at the yaw it picked with
            ep.result, ep.outcome = result, result.outcome.value
            reason = check_place(result, self.cfg)
            if reason is None:
                return ep
            if reason == Outcome.PLACE_UNREACHABLE.value:
                ep.gave_up = reason
                return ep
            if len(ep.replaces) >= MAX_REPLACES:
                ep.gave_up = f"{reason} after {MAX_REPLACES} re-places"
                return ep
            ep.replaces.append(reason)
            run = self._repick(run, ep)
            if run is None:
                return ep

    def _repick(self, last: PickRun, ep: Episode) -> PickRun | None:
        """Back off and look (the env steps again, so the observation is fresh), then pick with the pick check and
        a fresh recovery budget. None (with ``ep`` labelled) if the cube is not held up again."""
        run = PickRun(last.obs, last.info, last.steps)
        seen = drive(self.env, self.picker.back_off_and_look(run), self.on_step)
        if seen:
            drive(self.env, self.picker.steps(run), self.on_step)
        ep.pick_recoveries += [f"re-pick {r}" for r in run.recoveries]
        ep.steps = run.steps
        if not seen or run.gave_up or not held_up(self.env)(run.info):
            ep.outcome = "pick_failed"
            ep.gave_up = "re-pick: " + ("lost sight of the cube" if not seen else run.gave_up or "not held up")
            return None
        return run


def evaluate_release(cfg, make_env: Callable[..., object], model, obs_source: str, episodes: int, seed: int,
                     random_yaw: bool, make_recorder: Callable[[object], Callable[[], None]] | None = None,
                     edge_goals: bool = False) -> list[dict]:
    """The live ``evaluate_place_hybrid`` with ``ABCDRelease``: same env arguments, seeds and record fields, plus
    ``pick_recoveries``, ``replaces`` and ``gave_up``. ``make_env(cfg, **kwargs)`` builds the env;
    ``make_recorder(env)`` returns the per-tick callback (the live ``FrameRecorder`` slot)."""
    env = make_env(cfg, obs_source=obs_source, edge_goals=edge_goals,
                   object_yaw_range=cfg.object.yaw_range if random_yaw else None)
    rec = make_recorder(env) if make_recorder else (lambda: None)
    release = ABCDRelease(env, model, rec)
    records = []
    try:
        for ep_i in range(episodes):
            t0 = time.time()
            obs, info = env.reset(seed=seed + ep_i)
            rec()
            ep = release.run(obs, info)
            r = ep.result
            records.append({
                "episode": ep_i, "outcome": ep.outcome, "seconds": time.time() - t0, "steps": ep.steps,
                "distance_to_goal": r.distance_to_goal if r else float("nan"),
                "distance_moved": r.distance_moved if r else float("nan"),
                "tilt": r.tilt if r else float("nan"),
                "camera_error": r.camera_error if r else float("nan"),
                "camera_goal_error": r.camera_goal_error if r else float("nan"),
                "camera_z": float(r.camera_position[2]) if r is not None and r.camera_position is not None
                else float("nan"),
                "pick_recoveries": ep.pick_recoveries, "replaces": ep.replaces, "gave_up": ep.gave_up,
            })
    finally:
        env.close()
    return records
