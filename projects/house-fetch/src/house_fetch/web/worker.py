"""One page's robot: its own process, one loop, one 20 ms step at a time in step with the clock.

``Demo`` is the loop's content and has no processes in it, so tests drive it directly. It is always in one of four
states: idle, asking the planner, running a command, or driven by hand. It alone decides what is possible now; the
server only checks the shape of messages (``protocol.py``).
"""

from __future__ import annotations

import logging
import multiprocessing as mp
import queue
import random
import time
import traceback
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

import numpy as np

from .. import limits
from ..arm import TUCK
from ..command import Commander
from ..executor import Event, Outcome
from ..house import FETCH_ROOMS
from ..kit import Kit
from ..manual import ManualControl
from ..planning.client import PlannerClient
from ..robot import Runner
from .scene import Poses, scene

log = logging.getLogger("house_fetch.web")

STATE_EVERY = 2                         # steps between poses: 25 a second
IDLE_BEAT_S = 1.0                       # poses this often when nothing moves
CATCH_UP_S = 0.1                        # after a slow step the robot hurries at most this much, never more
FIRST_SEED = 10_000_000                 # pages never use a test's seed
STEPS = ("GO_TO", "FIND", "PICK", "GO_TO", "PLACE", "END")

Emit = Callable[[str, dict], None]


