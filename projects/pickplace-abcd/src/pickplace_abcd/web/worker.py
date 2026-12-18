"""The simulation's own process (spawned): PyBullet and the policy stay off the server's event loop, and a crash
there never takes the server down (the server starts a new worker).

Messages in (``in_q``): ``("run", text, id)``, ``("new", station | None)``, ``("stop",)``.
Messages out (``out_q``): ``("ready", scene)`` once, then ``(kind, payload)`` from ``DemoSim``; ``("crash", why)``.
"""

from __future__ import annotations

import logging
import multiprocessing as mp
import queue
import traceback

HEARTBEAT_S = 1.0          # idle: the current poses this often (new pages see the world at once)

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
            except Exception:                           # noqa: BLE001
                # Never leave a page waiting: report it as a stop, then start over from a clean world.
                out_q.put(("result", {"id": msg[2] if msg[0] == "run" else None, "outcome": "stopped",
                                      "stage": "error", "refused": False, "reason": "internal error; the world was reset",
                                      "block_at": None}))
                out_q.put(("log_error", traceback.format_exc(limit=8)))
                sim.new_block(reason="reset after an error")
            out_q.put(("idle", {"block_at": sim.block_at}))
    except Exception:                                   # noqa: BLE001
        out_q.put(("crash", traceback.format_exc(limit=8)))
    finally:
        sim.close()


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
