"""The recorder: everything needed to play a run again exactly, and 24 frames a second of what the robot did.

    rec = Recorder(kit)
    rec.begin("bring the red block from the kitchen")
    out = commander.say(rec.task)
    episode = rec.end({"outcome": out.kind})

It only reads. The start state and what the motors were told in every 20 ms step rebuild the run bit for bit
(``replay``); a chain of checksums over every step proves it. If anything but the robot changes the simulation between two
steps (a test moves a block), that is seen and saved too. ``person`` marks the steps a person drives, and why.
Pictures cost about a tenth of a second each on a CPU, so they are drawn afterwards from the replay (``pictures.py``).
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any

import mujoco
import numpy as np
from scipy.spatial.transform import Rotation

from .. import limits
from ..arm import Arm
from ..kit import Kit
from ..robot import wrap
from ..world import World
from . import schema

STATE = mujoco.mjtState.mjSTATE_INTEGRATION             # all that the next step depends on


def full_state(world: World) -> np.ndarray:
    out = np.empty(mujoco.mj_stateSize(world.model, STATE))
    mujoco.mj_getState(world.model, world.data, out, STATE)
    return out


def step_of(frame: int) -> int:
    """How many control steps lie before a frame: the first step at or after its time."""
    per_s = round(1 / limits.TICK_S)
    return -(-frame * per_s // schema.FPS)


@dataclass
class Episode:
    task: str
    start: np.ndarray                                   # full simulator state
    sent: np.ndarray                                    # (steps, 21): see ``World.advance``
    jumps: dict[int, np.ndarray]                        # step -> state, where something else changed the simulation
    checks: list[bytes]                                 # checksum of all steps up to each frame
    final: bytes
    frames: dict[str, np.ndarray]                       # the columns of schema.VECTORS and schema.FLAGS
    meta: dict[str, Any] = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.checks)


class Recorder:
    def __init__(self, kit: Kit):
        self.kit, self.arm = kit, Arm()                 # its own arm model: reading must not touch the robot's
        self.task: str | None = None

    def begin(self, task: str) -> None:
        if self.task is not None:
            raise RuntimeError("an episode is already being recorded")
        self.task = task
        self._start = self._last = full_state(self.kit.world)
        self._chain = hashlib.blake2b(self._start.tobytes(), digest_size=16)
        self._sent: list[np.ndarray] = []
        self._jumps: dict[int, np.ndarray] = {}
        self._checks: list[bytes] = []
        self._rows: list[tuple[np.ndarray, ...]] = []
        self._who: list[tuple[int, bool, int]] = []     # from this step on: a person?, label
        self.kit.world.tap = self

    def person(self, driving: bool, label: str | None = None) -> None:
        """From the next step on: driven by a person (after a stop with this label), or by the robot again."""
        self._who.append((len(self._sent), driving, schema.stage_index(label) if driving else 0))

    # -- called by the world, before and after every control step ------------------------------------------------------------

    def before(self, sent: np.ndarray) -> None:
        now = full_state(self.kit.world)
        if now.tobytes() != self._last.tobytes():
            self._jumps[len(self._sent)] = now
            self._chain.update(now.tobytes())
        self._frame()
        self._sent.append(sent.copy())

    def after(self) -> None:
        self._last = full_state(self.kit.world)
        self._chain.update(self._last.tobytes())

    def _frame(self) -> None:
        if len(self._sent) != step_of(len(self._checks)):
            return
        r, w = self.kit.robot, self.kit.world
        at, rot = self.arm.fk(q := r.joints())
        blocks = [np.r_[p, Rotation.from_matrix(m).as_quat(canonical=True)] for p, m in map(w.block_pose, schema.BLOCKS)]
        x, y, turn = w.base_pose()
        self._rows.append((np.r_[q, r.finger_gap()], at, rot, np.r_[r.pose[:2], wrap(r.pose[2])], np.r_[x, y, wrap(turn), *blocks]))
        self._checks.append(self._chain.digest())

    # -- the end ---------------------------------------------------------------------------------------------------------------

    def end(self, meta: dict[str, Any] | None = None) -> Episode:
        if self.task is None:
            raise RuntimeError("no episode is being recorded")
        self._frame()
        self.kit.world.tap = None
        task, self.task = self.task, None
        sent = np.array(self._sent).reshape(-1, 21)
        frames = self._columns(sent)
        started = int(np.count_nonzero(np.diff(np.r_[0, frames["is_intervention"].astype(int)]) == 1))
        meta = {"interventions": started, "steps": len(sent), "mujoco": mujoco.__version__, **(meta or {})}
        return Episode(task, self._start, sent, self._jumps, self._checks, self._chain.digest(), frames, meta)

    def _columns(self, sent: np.ndarray) -> dict[str, np.ndarray]:
        fingers, at, rots, pose, truth = (np.array(x) for x in zip(*self._rows, strict=True))
        turns = Rotation.from_matrix(rots)
        n, total = len(at), len(sent)
        steps = [step_of(k) for k in range(n)] + [total]
        action, targets = np.zeros((n, len(schema.ACTION_NAMES))), np.zeros((n, len(schema.JOINT_TARGET_NAMES)))
        if n > 1:
            action[:-1, :3] = np.diff(at, axis=0)
            action[:-1, 3:6] = (turns[1:] * turns[:-1].inv()).as_rotvec()
        for k, (a, b) in enumerate(pairwise(steps)):
            if a == b:                                  # the last frame, when the run ended exactly there
                targets[k] = targets[k - 1] if k else np.r_[fingers[k, :7], 0.0]
                action[k, 6] = targets[k, 7]
                continue
            c, s = np.cos(sent[a:b, 2]), np.sin(sent[a:b, 2])
            vx, vy, vt = (sent[a:b, 3:6] / limits.TICK_S).T
            action[k, 6:] = sent[b - 1, 20], np.mean(c * vx + s * vy), np.mean(-s * vx + c * vy), np.mean(vt)
            targets[k] = np.r_[sent[b - 1, 6:13] + sent[b - 1, 13:20], sent[b - 1, 20]]
        person, label = np.zeros(total + 1, bool), np.zeros(total + 1, np.int64)
        for since, driving, stage in self._who:
            person[since:], label[since:] = driving, stage
        at_step = np.minimum(steps[:-1], max(total - 1, 0))
        driven = person[at_step]
        soon = np.zeros(n, bool)
        for k in np.flatnonzero(np.diff(np.r_[0, driven.astype(int)]) == 1):
            soon[max(0, k - round(schema.PRE_ROLL_S * schema.FPS)):k] = True
        done = np.zeros(n, bool)
        done[-1] = True
        return {"observation.state": np.c_[fingers, at, turns.as_quat(canonical=True), pose].astype(np.float32),
                "action": action.astype(np.float32), "action.joint_targets": targets.astype(np.float32),
                "privileged.state": truth.astype(np.float32), "is_intervention": driven, "is_pre_roll": soon & ~driven,
                "failure_stage": np.where(driven, label[at_step], 0), "next.done": done}


# -- playing it again ----------------------------------------------------------------------------------------------------------

def replay(world: World, ep: Episode, look: Callable[[int], None] | None = None) -> int | None:
    """Run the episode again. ``look`` is called at every frame. Returns None if every step was bit-identical, else the first
    frame that was not."""
    put = lambda s: mujoco.mj_setState(world.model, world.data, s, STATE)                      # noqa: E731
    put(ep.start)
    chain, frame, wrong = hashlib.blake2b(ep.start.tobytes(), digest_size=16), 0, None

    def at_frame(step: int) -> None:
        nonlocal frame, wrong
        if frame < len(ep) and step == step_of(frame):
            if wrong is None and chain.digest() != ep.checks[frame]:
                wrong = frame
            if look:
                look(frame)
            frame += 1

    for i, sent in enumerate(ep.sent):
        if i in ep.jumps:
            put(ep.jumps[i])
            chain.update(ep.jumps[i].tobytes())
        at_frame(i)
        world.advance(sent)
        chain.update(full_state(world).tobytes())
    at_frame(len(ep.sent))
    return len(ep) - 1 if wrong is None and chain.digest() != ep.final else wrong


def save(ep: Episode, path: Path) -> None:
    """What a replay needs, in one file. The frames go into the dataset."""
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, start=ep.start, sent=ep.sent, jump_steps=np.array(sorted(ep.jumps), np.int64),
                        jump_states=np.array([ep.jumps[i] for i in sorted(ep.jumps)]).reshape(-1, len(ep.start)),
                        checks=np.frombuffer(b"".join(ep.checks), np.uint8), final=np.frombuffer(ep.final, np.uint8), task=ep.task)


def load(path: Path) -> Episode:
    with np.load(path) as z:
        checks = z["checks"].tobytes()
        return Episode(str(z["task"]), z["start"], z["sent"], dict(zip(z["jump_steps"].tolist(), z["jump_states"], strict=True)),
                       [checks[i:i + 16] for i in range(0, len(checks), 16)], z["final"].tobytes(), {})
