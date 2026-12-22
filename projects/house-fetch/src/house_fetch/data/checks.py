"""Gate R9: recording changes nothing and replays exactly; a person can take over after every kind of safe stop.

``recorded``  the same command twice, without and with the recorder: same result, same final state to the last bit; the episode
              is written, read back, checked, and its replay is bit-identical in every step
``takeover``  something goes wrong on purpose until the robot stops safely; a scripted person takes the controls where the robot
              stands, finishes the job by hand within every limit of gate M and hands back; the next typed command works. The
              whole of it is one episode, with the person's steps and the 2 s before them marked
"""

from __future__ import annotations

import math
import tempfile
from collections.abc import Callable
from functools import partial
from types import SimpleNamespace

import mujoco
import numpy as np

from ..executor import ROOM_NAMES, Outcome, block_words
from ..gates import Bench, Broken, Condition, Result, bench, guarded, judge_fetch
from ..house import DROP, FETCH_ROOMS, HALF_M
from ..operators import Session, bring, pick_up
from ..robot import Robot
from . import schema
from .dataset import Writer, read_episode, validate
from .recorder import Episode, Recorder, full_state, replay, step_of


def start(b: Bench, seed: int, stage: int) -> np.random.Generator:
    rng = np.random.default_rng(seed)
    use = {r: str(rng.choice([s.name for s in b.kit.house.fetch_surfaces(r, stage)])) for r in FETCH_ROOMS}
    b.reset(seed, use, slip=stage == 3)
    b.commander.executor.use_stage(stage, None if stage == 3 else use)
    return rng


def kept(b: Bench, ep: Episode) -> str:
    """Write the episode, read it back, play it again. Returns what is wrong, or ''."""
    with tempfile.TemporaryDirectory() as folder:
        w = Writer(folder)
        w.add(ep)
        w.close()
        try:
            validate(folder)
        except schema.SchemaError as e:
            return str(e)
        back = read_episode(folder, 0)
    if not all(np.array_equal(back.frames[k], v) for k, v in ep.frames.items()):
        return "the dataset does not hold what was recorded"
    wrong = replay(b.kit.world, back)
    return "" if wrong is None else f"the replay differs from frame {wrong}"


@guarded
def recorded(seed: int) -> Result:
    b, stage = bench(), 1 + seed % 3

    def go(rec: Recorder | None) -> tuple[Outcome, np.ndarray]:
        rng = start(b, seed, stage)
        p = b.kit.world.placements[int(rng.integers(3))]
        wanted = p.block if rng.random() < 0.85 else str(rng.choice([x for x in schema.BLOCKS if x != p.block]))      # not there
        text = f"bring the {block_words(wanted)} from {ROOM_NAMES[p.room]}"
        if rec:
            rec.begin(text)
        return b.commander.say(text), full_state(b.kit.world)

    out, state = go(None)
    rec = Recorder(b.kit)
    again, same = go(rec)
    ep = rec.end({"seed": seed, "stage": stage, "source": "robot", "outcome": again.kind, "label": again.label})
    if out.kind not in ("success", "recovered", "nothing"):
        return Result(False, seed, out.label or "plan", out.message)
    if vars(out) != vars(again) or not np.array_equal(state, same):
        return Result(False, seed, "limit", f"recording changed the run: {out.message!r} or {again.message!r}")
    if ep.jumps:
        return Result(False, seed, "limit", f"something else moved the simulation in step {min(ep.jumps)}")
    why = kept(b, ep)
    return Result(not why, seed, "limit" if why else "", why, {"frames": float(len(ep))})


# -- things that go wrong --------------------------------------------------------------------------------------------------------

def put_block(b: Bench, block: str, x: float, y: float, height: float, yaw: float = 0.0) -> None:
    w = b.kit.world
    i, v = w.block_q[block], w.block_v[block]
    w.data.qpos[i:i + 7] = x, y, height + b.kit.house.block_size / 2 + 5e-4, math.cos(yaw / 2), 0, 0, math.sin(yaw / 2)
    w.data.qvel[v:v + 6] = 0
    mujoco.mj_forward(w.model, w.data)


