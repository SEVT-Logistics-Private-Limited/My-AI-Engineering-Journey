"""The demo's simulation: the release configuration (camera mode, release switches on, block at any yaw) behind a
small event API, paced to real time for the browser.

``DemoSim(emit)`` owns one ``StationPickPlaceEnv`` and its ``ABCDExecutor``; the block stays where the last command
left it, as in ``scripts/run_task.py``. It reports through ``emit(kind, payload)``:

    state    {"tick", "links", "cube_pose"}                 every control tick (24 Hz) while the arm moves
    command  {"id", "text"}                                 a command started
    plan     {"steps", "source", "detail", "seconds", ...}  the planner's checked answer (or its refusal)
    step     {"index", "status"}                            running | done | failed, from the plan's FIND PICK PLACE END
    result   {"outcome", "stage", "reason", ...}            how the command ended (``outcome`` "success" or a stage)
    block    {"station", "reason"}                          where the block is now (new block, reset after a stop)

Ticks follow the wall clock (``tick = elapsed / period``), so a page that idles between commands keeps interpolating
smoothly when the next one starts; with ``pace`` the simulation waits for the clock (it runs ~8x faster than real
time). ``pace=False`` runs flat out (tests and the demo gate).

The trained pick policy runs on the numpy runtime the live demo uses (``agent.MlpActor``, no torch in the image);
``policy="sb3"`` loads the checkpoint the release gates ran instead.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from typing import Any

import numpy as np

STATION_LETTERS = "ABCD"
STATE_DIGITS = 4                  # 0.1 mm, ~0.01 degrees: the live viewer's precision
LIFT_MARGIN = 0.03                # the block counts as picked once its centre is this far above resting
SEED_BASE = 1_000_000             # demo sessions: outside every reserved seed range (tuning, gates, mixed run)

Emit = Callable[[str, dict], None]


class _Predict:
    """``agent.MlpActor`` behind SB3's ``predict``, as the live evaluation's numpy runtime."""

    def __init__(self, actor):
        self.actor = actor

    def predict(self, obs, deterministic: bool = True):
        return self.actor(np.asarray(obs)), None


def load_lift(policy: str = "numpy"):
    """The release configuration and the trained pick policy. Refuses to start without the release switches."""
    from pickplace.config import load_config, project_path

    cfg = load_config()
    if not (cfg.rl.pick_recovery and cfg.rl.align_wrist and cfg.perception.occlusion_check):
        raise RuntimeError("the release switches (pick_recovery, align_wrist, occlusion_check) must be on")
    if policy == "numpy":
        from pickplace.agent import MlpActor

        return cfg, _Predict(MlpActor.load(str(project_path("models/sac_picklift.npz"))))
    if policy == "sb3":
        from ..data.runs import load_lift as load_sb3

        return load_sb3()
    raise ValueError(f"policy must be 'numpy' or 'sb3', not {policy!r}")


def _pose(pos, orn) -> list[float]:
    return [round(float(x), STATE_DIGITS) for x in (*pos, *orn)]


def scene_description(env, cfg) -> dict[str, Any]:
    """What the page draws itself: the live viewer's ``scene`` fields plus the four stations."""
    from pickplace.teleop import VIEW_FAR, VIEW_NEAR, VISUAL_LINKS

    from ..frames import to_world

    fr = env.layout.frame
    stations = []
    for s in env.layout.stations:
        x0, x1 = fr.object_x
        y0, y1 = fr.object_y
        corners = [to_world((x, y), s.theta) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        label = to_world((x1 + 0.07, 0.0), s.theta)
        stations.append({
            "name": s.name, "letter": s.name[-1], "angle_deg": s.angle_deg, "rgba": list(s.rgba),
            "box": [[round(float(c[0]), 4), round(float(c[1]), 4)] for c in corners],
            "drop": {"center": [round(float(v), 4) for v in to_world(fr.drop_center, s.theta)[:2]],
                     "size": list(fr.drop_size), "yaw": round(s.theta, 6)},
            "label": [round(float(label[0]), 4), round(float(label[1]), 4)],
        })
    return {
        "model": "live/models/panda.glb",
        "links": list(VISUAL_LINKS),
        "cube": {"size": cfg.object.size, "rgba": list(cfg.object.color_rgba)},
        "goal": None,
        "zones": [],                                  # drawn by the page, turned to each station (viewer zones are not)
        "workspace": {"x": [0.0, 0.0], "y": [0.0, 0.0]},
        # From the front and high: no station lies straight behind the arm (B and C are 50 degrees off that line).
        "camera": {"eye": [1.45, 0.0, 1.50], "target": [-0.05, 0.0, 0.0], "fov_deg": 42.0,
                   "near": VIEW_NEAR, "far": VIEW_FAR},
        "period_s": cfg.sim.time_step * cfg.sim.control_substeps,
        "stations": stations,
    }


class _EmittingPlanner:
    """The executor's planner client, reporting each checked answer as it arrives."""

    def __init__(self, inner, on_answer: Callable[[Any], None]):
        self.inner, self.on_answer = inner, on_answer

    def plan(self, request: dict):
        answer = self.inner.plan(request)
        self.on_answer(answer)
        return answer

    def __getattr__(self, name: str):
        return getattr(self.inner, name)


class DemoSim:
    def __init__(self, emit: Emit, planner_url: str | None = None, pace: bool = True, policy: str = "numpy",
                 seed: int | None = None, lift=None):
        from ..env import StationPickPlaceEnv
        from ..executor import ABCDExecutor
        from ..planning.client import PlannerClient

        self.emit, self.pace = emit, pace
        self.cfg, model = lift if lift is not None else load_lift(policy)
        self.env = StationPickPlaceEnv(self.cfg, station="STATION_A", obs_source="perception",
                                       object_yaw_range=self.cfg.object.yaw_range)
        self.planner = PlannerClient(planner_url)
        self.planner_url = planner_url
        # With a planner service, it reads the sentence (Phase 9, spec v2.1); else the robot's rule reading does.
        self.executor = ABCDExecutor(self.env, model, _EmittingPlanner(self.planner, self._on_answer),
                                     reader="planner" if planner_url else "robot")
        self.period = self.cfg.sim.time_step * self.cfg.sim.control_substeps
        self.clock0 = time.monotonic()
        self.last_tick = 0
        self._base = self._k = 0
        self._links: tuple[list[float], list[int]] | None = None
        self._rest_z = self.cfg.object.size / 2
        self._steps: list[dict] = []
        self._step = -1
        self.seed = SEED_BASE + (int(seed) if seed is not None else int(np.random.default_rng().integers(1_000_000)))
        self.block_at: str | None = None
        self.commands = 0
        self.scene = scene_description(self.env, self.cfg)

    # -------------------------------------------------------------- world
    def poses(self) -> dict[str, Any]:
        """World poses for the viewer (URDF link frames, ``VISUAL_LINKS`` order) and the block, like the live
        session's ``poses``: the base is fixed, so its pose and the link indices are looked up once."""
        import pybullet as p
        from pickplace.teleop import VISUAL_LINKS

        scene = self.env.scene
        c, robot = scene.client, scene.robot_id
        if self._links is None:
            by_name = {p.getJointInfo(robot, j, physicsClientId=c)[12].decode(): j
                       for j in range(p.getNumJoints(robot, physicsClientId=c))}
            com_pos, com_orn = p.getBasePositionAndOrientation(robot, physicsClientId=c)
            info = p.getDynamicsInfo(robot, -1, physicsClientId=c)
            pos, orn = p.multiplyTransforms(com_pos, com_orn, *p.invertTransform(info[3], info[4]))
            self._links = (_pose(pos, orn), [by_name[name] for name in VISUAL_LINKS[1:]])
        base, indices = self._links
        states = p.getLinkStates(robot, indices, computeForwardKinematics=1, physicsClientId=c)
        cube_pos, cube_orn = p.getBasePositionAndOrientation(scene.object_id, physicsClientId=c)
        return {"links": [base] + [_pose(st[4], st[5]) for st in states], "cube_pose": _pose(cube_pos, cube_orn)}

    def wall_tick(self) -> int:
        return max(self.last_tick + 1, math.ceil((time.monotonic() - self.clock0) / self.period))

    def heartbeat(self) -> None:
        """The current poses at the current wall tick: new pages see the world, idle pages stay in step."""
        self.last_tick = self.wall_tick()
        self.emit("state", {"tick": self.last_tick, **self.poses()})

    def _tap(self):
        from ..data.tap import CommandTap

        self._base, self._k = self.wall_tick() + 2, 0      # two ticks of slack: the first state is never late
        return CommandTap(self.env.scene.client, on_tick=self._on_tick)

    def _on_tick(self) -> None:
        self._k += 1
        tick = self._base + self._k
        if self.pace:
            delay = self.clock0 + tick * self.period - time.monotonic()
            if delay > 0:
                time.sleep(delay)
        self.last_tick = tick
        state = self.poses()
        self.emit("state", {"tick": tick, **state})
        if self._step == 1 and state["cube_pose"][2] > self._rest_z + LIFT_MARGIN:
            self._set_step(1, "done")
            self._set_step(2, "running")

    def new_block(self, start: str | None = None, reason: str = "new", seed: int | None = None) -> str:
        """A fresh world: the block at ``start`` (default: drawn from the seed), the arm at home. ``seed``: an exact
        seed (the demo gate); else the next of the session's."""
        self.seed = int(seed) if seed is not None else self.seed + 1
        with self._tap():
            self.block_at = self.executor.new_session(self.seed, start)
        self.emit("block", {"station": self.block_at, "reason": reason})
        return self.block_at

    # -------------------------------------------------------------- commands
    def _set_step(self, index: int, status: str) -> None:
        if 0 <= index < len(self._steps):
            self._steps[index]["status"] = status
            self._step = index if status == "running" else self._step
            self.emit("step", {"index": index, "status": status})

    def _on_answer(self, answer) -> None:
        body = {"source": answer.source, "detail": answer.detail, "seconds": round(answer.seconds, 3)}
        if answer.plan is None:
            self.emit("plan", {**body, "steps": [], "error_code": answer.error_code,
                               "message": answer.body.get("error", {}).get("message", "")})
            return
        self._steps = [{k: v for k, v in s.items() if k in ("action", "object_id", "station")} | {"status": "pending"}
                       for s in answer.plan["steps"]]
        self.emit("plan", {**body, "steps": self._steps, "confidence": answer.plan.get("confidence")})
        self._set_step(0, "done")                     # FIND: the search ran before the planner was asked
        self._set_step(1, "running")

    def run(self, text: str, command_id: int | None = None, seed: int | None = None) -> dict[str, Any]:
        """One command, start to end; returns the ``result`` payload (also emitted). ``seed`` as in ``new_block``."""
        self.commands += 1
        self._steps, self._step = [], -1
        self.seed = int(seed) if seed is not None else self.seed + 1
        self.emit("command", {"id": command_id, "text": text})
        start_tick = self.wall_tick()
        with self._tap():
            res = self.executor.command(text, self.seed)
        ok = res.ok
        if ok:
            self.block_at = res.destination
            for i in range(self._step if self._step >= 0 else 0, len(self._steps)):
                self._set_step(i, "done")
        elif self._step >= 0:
            self._set_step(self._step, "failed")
        stage = None if ok else str(res.outcome)
        result = {
            "id": command_id, "text": text, "outcome": "success" if ok else "stopped", "stage": stage,
            "refused": bool(not ok and not res.moved), "reason": res.reason, "phase": res.phase,
            "found_at": res.found_at, "destination": res.destination, "block_at": self.block_at,
            "answer_source": res.answer_source, "answer_detail": res.answer_detail, "error_code": res.error_code,
            "confidence": res.confidence, "seconds": round(res.seconds, 2),
            "robot_seconds": round((self.last_tick - start_tick) * self.period, 2) if res.moved else 0.0,
            "seed": self.seed, "moved": bool(res.moved),
            "at_stations": (res.chain or {}).get("at_stations"), "seen_at": (res.chain or {}).get("seen_at"),
        }
        self.emit("result", result)
        if not ok and res.moved:
            # Stopped after moving: the world is not a clean start. Recover by starting over, and say so.
            self.new_block(reason="reset after a stop")
        return result

    def close(self) -> None:
        self.planner.close()
        self.env.close()


__all__ = ["DemoSim", "SEED_BASE", "load_lift", "scene_description"]
