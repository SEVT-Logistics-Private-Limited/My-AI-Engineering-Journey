"""The simulation worker: one process per session, ticking at the control rate.

PyBullet stepping and its CPU renderer hold the interpreter for 10-60 ms per
tick; in the web server's process they would freeze every connection. A
separate process keeps the server responsive, contains crashes, and gives each
session its own CPU.

Loop, every control period (1/24 s):
    drain browser messages -> TeleopSession.tick() -> on frame ticks: render,
    encode JPEG -> put_latest(frames) -> put_latest(states)

Frames are rendered only while someone watches the video stream; a 3D view
draws the scene in the browser from the world poses each state then carries.
While the AI drives ("Watch the AI", ``TeleopSession``'s autopilot) and someone
has the page's robot-camera inset open, the frames its detector sees go out a
few times a second (``autopilot.camera_fps``) on their own latest-only queue.

Queues to the server keep only the newest item ("latest only, never queued"):
a slow consumer gets fewer frames, never a growing delay. Episode ends,
metrics and errors go through an ordinary queue, since none may be dropped.

Scheduling catches up instead of skipping: a render longer than one 41.7 ms
tick is absorbed by the render-free tick after it, so simulated time stays at
24 Hz. Only when the loop falls more than ``MAX_LAG_TICKS`` behind does it skip
ahead, and that counts as an overrun. To keep it from happening, frames shrink
(``shrink``) while rendering takes more than ``RENDER_BUDGET`` of a frame's
period: a slow CPU gets a smaller picture, never slow motion. Nobody
watching the video (``("watchers", {"video": 0, "3d": n})``): no rendering at all.
On a tick where the AI's camera took its picture (~40 ms on a CPU), the frame
waits for the next tick: one heavy job per tick keeps the 24 Hz.
"""

from __future__ import annotations

import contextlib
import dataclasses
import multiprocessing as mp
import os
import queue
import signal
import statistics
import threading
import time
import traceback
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

from ..config import Config
from ..planning.spec import parse_steps
from ..teleop import TeleopSession, make_sim, resolve_renderer
from .ws_input import WebSocketInput

MAX_LAG_TICKS = 2
METRICS_PERIOD_S = 10.0
RENDER_BUDGET = 0.7        # share of a frame's period that rendering may take
BUDGET_WINDOW = 24         # frames per check of the render time
MIN_FRAME_WIDTH = 240
CAMERA_JPEG_QUALITY = 80   # the robot camera's 320x240 frames: ~7 KB each, sharp enough to read the overlay


def encode_jpeg(rgb: np.ndarray, quality: int) -> bytes:
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return buf.tobytes()


def put_latest(q: Any, item: Any, wait_s: float = 0.02) -> bool:
    """Replace whatever is waiting in a size-1 queue with ``item``.

    A multiprocessing queue hands items to a feeder thread, so right after a put
    ``get_nowait`` can report empty while the queue is full; taking the old item
    out that way silently dropped the *newer* one. Instead: put; if full, wait
    briefly to take the old item out (it is queued or in flight), then put again.
    """
    try:
        q.put_nowait(item)
        return True
    except queue.Full:
        pass
    with contextlib.suppress(queue.Empty):   # empty: the consumer took it meanwhile
        q.get(timeout=wait_s)
    try:
        q.put_nowait(item)
        return True
    except queue.Full:              # lost a race twice: skip this item; the next one replaces it
        return False


def shrink(size: tuple[int, int]) -> tuple[int, int] | None:
    """The next smaller frame (85% per side, same aspect, width a multiple of 8), or None at the minimum."""
    w, h = size
    nw = int(round(w * 0.85 / 8)) * 8
    return None if nw < MIN_FRAME_WIDTH else (nw, int(round(nw * h / w)))


def _quiet_stdout() -> None:
    """Send this process's C-level stdout (PyBullet and EGL banners) to /dev/null; errors still reach stderr."""
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, 1)
        os.close(devnull)
    except OSError:
        pass


def frame_interval(cfg: Config) -> int:
    """Render on every n-th control tick to stream at ``remote.stream_fps``."""
    control_hz = 1.0 / (cfg.sim.time_step * cfg.sim.control_substeps)
    return max(1, int(round(control_hz / cfg.remote.stream_fps)))