Fault = Callable[[Robot], None]


def slips_away(b: Bench, rng: np.random.Generator, block: str) -> Fault:
    """The block is somewhere else on its surface whenever the fingers close."""
    p = next(p for p in b.kit.world.placements if p.block == block)
    s, closing = b.kit.house.surfaces[p.surface], False

    def fault(r: Robot) -> None:
        nonlocal closing
        was, closing = closing, r.finger_want > 0.5 and not r.carrying
        if closing and not was:
            at = b.kit.world.block_pose(block)[0]
            corners = [(s.spawn[i], s.spawn[j]) for i in (0, 2) for j in (1, 3)]
            x, y = max(corners, key=lambda c: math.hypot(c[0] - at[0], c[1] - at[1]))
            put_block(b, block, x, y, s.height, float(rng.uniform(-0.7, 0.7)))
    return fault


def pulled_out(b: Bench, rng: np.random.Generator, block: str) -> Fault:
    """On the way home someone takes the block out of the fingers and puts it back where it was."""
    p = next(p for p in b.kit.world.placements if p.block == block)
    after, since = float(rng.uniform(0, 8)), None

    def fault(r: Robot) -> None:
        nonlocal since
        if since is None and r.carrying and r.tucked():
            since = r.time
        if since is not None and since < math.inf and r.time - since > after:
            since = math.inf
            put_block(b, block, p.x, p.y, b.kit.house.surfaces[p.surface].height, p.yaw)
    return fault


def pushed_off(b: Bench, rng: np.random.Generator, block: str) -> Fault:
    """Every time the block is put on its slot, it is pushed to the side."""
    table, held = b.kit.house.surfaces[DROP], False
    x, y = b.kit.house.drop_slots[0]
    along = np.array([-math.sin(table.heading), math.cos(table.heading)])
    if table.box[0] > x - 0.09 * abs(along[0]) or table.box[1] > y - 0.09 * abs(along[1]):
        along = -along
    away = float(rng.uniform(0.065, 0.09))

    def fault(r: Robot) -> None:
        nonlocal held
        if r.carrying:
            held = True
        elif held and r.finger < 0.05:
            held = False
            put_block(b, block, x + away * along[0], y + away * along[1], table.height, float(rng.uniform(-0.7, 0.7)))
    return fault


def out_of_time(b: Bench, rng: np.random.Generator, block: str) -> Fault:
    """The time limit comes at any moment."""
    at = b.kit.robot.time + float(rng.uniform(2, 40))

    def fault(r: Robot) -> None:
        if r.time >= at:
            r.deadline = min(r.deadline, r.time)
    return fault


def covered_lens(b: Bench, rng: np.random.Generator, block: str) -> Fault:
    """Something covers the camera that reads the floor markers."""
    at, dark = b.kit.robot.time + float(rng.uniform(0, 6)), SimpleNamespace(rgb=np.zeros((240, 320, 3), np.uint8))

    def fault(r: Robot) -> None:
        if r.time >= at:
            r.where.eye = lambda: SimpleNamespace(take=lambda: dark)
    return fault


FAULTS = {                                                           # and the labels the robot may stop with
    "slips away": (slips_away, ("grasp", "perception")), "pulled out": (pulled_out, ("carry", "place")),
    "pushed off": (pushed_off, ("place",)), "out of time": (out_of_time, ("limit",)), "covered lens": (covered_lens, ("navigation",))}


def finish_by_hand(s: Session, block: str) -> str:
    """The scripted person looks where the block is and does what is left of the job. Returns why it did not work, or ''."""
    w, h = s.b.kit.world, s.b.kit.house
    while s.m.auto and not s.over:                                   # the arm gets ready
        s.tick()
    by_keys = s.rng.random() < 0.5
    if not s.r.carrying:
        x, y, z = w.block_pose(block)[0]
        if any(math.hypot(x - a, y - b) < 0.045 and abs(z - h.surfaces[DROP].height - HALF_M) < 0.005 for a, b in h.drop_slots):
            return ""                                                # it is where it belongs already
        on = next((f for f in h.surfaces.values() if f.box[0] <= x <= f.box[2] and f.box[1] <= y <= f.box[3]
                   and abs(z - f.height - HALF_M) < 0.01), None)
        if on is None:
            return f"the block lies at ({x:.2f}, {y:.2f}, {z:.2f})"
        if s.m.mode == "arm":
            s.press("mode")
        if why := pick_up(s, block, on, "HALL" if on.name == DROP else h.room_of(float(x), float(y)), by_keys):
            return why
    return bring(s, block, by_keys)