class Demo:
    def __init__(self, emit: Emit, planner_url: str | None = None, stage: int = 1, kit: Kit | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.emit, self.stage, self.clock = emit, stage, clock
        self.kit = kit or Kit()
        self.commander = Commander(self.kit, PlannerClient(planner_url), self._report)
        self.executor = self.commander.executor
        self.executor.use_stage(stage)
        self.poses, self.random = Poses(self.kit), random.SystemRandom()
        self.pool = ThreadPoolExecutor(1, "planner")
        self.asking: Future | None = None
        self.running: Runner | None = None
        self.manual: ManualControl | None = None
        self.stopped = ""                                   # why no command can start now
        self.rescue = False                                 # ... and whether a person may take over from here
        self.text, self.source = "", ""
        self.controls: tuple[tuple[str, ...], float | None] | None = None
        self.events: list[tuple[str, Any]] = []
        self.steps_done = 0
        self.at_step = 0
        self.last_manual: dict = {}
        self.born = clock()

    # -- what is going on ------------------------------------------------------------------------------------------------

    @property
    def active(self) -> bool:
        return bool(self.running or self.manual)

    def status(self) -> dict:
        busy = "command" if self.asking or self.running else "driving" if self.manual else ""
        why = {"command": "The robot is busy with a command", "driving": "Press Done first, then type a command"}.get(busy, "")
        if not busy:
            out = self.commander.ready()
            why = self.stopped or (out.message if out else "")
        return {"busy": busy, "why": why, "stopped": bool(self.stopped), "slots": [self.executor.slots.get(i) for i in range(3)],
                "fetched": self.executor.fetched(), "can_drive": not busy and (not self.stopped or self.rescue), "stage": self.stage}

    def say_status(self) -> None:
        self.emit("status", self.status())

    def state(self) -> None:
        r = self.kit.robot
        # Stage 3: the page draws the robot where it is, and on the map also where it thinks it is, and how sure it is.
        thinks = {"thinks": [*r.pose.round(4).tolist(), round(r.unsure(), 4)]} if r.where else {}
        self.emit("state", {"t": round(1000 * (self.clock() - self.born)), **self.poses(),
                            "base": np.round(self.kit.world.base_pose(), 4).tolist(), "held": r.carrying, **thinks})

    def new_world(self, why: str = "") -> None:
        """New blocks in new places, robot at home."""
        surfaces = {r: self.random.choice(self.kit.house.fetch_surfaces(r, self.stage)).name for r in FETCH_ROOMS}
        seed = self.random.randrange(FIRST_SEED, 2 ** 40)
        self.kit.world.reset(seed, surfaces, arm=TUCK)
        self.executor.new_world(slip=seed if self.stage == 3 else None)
        if self.stage in (1, 2):                            # Stages 1 and 2 are told which surface; in Stage 3 the robot sees it
            self.executor.use_stage(self.stage, surfaces)
        self.stopped, self.rescue = "", False
        self.emit("world", {"why": why})
        self.state()

    # -- messages from the page --------------------------------------------------------------------------------------------

    def handle(self, msg: tuple) -> None:
        kind, *rest = msg
        if kind == "controls":
            if self.manual:
                self.controls = tuple(rest)
        elif kind == "event":
            if self.manual:
                self.events.append(tuple(rest))
        elif kind == "instruct":
            self._instruct(*rest)
        elif kind == "drive":
            self._take_controls() if rest[0] else self.events.append(("done", None)) if self.manual else None
        elif kind == "reset":
            self._reset()

    def _refuse(self, code: str, why: str) -> None:
        self.emit("error", {"code": code, "message": why})

    def _instruct(self, text: str) -> None:
        if why := self.status()["why"]:
            return self._refuse("not_now", why)
        self.text, self.at_step = text, 0
        self.emit("command", {"text": text})
        self.asking = self.pool.submit(self.commander.ask, text)          # the robot stands still meanwhile
        self.say_status()

    def _take_controls(self) -> None:
        s = self.status()
        if not s["can_drive"]:
            return None if self.manual else self._refuse("not_now", self.stopped or s["why"])
        self.manual, self.controls, self.events, self.last_manual = ManualControl(self.executor), None, [], {}
        self.stopped, self.rescue = "", False
        self.say_status()

    def _reset(self) -> None:
        """Always possible: it is also the way out of a safe stop."""
        if self.running:
            self.running.cancel()
            self._result(Outcome("stopped", "Stopped by Reset"))
        elif self.asking:
            self.asking = None
            self._result(Outcome("stopped", "Stopped by Reset"))
        elif self.manual:
            self.manual = None
            self.emit("manual", {"on": False, "ok": True, "reason": "Reset pressed", "label": "", "reset": ""})
        self.new_world()
        self.say_status()

    # -- one step ------------------------------------------------------------------------------------------------------------

    def step(self) -> None:
        if self.asking:
            if self.asking.done():
                self._answered(self.asking)
            return
        if self.running:
            if self.running.done or self.running.step():     # an answer that needs no driving is there at once
                self._result(self.running.result)
        elif self.manual:
            self._drive()
        else:
            return self.state()
        self.steps_done += 1
        if self.steps_done % STATE_EVERY == 0 or not self.active:
            self.state()

    def _drive(self) -> None:
        held, view = self.controls or (None, None)
        events, self.controls, self.events = self.events, None, []
        s = self.manual.tick(held, events, view).to_dict()
        if ended := self.manual.ended:
            self.manual = None
            self.emit("manual", {"on": False, "ok": ended.ok, "reason": ended.reason, "label": ended.label, "reset": ended.reset})
            if ended.label:                                 # stopped safely: it stays as it is, so the reason can be seen
                self.stopped = "The robot stopped safely. Press Reset"
            elif ended.reset:
                self.new_world(ended.reset)
            return self.say_status()
        shown = {k: v for k, v in s.items() if k not in ("message", "refused", "seconds_left")}
        if s["message"] or shown != self.last_manual:
            self.last_manual = shown
            self.emit("manual", {"on": True, **s})

    def _answered(self, asked: Future) -> None:
        request, answer = asked.result()
        self.asking = None
        self.source = answer.source
        plan = self.commander.judge(request, answer)
        steps = [] if isinstance(plan, Outcome) else plan["steps"]
        self.emit("plan", {"steps": steps, "source": answer.source, "ms": round(1000 * answer.seconds), "detail": answer.detail})
        if isinstance(plan, Outcome):
            return self._result(plan)
        self.running = Runner(self.kit.robot, self.executor.skill(plan))

    def _report(self, event: Event) -> None:
        """An executor event, with the step's place in the plan: GO_TO is there twice."""
        step, state, text = event
        first = 3 if step == "GO_TO" and self.at_step >= 2 else 0
        self.at_step = STEPS.index(step, first)
        g = self.executor.goal
        at = {"at": [round(g.x, 3), round(g.y, 3), round(g.top, 3)]} if self.at_step == 0 and state == "running" and g else {}
        self.emit("step", {"index": self.at_step, "state": state, "text": text, **at})

    def _result(self, out: Outcome) -> None:
        self.running = self.asking = None
        if out.kind == "stopped" and out.label != "plan":
            self.rescue = not self.kit.robot.touched        # not while it touches something it must not
            self.stopped = f"The robot stopped safely. {'Take the controls or press' if self.rescue else 'Press'} Reset"
        self.emit("result", {"text": self.text, "kind": out.kind, "message": out.message, "label": out.label, "code": out.code,
                             "block": out.block, "slot": out.slot, "seconds": round(out.seconds, 1),
                             "planner": out.planner or self.source})
        self.say_status()

    def failed(self, why: str) -> None:
        """An error in this program: never leave the page waiting."""
        log.error("the robot's program failed: %s", why)
        self.emit("log", {"error": why})
        if self.asking or self.running:
            self._result(Outcome("stopped", "Something went wrong in the robot's program", label="crash"))
        elif self.manual:
            self.manual = None
            self.emit("manual", {"on": False, "ok": False, "reason": "something went wrong in the robot's program", "label": "crash",
                                 "reset": ""})
        self.new_world("something went wrong in the robot's program")
        self.say_status()

    # -- the loop ------------------------------------------------------------------------------------------------------------

    def loop(self, inbox) -> None:
        """Until a ``("stop",)`` message. Steps follow the clock; messages are read between steps."""
        due = self.clock()
        while True:
            while True:
                try:
                    left = due - self.clock()
                    msg = inbox.get(timeout=left) if left > 0 else inbox.get_nowait()
                except queue.Empty:
                    break
                if msg[0] == "stop":
                    return
                was = self.active or self.asking
                self._safely(lambda msg=msg: self.handle(msg))
                if not was and (self.active or self.asking):
                    due = self.clock()                      # do not wait for the idle beat
            self._safely(self.step)
            now, pause = self.clock(), limits.TICK_S if self.active or self.asking else IDLE_BEAT_S
            due = max(due + pause, now - CATCH_UP_S)

    def _safely(self, act: Callable[[], None]) -> None:
        try:
            act()
        except Exception:                                   # noqa: BLE001 (reported, then a clean world)
            self.failed(traceback.format_exc(limit=8))


def main(inbox, outbox, planner_url: str | None, stage: int) -> None:
    def emit(kind: str, body: dict) -> None:
        outbox.put((kind, body))

    try:
        demo = Demo(emit, planner_url, stage)
        emit("scene", scene(demo.kit, 1000 * limits.TICK_S * STATE_EVERY, stage))
        demo.new_world()
        demo.say_status()
        _ = demo.kit.camera, demo.kit.ceiling               # made now, so the first look is not slow
        emit("ready", {})
        demo.loop(inbox)
    except Exception:                                       # noqa: BLE001 (the server starts a new process)
        emit("crash", {"error": traceback.format_exc(limit=8)})


class Worker:
    """The server's handle on a robot's process."""

    def __init__(self, planner_url: str | None, stage: int):
        ctx = mp.get_context("spawn")                       # never fork a process that has threads
        self.inbox, self.outbox = ctx.Queue(), ctx.Queue()
        self.process = ctx.Process(target=main, args=(self.inbox, self.outbox, planner_url, stage), name="house-robot", daemon=True)
        self.process.start()

    def send(self, msg: tuple) -> None:
        self.inbox.put(msg)

    def get(self, timeout: float) -> tuple[str, dict]:
        return self.outbox.get(timeout=timeout)

    def alive(self) -> bool:
        return self.process.is_alive()

    def stop(self, timeout: float = 3.0) -> None:
        if self.process.is_alive():
            self.inbox.put(("stop",))
            self.process.join(timeout)
        if self.process.is_alive():
            self.process.kill()
            self.process.join(1.0)