@dataclass
class TickMetrics:
    """Per-tick timings for the operations log (remote phase 9)."""

    step_ms: list[float] = field(default_factory=list)
    render_ms: list[float] = field(default_factory=list)
    encode_ms: list[float] = field(default_factory=list)
    ticks: int = 0
    late: int = 0          # started after their slot but caught up
    overruns: int = 0      # fell more than MAX_LAG_TICKS behind: skipped ahead, simulated time lost
    frames: int = 0

    def summary(self, seconds: float) -> dict[str, Any]:
        def stats(v: list[float]) -> dict[str, float]:
            return {"p50": round(statistics.median(v), 2), "p95": round(float(np.percentile(v, 95)), 2)} if v else {}
        out = {"ticks": self.ticks, "fps": round(self.frames / seconds, 1) if seconds > 0 else 0.0,
               "late_pct": round(100 * self.late / max(1, self.ticks), 1),
               "overrun_pct": round(100 * self.overruns / max(1, self.ticks), 2),
               "step_ms": stats(self.step_ms), "render_ms": stats(self.render_ms), "encode_ms": stats(self.encode_ms)}
        self.__init__()
        return out


def _make_session(sim: Any, inp: WebSocketInput, cfg: Config, period: float, seed: int | None,
                  events: Any) -> TeleopSession:
    """A session with the AI available, or without it if its policies can't be loaded (reported, not fatal)."""
    try:
        return TeleopSession(sim, inp, cfg.teleop, period_s=period, seed=seed, autopilot=cfg.autopilot, config=cfg)
    except (OSError, ValueError, KeyError) as exc:
        events.put(("autopilot_unavailable", f"{type(exc).__name__}: {exc}"))
        return TeleopSession(sim, inp, cfg.teleop, period_s=period, seed=seed, config=cfg)


def worker_main(task: str, cfg: Config, inbox: Any, frames: Any, states: Any, events: Any, stop: Any,
                seed: int | None = None, cameras: Any = None) -> None:
    """Process entry point.

    ``inbox`` carries ("input", msg), ("reset_input", None) when control changes
    hands, ("new_episode", None) when a public-mode turn starts, ("plan", {"steps", "zone"}) to run a
    checked plan (its progress comes back as ("plan_event", message) on ``events``), and
    ("watchers", {"video": n, "3d": m, "camera": c}) when who is watching, and how,
    changes (a bare count means everyone watches video). ``cameras`` gets the AI's
    camera frames, ``(seq, overlay, jpeg)``, while someone watches them.
    """
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGINT, signal.SIG_IGN)   # Ctrl+C is the server's to handle: it stops us via ``stop``
        _quiet_stdout()
    # Unsent frames and states are worthless at exit; don't let a full pipe hold the process open.
    frames.cancel_join_thread()
    states.cancel_join_thread()
    if cameras is not None:
        cameras.cancel_join_thread()
    sim = None
    try:
        sim = make_sim(task, cfg)
        period = cfg.sim.time_step * cfg.sim.control_substeps
        inp = WebSocketInput(cfg.remote.deadman_s)
        session = _make_session(sim, inp, cfg, period, seed, events)
        every = frame_interval(cfg)
        camera_every = max(1, int(round(1.0 / (period * cfg.autopilot.camera_fps))))
        camera_view = getattr(sim, "camera_view", None)
        last_camera, camera_seq = None, 0
        pictures = (lambda: sim.camera_frames) if hasattr(sim, "camera_frames") else (lambda: 0)
        render_late = False                               # this tick's frame was put off by the AI's camera
        width, height = cfg.remote.frame_size
        budget_ms = RENDER_BUDGET * every * period * 1000
        recent_render: list[float] = []
        watch_video, watch_3d, watch_camera = True, False, False   # until the server says who is watching
        poses = getattr(sim, "poses", None)
        metrics, metrics_t0 = TickMetrics(), time.monotonic()
        fps_window: list[float] = []
        frame_seq, tick = 0, 0
        events.put(("ready", {"task": task, "frame_interval": every, "renderer": sim.renderer,
                              "frame_size": [width, height], "autopilot": session.pilot is not None,
                              "ai_driving": session.ai}))
        next_t = time.perf_counter()
        while not stop.is_set():
            while True:                                   # drain every pending browser message
                try:
                    kind, payload = inbox.get_nowait()
                except queue.Empty:
                    break
                if kind == "input":
                    inp.feed(payload)
                elif kind == "reset_input":
                    inp.reset()
                elif kind == "new_episode":
                    session.reset()
                elif kind == "plan":                          # a checked plan: ``{"steps": [...], "zone": name}``
                    refusal = session.start_plan(parse_steps(payload["steps"]), payload["zone"])
                    if refusal:
                        events.put(("plan_event", {"type": "plan_error", "message": refusal}))
                elif kind == "watchers":
                    if isinstance(payload, dict):
                        watch_video, watch_3d = payload.get("video", 0) > 0, payload.get("3d", 0) > 0
                        watch_camera = payload.get("camera", 0) > 0
                    else:
                        watch_video, watch_3d, watch_camera = payload > 0, False, False
            t0 = time.perf_counter()
            before = pictures()
            res = session.tick()
            for message in session.take_plan_events():        # step by step, as the plan runs
                events.put(("plan_event", message))
            t1 = time.perf_counter()
            metrics.step_ms.append(1000 * (t1 - t0))
            render_due = watch_video and (tick % every == 0 or render_late)
            if render_due and pictures() != before and not render_late:
                render_late, render_due = True, False     # the AI's camera had this tick: render on the next
            if render_due:
                render_late = False
                rgb = sim.render_frame(width, height)
                t2 = time.perf_counter()
                jpg = encode_jpeg(rgb, cfg.remote.jpeg_quality)
                t3 = time.perf_counter()
                metrics.render_ms.append(1000 * (t2 - t1))
                metrics.encode_ms.append(1000 * (t3 - t2))
                recent_render.append(1000 * (t2 - t1))
                if len(recent_render) >= BUDGET_WINDOW:
                    slow = statistics.median(recent_render) > budget_ms
                    smaller = shrink((width, height)) if slow else None
                    if smaller is not None:
                        events.put(("frame_size", {"from": [width, height], "to": list(smaller),
                                                   "render_ms": round(statistics.median(recent_render), 1),
                                                   "budget_ms": round(budget_ms, 1)}))
                        width, height = smaller
                    recent_render.clear()
                frame_seq += 1
                metrics.frames += 1
                put_latest(frames, (frame_seq, inp.last_seq, jpg))
                now = time.monotonic()
                fps_window = [t for t in fps_window if now - t < 2.0] + [now]
            if (watch_camera and cameras is not None and camera_view is not None and session.ai
                    and tick % camera_every == 0):
                view = camera_view()                      # what the AI's detector saw; None unless it uses the camera
                if view is not None and view[0] != last_camera:
                    last_camera = view[0]
                    camera_seq += 1
                    put_latest(cameras, (camera_seq, view[2], encode_jpeg(view[1], CAMERA_JPEG_QUALITY)))
            state = dict(res.state, fps=round(len(fps_window) / 2.0, 1), deadman=inp.deadman_tripped,
                         tick=tick, input_seq=inp.last_seq)
            if watch_3d and poses is not None:
                state.update(poses())
            put_latest(states, state)
            if res.episode_end:
                events.put(("episode_end", res.episode_end))
            metrics.ticks += 1
            tick += 1
            now_m = time.monotonic()
            if now_m - metrics_t0 >= METRICS_PERIOD_S:
                events.put(("metrics", metrics.summary(now_m - metrics_t0)))
                metrics_t0 = now_m
            next_t += period
            delay = next_t - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                metrics.late += 1
                if delay < -MAX_LAG_TICKS * period:
                    metrics.overruns += 1
                    next_t = time.perf_counter()
    except Exception as exc:  # report, then exit non-zero so the server notices
        events.put(("error", f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=5)}"))
        raise
    finally:
        if sim is not None:
            sim.close()


