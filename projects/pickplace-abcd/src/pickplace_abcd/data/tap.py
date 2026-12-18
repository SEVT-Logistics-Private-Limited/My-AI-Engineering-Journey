"""Command tap and exact replay (Stage 2.2).

``CommandTap`` records, in order, every motor command, base reset and physics step one PyBullet client receives:
the complete input of the simulation once an episode has started. Started from the same world (``ABCDExecutor.new_session`` with the same seed and
station), replaying that log reproduces the run bit for bit, without the controller, the policy, the planner or
the cameras. It wraps five PyBullet functions for the duration of a ``with`` block and passes every call through
unchanged; the recorder gate proves a tapped run is bit-identical to an untapped one.

The wrap is process-wide (PyBullet is a module of functions), so only one tap may be open per process; calls for
other clients pass through unrecorded. The gates run one simulation per worker process.

Log entries (JSON lines, gzip):

    {"t": k}                        frame k was recorded here (after every 10th physics step: 1/24 s)
    {"s": n}                        n consecutive physics steps
    {"c": name, "a": [...], "k": {...}}   a motor command (positional and keyword arguments, client removed)
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any, Callable

import pybullet as p

COMMANDS = ("setJointMotorControlArray", "setJointMotorControl2",
            "resetBasePositionAndOrientation", "resetBaseVelocity")      # the last two: fault injection moves
STEP = "stepSimulation"
_ACTIVE: list["CommandTap"] = []


class TapError(RuntimeError):
    pass


def _plain(v: Any) -> Any:
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, (bool, int, float, str)) or v is None:
        return v
    if hasattr(v, "tolist"):
        return v.tolist()
    raise TapError(f"cannot log an argument of type {type(v).__name__}")


class CommandTap:
    """``listener(name, args, kwargs)`` sees every motor command; ``on_tick()`` runs after every ``tick_every``-th
    physics step (a control tick: 10 steps at 240 Hz = 1/24 s), after the step."""

    def __init__(self, client: int, listener: Callable[[str, tuple, dict], None] | None = None,
                 on_tick: Callable[[], None] | None = None, tick_every: int = 10):
        self.client = client
        self.log: list[dict] = []
        self.listener = listener
        self.on_tick = on_tick
        self.tick_every = int(tick_every)
        self.steps = 0
        self._orig: dict[str, Callable] = {}

    def __enter__(self) -> "CommandTap":
        if _ACTIVE:
            raise TapError("a command tap is already open in this process")
        for name in (*COMMANDS, STEP):
            self._orig[name] = fn = getattr(p, name)
            setattr(p, name, self._wrap(name, fn))
        _ACTIVE.append(self)
        return self

    def __exit__(self, *exc) -> None:
        for name, fn in self._orig.items():
            setattr(p, name, fn)
        self._orig.clear()
        _ACTIVE.remove(self)

    def _wrap(self, name: str, fn: Callable) -> Callable:
        def call(*args, **kwargs):
            if kwargs.get("physicsClientId", 0) == self.client:
                kw = {k: v for k, v in kwargs.items() if k != "physicsClientId"}
                if name == STEP:
                    if args or kw:
                        raise TapError("stepSimulation with arguments is not supported")
                    if self.log and "s" in self.log[-1]:
                        self.log[-1]["s"] += 1
                    else:
                        self.log.append({"s": 1})
                    out = fn(*args, **kwargs)
                    self.steps += 1
                    if self.on_tick is not None and self.steps % self.tick_every == 0:
                        self.on_tick()
                    return out
                else:
                    self.log.append({"c": name, "a": _plain(args), "k": _plain(kw)})
                    if self.listener is not None:
                        self.listener(name, args, kw)
            return fn(*args, **kwargs)
        return call

    def mark(self, frame: int) -> None:
        self.log.append({"t": int(frame)})


def save_log(log: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for e in log:
            f.write(json.dumps(e, separators=(",", ":")) + "\n")


def load_log(path: Path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def replay(log: list[dict], client: int, on_frame: Callable[[int], None] | None = None) -> int:
    """Apply ``log`` to ``client`` (already in the recorded starting state). Returns the number of frames."""
    frames = 0
    for e in log:
        if "s" in e:
            for _ in range(int(e["s"])):
                p.stepSimulation(physicsClientId=client)
        elif "c" in e:
            if e["c"] not in COMMANDS:
                raise TapError(f"unknown command {e['c']!r} in the log")
            getattr(p, e["c"])(*e["a"], **e["k"], physicsClientId=client)
        elif "t" in e:
            if on_frame is not None:
                on_frame(int(e["t"]))
            frames += 1
        else:
            raise TapError(f"unknown log entry {e!r}")
    return frames
