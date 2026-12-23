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
    manual   {"on", ...}                                    manual control: started, its status when it changes
                                                            (gripper, speed, holding, ...), a message, or ended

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

from ..motion import choose_turn

STATION_LETTERS = "ABCD"
STATE_DIGITS = 4                  # 0.1 mm, ~0.01 degrees: the live viewer's precision
LIFT_MARGIN = 0.03                # the block counts as picked once its centre is this far above resting
REST_DITHER = 2.5 * 10 ** -STATE_DIGITS   # driving: a pose change below this is the arm at rest jittering
REST_RESEND_TICKS = 24            # driving at rest: the poses once a second all the same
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

    def __init__(self, inner, on_answer: Callable[[Any, dict], None]):
        self.inner, self.on_answer = inner, on_answer

    def plan(self, request: dict):
        answer = self.inner.plan(request)
        self.on_answer(answer, request)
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
        self.manual = None                            # a ManualControl while someone drives
        self._manual_key: tuple | None = None
        self._last_poses: dict | None = None
        self._last_pose_tick = 0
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

    def _go_on_from_now(self) -> None:
        """After a wait (the planner thinks for up to 5 s) the next tick is due now, not back when the wait began: the
        motion would otherwise be shown several times too fast until it had caught up (F26)."""
        now = math.ceil((time.monotonic() - self.clock0) / self.period)
        if self._base + self._k < now:
            self._base = now + 2 - self._k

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

    def turn_between(self, source: str | None, destination: str | None) -> dict[str, Any] | None:
        """Which way the swing will turn from ``source`` to ``destination`` (``motion.choose_turn``, the rule the swing
        itself uses), for the page: the long way round is said, never left to look like a mistake."""
        lay = self.env.layout
        st = {s.name: s for s in lay.stations}
        if source not in st or destination not in st or source == destination:
            return None
        q_max = math.radians(lay.limits.joint1_limit_deg - lay.limits.margin_deg)
        a, b = st[source], st[destination]
        t = choose_turn(a.theta, a.theta, b.theta, q_max)
        return {"from": source, "to": destination, "long_way": t.long_way,
                "deg": None if t.delta is None else round(abs(math.degrees(t.delta))),
                "shortest_deg": round(abs(math.degrees(t.shortest))), "why": t.why}

    def _on_answer(self, answer, request: dict | None = None) -> None:
        body = {"source": answer.source, "detail": answer.detail, "seconds": round(answer.seconds, 3)}
        if answer.plan is None:
            self.emit("plan", {**body, "steps": [], "error_code": answer.error_code,
                               "message": answer.body.get("error", {}).get("message", "")})
            return
        self._go_on_from_now()
        self._steps = [{k: v for k, v in s.items() if k in ("action", "object_id", "station")} | {"status": "pending"}
                       for s in answer.plan["steps"]]
        source = next((o.get("current_station") for o in (request or {}).get("scene", {}).get("objects", [])), None)
        place = next((st.get("station") for st in self._steps if st.get("action") == "PLACE"), None)
        self.emit("plan", {**body, "steps": self._steps, "confidence": answer.plan.get("confidence"),
                           "turn": self.turn_between(source, place)})
        self._set_step(0, "done")                     # FIND: the search ran before the planner was asked
        self._set_step(1, "running")

    def run(self, text: str, command_id: int | None = None, seed: int | None = None) -> dict[str, Any]:
        """One command, start to end; returns the ``result`` payload (also emitted). ``seed`` as in ``new_block``."""
        self.commands += 1
        self._steps, self._step = [], -1
        self.seed = int(seed) if seed is not None else self.seed + 1
        self.emit("command", {"id": command_id, "text": text})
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
            "robot_seconds": round(self._k * self.period, 2) if res.moved else 0.0,     # without waiting for the planner
            "seed": self.seed, "moved": bool(res.moved),
            "at_stations": (res.chain or {}).get("at_stations"), "seen_at": (res.chain or {}).get("seen_at"),
        }
        self.emit("result", result)
        if not ok and res.moved:
            # Stopped after moving: the world is not a clean start. Recover by starting over, and say so.
            self.new_block(reason="reset after a stop")
        return result

    # -------------------------------------------------------------- manual control
    @property
    def driving(self) -> bool:
        return self.manual is not None and self.manual.active

    def _manual_status(self, status, message: str | None = None, refused: bool = False, force: bool = False) -> None:
        """The status when what the page shows changes (not the hand position: the 3D view shows that)."""
        d = status.to_dict()
        key = tuple(d[k] for k in ("station", "gripper_closed", "speed", "holding", "touching", "lifted", "clamped",
                                   "mode", "goal"))
        if force or message is not None or key != self._manual_key:
            self._manual_key = key
            self.emit("manual", {"on": True, **d, "message": message, "refused": refused})

    def _manual_ended(self, payload: dict, reset: str | None) -> None:
        stats = self.manual.stats() if self.manual is not None else {}
        self.manual, self._manual_key = None, None
        self.emit("manual", {"on": False, **payload, "stats": stats})
        if reset is not None:
            self.new_block(reason=reset)

    def drive_start(self) -> bool:
        """Hand the arm to a person: face the block's station, hand above its box. False: it could not start (the
        reason is emitted and the world reset)."""
        from ..manual import ManualControl, ManualError

        if self.manual is not None:
            raise RuntimeError("manual control is already active")
        self.manual = ManualControl(self.env, self.executor, on_motion=self._motion_tick)
        try:
            with self._tap():
                status = self.manual.start()
        except ManualError as e:
            self._manual_ended({"stopped": e.stage, "reason": e.reason}, "reset after manual control stopped")
            return False
        self._last_poses = None
        self._manual_status(status, message="You have the controls", force=True)
        return True

    def drive_tick(self, held=(), events=(), view: float | None = None) -> bool:
        """One manual control tick at the wall clock's next tick. False: manual control stopped (limit)."""
        from ..manual import ManualError

        tick = self.wall_tick()
        if self.pace:
            delay = self.clock0 + tick * self.period - time.monotonic()
            if delay > 0:
                time.sleep(delay)
        try:
            status = self.manual.tick(held, events, view=view)
        except ManualError as e:
            self._emit_drive_state(max(tick, self.last_tick + 1), always=True)
            self._manual_ended({"stopped": e.stage, "reason": e.reason}, "reset after manual control stopped")
            return False
        self._emit_drive_state(max(tick, self.last_tick + 1))    # after any assist ticks inside this one
        self._manual_status(status, message=status.message, refused=status.refused)
        return True

    def _motion_tick(self) -> None:
        """A tick of an automatic motion inside a manual tick (the let-go assist): paced and shown like any other."""
        tick = self.wall_tick()
        if self.pace:
            delay = self.clock0 + tick * self.period - time.monotonic()
            if delay > 0:
                time.sleep(delay)
        self._emit_drive_state(tick, always=True)

    def _emit_drive_state(self, tick: int, always: bool = False) -> None:
        """Poses when they moved by more than the rounding's dither, and at least once a second (an arm at rest
        sends ~1 state a second, not 24)."""
        self.last_tick = tick
        poses = self.poses()
        last = self._last_poses
        moved = last is None or tick - self._last_pose_tick >= REST_RESEND_TICKS or max(
            abs(a - b) for new, old in zip((*poses["links"], poses["cube_pose"]), (*last["links"], last["cube_pose"]))
            for a, b in zip(new, old)) > REST_DITHER
        if always or moved:
            self._last_poses, self._last_pose_tick = poses, tick
            self.emit("state", {"tick": tick, **poses})

    def drive_go(self, station: str) -> bool:
        """Carry the held block to ``station``, or turn there empty-handed. False: manual control stopped."""
        from ..manual import ManualError

        try:
            with self._tap():
                moved, message = self.manual.go_to(station)
        except ManualError as e:
            self._manual_ended({"stopped": e.stage, "reason": e.reason}, "reset after manual control stopped")
            return False
        self._last_poses = None
        self._manual_status(self.manual.status(), message=message, refused=not moved)
        return True

    def drive_stop(self, force: bool = False, reason: str = "handed back") -> bool:
        """Hand back to typed commands. False: refused (the block is in the gripper, or the arm is between
        stations; not forced), still driving."""
        from ..manual import ManualError

        try:
            with self._tap():
                res = self.manual.finish(force)
        except ManualError as e:                       # a forced hand-back's glide onto a station stopped
            self._manual_ended({"stopped": e.stage, "reason": e.reason, "forced": force},
                               "reset after manual control stopped")
            return True
        if not res.ok and self.manual.active:
            self._manual_status(self.manual.status(), message=res.reason, refused=True)
            return False
        payload = {"reason": reason, "forced": force, "block_at": res.block_at}
        if res.ok:
            self.block_at = res.block_at
            self._manual_ended(payload, None)
        else:
            self._manual_ended({**payload, "reset": res.reason}, f"reset after manual control: {res.reason}")
        return True

    def close(self) -> None:
        self.planner.close()
        self.env.close()


__all__ = ["DemoSim", "SEED_BASE", "load_lift", "scene_description"]