@guarded
def takeover(seed: int, fault: str) -> Result:
    b, r = bench(), bench().kit.robot
    rng = start(b, seed, 3)
    first, then = (b.kit.world.placements[int(i)] for i in rng.permutation(3)[:2])
    make, labels = FAULTS[fault]
    text = f"bring the {block_words(first.block)} from {ROOM_NAMES[first.room]}"
    rec, eye = Recorder(b.kit), r.where.eye
    rec.begin(text)
    watch = r.watch
    try:
        r.watch = [make(b, rng, first.block)]
        out = b.commander.say(text)
        r.watch, r.where.eye = [], eye                               # the person sees what is wrong and puts it right
        if out.kind != "stopped" or out.label not in labels:
            return Result(False, seed, out.label or "limit", f"{fault}: the robot did not stop as it should: {out.kind}, {out.message}")
        t0, steps = r.time, len(rec._sent)
        rec.person(True, out.label)
        s = Session(b, rng)
        try:
            why = finish_by_hand(s, first.block)
            if not why:
                s.press("done")
        except Broken as e:
            return Result(False, seed, "limit", f"{fault}: {e}")
        end, manual = s.m.ended, r.time - t0
        if why or end is None or not end.ok:
            return Result(False, seed, end.label if end and end.label else "grasp",
                          f"{fault}, by hand: {why or (end.reset or end.reason if end else s.last)}")
        rec.person(False)
        driven = range(steps, len(rec._sent))
        b.referee.start()
        r.watch = [b.referee]
        after = b.commander.say(f"bring the {block_words(then.block)} from {ROOM_NAMES[then.room]}")
        b.referee.faults = [f for f in b.referee.faults if "touched" not in f]
        label, why, _ = judge_fetch(b, after, then.block)
        if label:
            return Result(False, seed, label, f"{fault}: the command after it: {why}")
    finally:
        b.kit.world.tap = None
        r.watch = watch
    ep = rec.end({"seed": seed, "stage": 3, "source": f"takeover: {fault}", "outcome": after.kind, "label": out.label})
    why = marked(ep, driven, out.label) or kept(b, ep)
    return Result(not why, seed, "limit" if why else "", why, {"manual s": manual, "stopped at s": t0, "frames": float(len(ep)),
                                                              "closest mm": 1000 * min(s.ref.closest, 9)})


def marked(ep: Episode, driven: range, label: str) -> str:
    """Are exactly the person's frames marked, with the stop's label, and the 2 s before them?"""
    at = np.array([step_of(k) for k in range(len(ep))])
    person = (at >= driven.start) & (at < driven.stop)
    first, before = int(np.argmax(person)), round(schema.PRE_ROLL_S * schema.FPS)
    soon = (np.arange(len(ep)) >= first - before) & (np.arange(len(ep)) < first)
    f = ep.frames
    if not (np.array_equal(f["is_intervention"], person) and np.array_equal(f["is_pre_roll"], soon)
            and (f["failure_stage"] == np.where(person, schema.stage_index(label), 0)).all() and ep.meta["interventions"] == 1):
        return "the person's frames are not marked right"
    return ""


def gate(first: int = 140000, runs: int = 300) -> list[Condition]:
    share = -(-runs // len(FAULTS))
    return [Condition("recorded = unrecorded, replays exactly", recorded, range(first, first + runs)),
            *(Condition(f"takeover: {name}", partial(takeover, fault=name), range(first + 1000 + i * share, first + 1000 + (i + 1) * share))
              for i, name in enumerate(FAULTS))]