class WorkerHandle:
    """The server's side of one worker process and its queues."""

    def __init__(self, task: str, cfg: Config, seed: int | None = None):
        # "auto" is settled here (a cached probe), so the worker never loads an EGL plugin that can't start.
        cfg = cfg.replace(teleop=dataclasses.replace(cfg.teleop, renderer=resolve_renderer(cfg.teleop.renderer)))
        ctx = mp.get_context("spawn")        # no fork: the server process runs threads and an event loop
        self.inbox, self.frames, self.states, self.events = ctx.Queue(), ctx.Queue(1), ctx.Queue(1), ctx.Queue()
        self.cameras = ctx.Queue(1)
        self.stop_event = ctx.Event()
        self.process = ctx.Process(target=worker_main, name=f"sim-{task}", daemon=True,
                                   args=(task, cfg, self.inbox, self.frames, self.states, self.events,
                                         self.stop_event, seed, self.cameras))

    def start(self) -> None:
        self.process.start()

    @property
    def alive(self) -> bool:
        return self.process.is_alive()

    def send(self, kind: str, payload: Any = None) -> None:
        """Non-blocking: multiprocessing queues hand items to a feeder thread."""
        self.inbox.put_nowait((kind, payload))

    def stop(self, timeout: float = 3.0) -> None:
        self.stop_event.set()
        self.process.join(timeout)
        if self.process.is_alive():
            self.process.kill()
            self.process.join(1.0)
        for q in (self.inbox, self.frames, self.states, self.events, self.cameras):
            q.cancel_join_thread()
            q.close()


__all__ = ["CAMERA_JPEG_QUALITY", "RENDER_BUDGET", "WorkerHandle", "TickMetrics", "encode_jpeg", "frame_interval", "put_latest", "shrink",
           "worker_main"]
