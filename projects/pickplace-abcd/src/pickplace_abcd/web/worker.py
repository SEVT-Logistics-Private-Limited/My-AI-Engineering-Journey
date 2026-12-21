"""The simulation's own process (spawned): PyBullet and the policy stay off the server's event loop, and a crash
there never takes the server down (the server starts a new worker).

Messages in (``in_q``): ``("run", text, id)``, ``("new", station | None)``, ``("stop",)``; manual control:
``("drive_start",)``, then while driving ``("controls", [held...], view | None)`` (``view``: the page camera's
forward heading, world radians, kept until the next one), ``("event", name, value)``, ``("go", station)``,
``("drive_stop", force, reason)``.
Messages out (``out_q``): ``("ready", scene)`` once, then ``(kind, payload)`` from ``DemoSim``; ``("crash", why)``.

While someone drives, the loop runs one control tick per wall-clock tick (24 Hz) with the controls last received.
Dead-man: the page resends its held controls every 100 ms; after ``DEADMAN_S`` without any, the arm holds still.
"""

from __future__ import annotations

import logging
import multiprocessing as mp
import queue
import time
import traceback

HEARTBEAT_S = 1.0          # idle: the current poses this often (new pages see the world at once)
DEADMAN_S = 0.3            # driving: no controls for this long and the arm holds still

log = logging.getLogger("pickplace_abcd.web")


def worker_main(in_q, out_q, planner_url: str | None, seed: int | None, pace: bool = True) -> None:
    from .sim import DemoSim

    def emit(kind: str, payload: dict) -> None:
        out_q.put((kind, payload))

    try:
        sim = DemoSim(emit, planner_url=planner_url, pace=pace, seed=seed)
        sim.new_block()
        out_q.put(("ready", {"scene": sim.scene, "block_at": sim.block_at, "planner": bool(planner_url)}))
        sim.heartbeat()
    except Exception:                                   # noqa: BLE001 (reported to the server, then exit)
        out_q.put(("crash", traceback.format_exc(limit=8)))
        return
    try:
        while True:
            try:
                msg = in_q.get(timeout=HEARTBEAT_S)
            except queue.Empty:
                sim.heartbeat()
                continue
            if msg[0] == "stop":
                break
            try:
                if msg[0] == "run":
                    sim.run(msg[1], msg[2])
                elif msg[0] == "new":
                    sim.new_block(msg[1])
                elif msg[0] == "drive_start":
                    if sim.drive_start() and drive(sim, in_q) == "stop":
                        break
                # Anything else is a stray manual-control message after the drive ended: nothing to do.
            except Exception:                           # noqa: BLE001
                # Never leave a page waiting: report it as a stop, then start over from a clean world.
                if msg[0] == "run":
                    out_q.put(("result", {"id": msg[2], "outcome": "stopped", "stage": "error", "refused": False,
                                          "reason": "internal error; the world was reset", "block_at": None}))
                elif msg[0] == "drive_start":
                    out_q.put(("manual", {"on": False, "stopped": "error",
                                          "reason": "internal error; the world was reset"}))
                out_q.put(("log_error", traceback.format_exc(limit=8)))
                sim.manual = None
                sim.new_block(reason="reset after an error")
            out_q.put(("idle", {"block_at": sim.block_at}))
    except Exception:                                   # noqa: BLE001
        out_q.put(("crash", traceback.format_exc(limit=8)))
    finally:
        sim.close()


def drive(sim, in_q) -> str:
    """Manual control until it ends: ``"done"``, or ``"stop"`` (the server is shutting the worker down)."""
    held: frozenset[str] = frozenset()
    events: list[tuple[str, int | None]] = []
    view: float | None = None
    last_input = time.monotonic()
    while sim.driving:
        while True:                                     # everything that arrived since the last tick
            try:
                msg = in_q.get_nowait()
            except queue.Empty:
                break
            kind = msg[0]
            if kind == "stop":
                sim.drive_stop(force=True, reason="the server stopped")
                return "stop"
            if kind == "controls":
                held, last_input = frozenset(msg[1]), time.monotonic()
                if len(msg) > 2 and msg[2] is not None:
                    view = float(msg[2])
            elif kind == "event":
                events.append((msg[1], msg[2]))
                last_input = time.monotonic()
            elif kind == "go":
                held, events = frozenset(), []
                if not sim.drive_go(msg[1]):
                    return "done"
                last_input = time.monotonic()
            elif kind == "drive_stop":
                held, events = frozenset(), []
                if sim.drive_stop(force=bool(msg[1]), reason=str(msg[2])):
                    return "done"
            if not sim.driving:
                return "done"
        if time.monotonic() - last_input > DEADMAN_S:
            held = frozenset()
        if not sim.drive_tick(held, events, view):
            return "done"
        events = []
    return "done"


class WorkerHandle:
    """Start, talk to and stop the worker process."""

    def __init__(self, planner_url: str | None, seed: int | None = None, pace: bool = True):
        ctx = mp.get_context("spawn")
        self.in_q, self.out_q = ctx.Queue(), ctx.Queue()
        self.proc = ctx.Process(target=worker_main, args=(self.in_q, self.out_q, planner_url, seed, pace),
                                name="abcd-sim", daemon=True)
        self.proc.start()

    def send(self, *msg) -> None:
        self.in_q.put(msg)

    def get(self, timeout: float):
        return self.out_q.get(timeout=timeout)

    def alive(self) -> bool:
        return self.proc.is_alive()

    def stop(self, timeout: float = 5.0) -> None:
        if self.proc.is_alive():
            self.in_q.put(("stop",))
            self.proc.join(timeout)
        if self.proc.is_alive():
            self.proc.kill()
            self.proc.join(1.0)
