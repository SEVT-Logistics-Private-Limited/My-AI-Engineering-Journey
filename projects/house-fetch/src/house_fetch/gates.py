"""The release tests of gates S1 to S3, one function per test. ``scripts/verify_house.py`` runs them in parallel.

A test gets a seed and returns a ``Result``. It may use the simulator's truth to judge; the robot never does. A
``Referee`` watches every control step of every test for broken limits and forbidden touches.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache, partial
from typing import Any

import mujoco
import numpy as np

from . import base, limits
from .arm import TUCK
from .command import Commander
from .executor import ROOM_NAMES, block_words
from .failures import Stop
from .find import find, stand
from .house import DROP, FETCH_ROOMS, FLOOR_PICK, HALF_M, House
from .kit import Kit
from .motion import tuck
from .nav import Map
from .pick import pick
from .place import place
from .planning import sentences
from .robot import Robot, labelled, run, wait, wrap
from .world import Placement, fold_quarter

ARRIVE_M, ARRIVE_RAD = 0.01, math.radians(1)
SLOT_M = 0.05
SLIP_M = 0.01
# Stage 3: the robot claims to be within three standard deviations of its estimate. One stretch without markers in 3,000 goes past
# that by chance (docs/failures.md, H25); five mean the estimate is wrong.
CLAIM_MOST = 5 / 3
BLOCKS = ("RED_BLOCK", "BLUE_BLOCK", "GREEN_BLOCK")


@dataclass
class Result:
    ok: bool
    seed: int
    label: str = ""                     # stage label of a failure
    why: str = ""
    numbers: dict[str, float] = field(default_factory=dict)


class Broken(Exception):
    """The referee saw a limit broken or something touched."""


class Referee:
    """Checks every control step: speeds, accelerations, arm folded while driving, and what blocks touch."""

    def __init__(self, robot: Robot):
        self.r, self.w = robot, robot.world
        self.last = np.zeros(3)
        self.faults: list[str] = []
        self.off_m = self.off_turn = self.blind = self.share = 0.0   # Stage 3: the estimate against the truth, worst of the run
        robot.watch.append(self)

    def start(self, moved: bool = False) -> None:
        """A new run. ``moved``: a person has moved blocks, so they lie right where they are now."""
        self.last = np.zeros(3)
        self.faults = []
        self.off_m = self.off_turn = self.blind = self.share = 0.0
        # blocks in play and what each may touch besides the hand
        self.at = {p.block: {DROP, *(self.w.block_touching(p.block) if moved else ["floor" if p.surface == FLOOR_PICK else p.surface])}
                   for p in self.w.placements}

    def __call__(self, r: Robot) -> None:
        v, dt = r.velocity, limits.TICK_S
        speed, step = math.hypot(v[0], v[1]), math.hypot(v[0] - self.last[0], v[1] - self.last[1])
        carrying = r.carrying is not None
        top = limits.SPEED_CARRY if carrying else limits.SPEED_EMPTY
        turn = limits.TURN_CARRY if carrying else limits.TURN_EMPTY
        if speed > top + 1e-6 or abs(v[2]) > turn + 1e-6:
            self.faults.append(f"too fast: {speed:.2f} m/s, {math.degrees(v[2]):.0f} deg/s")
        if step > limits.ACCEL * dt + 1e-6:
            self.faults.append(f"accelerated at {step / dt:.2f} m/s2")
        if speed > limits.SPEED_FINAL + 1e-6 and np.abs(r.q - TUCK).max() > 1e-6:
            self.faults.append("drove with the arm out")
        self.last = v.copy()
        w = self.w
        if r.where:
            off, turn = gap(r.pose, w.base_pose())
            self.off_m, self.off_turn = max(self.off_m, off), max(self.off_turn, turn)
            self.blind = max(self.blind, r.where.blind)
            self.share = max(self.share, off / (r.where.unsure() + 0.002))
            if self.share > CLAIM_MOST:
                self.faults.append(f"{1000 * off:.0f} mm off its estimate, but sure to {1000 * r.where.unsure():.0f} mm")
        for g1, g2 in w.data.contact.geom[:w.data.ncon]:
            for a, b in ((g1, g2), (g2, g1)):
                if w.is_block[a] and not w.is_hand[b]:
                    name = w.block_of_geom[int(a)]
                    other = w.model.geom(b).name
                    if name in self.at and other not in self.at[name]:
                        self.faults.append(f"{name} touched {other or 'the robot'}")

    def check(self) -> None:
        if self.faults:
            raise Broken(self.faults[0])

    def estimate(self) -> dict[str, float]:
        """How well the robot knew where it was (Stage 3), for the log of every run."""
        return {"estimate off mm": 1000 * self.off_m, "off deg": math.degrees(self.off_turn), "blind m": self.blind,
                "of its claim": self.share} if self.r.where else {}


@dataclass
class Bench:
    """A robot with a referee, kept between runs of one worker process."""

    kit: Kit
    commander: Commander
    referee: Referee
    numbers: dict[str, float] = field(default_factory=dict)          # extra measurements of the test being run

    def reset(self, seed: int, use: dict[str, str] | None = None, start: tuple | None = None, believed: tuple | None = None,
              empty: tuple[str, ...] = (), slip: bool = False, put: tuple[str, str] | None = None) -> list[Placement]:
        blocks = self.kit.world.reset(seed, use, arm=TUCK, start=start, empty=empty, put=put)
        self.commander.executor.new_world(seed if slip else None)
        if believed:
            self.kit.robot.reset(believed)
        self.referee.start()
        return blocks


@cache
def bench(door: float | None = None) -> Bench:
    kit = Kit(House.load(robot_door_width=door))
    c = Commander(kit)
    return Bench(kit, c, Referee(kit.robot))


def in_use(b: Bench, surface: str | None = None, stage: int = 1) -> dict[str, str]:
    h = b.kit.house
    use = {r: h.stage_surface(r, stage).name for r in FETCH_ROOMS}
    if surface:
        use[h.surfaces[surface].room] = surface
    return use


def guarded(test: Callable[..., Result]) -> Callable[..., Result]:
    """Turn every way a test can end badly into a failed result with a label."""
    def go(seed: int, **kw: Any) -> Result:
        try:
            return test(seed, **kw)
        except Stop as e:
            return Result(False, seed, e.label, e.reason)
        except Broken as e:
            return Result(False, seed, "limit", str(e))
        except Exception as e:                                      # a crash is a failure too, never a skipped run
            return Result(False, seed, "crash", f"{type(e).__name__}: {e}")
    return go


def gap(pose: tuple[float, float, float], goal: tuple[float, float, float]) -> tuple[float, float]:
    return math.hypot(pose[0] - goal[0], pose[1] - goal[1]), abs(wrap(pose[2] - goal[2]))


# -- S1-A ----------------------------------------------------------------------------------------------------------------

@guarded
def drive(seed: int, room: str, door: float | None = None, stage: int = 1) -> Result:
    """Hall, room, hall. The start is moved by up to 5 cm and 10 degrees."""
    b = bench(door)
    kit, rng = b.kit, np.random.default_rng(seed)
    r, home = kit.robot, kit.house.home
    d, a = 0.05 * math.sqrt(rng.random()), rng.uniform(-math.pi, math.pi)
    start = (home[0] + d * math.cos(a), home[1] + d * math.sin(a), home[2] + math.radians(rng.uniform(-10, 10)))
    b.reset(seed, start=start)
    s = kit.house.stage_surface(room, stage)
    run(r, labelled("navigation", base.go_to_surface(r, kit.map, s)))
    there = gap(kit.world.base_pose(), (*s.approach, s.heading))
    run(r, labelled("navigation", base.go_to(r, kit.map, home[:2], home[2])))
    back = gap(kit.world.base_pose(), home)
    b.referee.check()
    ok = max(there[0], back[0]) <= ARRIVE_M and max(there[1], back[1]) <= ARRIVE_RAD
    return Result(ok, seed, "" if ok else "navigation", "" if ok else f"stopped {1000 * max(there[0], back[0]):.0f} mm off",
                  {"stop mm": 1000 * max(there[0], back[0]), "stop deg": math.degrees(max(there[1], back[1])), "s": r.time})


# -- S1-B ----------------------------------------------------------------------------------------------------------------

def at_surface(b: Bench, seed: int, surface: str, empty: bool = False) -> Placement | None:
    """A new world with the robot standing at a surface."""
    s = b.kit.house.surfaces[surface]
    blocks = b.reset(seed, in_use(b, surface), start=(*s.approach, s.heading), empty=(s.room,) if empty else ())
    return next((p for p in blocks if p.room == s.room), None)


@guarded
def look(seed: int, surface: str) -> Result:
    b = bench()
    p = at_surface(b, seed, surface)
    seen = run(b.kit.robot, find(b.kit, b.kit.house.surfaces[surface]))
    b.referee.check()
    if seen is None or seen.block != p.block:
        return Result(False, seed, "perception", f"saw {seen and seen.block}, there is {p.block}")
    at, yaw = b.kit.world.block_pose(p.block)[0], b.kit.world.block_yaw(p.block)
    err = 1000 * math.hypot(seen.x - at[0], seen.y - at[1])
    return Result(err <= 10, seed, "" if err <= 10 else "perception", "" if err <= 10 else f"{err:.1f} mm off",
                  {"error mm": err, "turn deg": abs(math.degrees(fold_quarter(seen.yaw - yaw)))})


@guarded
def look_empty(seed: int, surfaces: tuple[str, ...]) -> Result:
    b = bench()
    surface = surfaces[seed % len(surfaces)]
    at_surface(b, seed, surface, empty=True)
    seen = run(b.kit.robot, find(b.kit, b.kit.house.surfaces[surface]))
    b.referee.check()
    return Result(seen is None, seed, "" if seen is None else "perception", "" if seen is None else f"saw {seen.block}")


# -- S1-C, D, E ------------------------------------------------------------------------------------------------------------

def hold(b: Bench, seed: int, surface: str) -> Placement:
    p, s, r = at_surface(b, seed, surface), b.kit.house.surfaces[surface], b.kit.robot
    seen = run(r, find(b.kit, s))
    if seen is None:
        raise Stop("perception", "no block seen")
    run(r, pick(b.kit, s, seen))
    return p


@guarded
def grip(seed: int, surface: str) -> Result:
    """Find, pick, and still hold it a second later."""
    b = bench()
    p, r, w = hold(b, seed, surface), b.kit.robot, b.kit.world
    run(r, wait(1.0))
    b.referee.check()
    up = w.block_pose(p.block)[0][2] - b.kit.house.surfaces[surface].height - HALF_M
    ok = up >= 0.08 and w.block_touching(p.block) == {"hand"} and r.carrying == p.block
    return Result(ok, seed, "" if ok else "grasp", "" if ok else f"lifted {1000 * up:.0f} mm, touching {w.block_touching(p.block)}",
                  {"tries": 1 + len(b.commander.executor.retries), "lifted mm": 1000 * up})


def in_hand(b: Bench, block: str) -> np.ndarray:
    d, i = b.kit.world.data, b.kit.world.pinch
    return d.site_xmat[i].reshape(3, 3).T @ (b.kit.world.block_pose(block)[0] - d.site_xpos[i])


@guarded
def carry(seed: int, surface: str) -> Result:
    """Pick, fold, and drive home to the drop table: how far does the block slip?"""
    b = bench()
    p, r, kit = hold(b, seed, surface), b.kit.robot, b.kit
    before = in_hand(b, p.block)
    run(r, labelled("carry", tuck(kit)))
    run(r, labelled("carry", base.go_to_surface(r, kit.map, kit.house.surfaces[DROP])))
    b.referee.check()
    slip = float(np.linalg.norm(in_hand(b, p.block) - before))
    ok = slip <= SLIP_M and r.carrying == p.block
    return Result(ok, seed, "" if ok else "carry", "" if ok else f"slipped {1000 * slip:.1f} mm", {"slip mm": 1000 * slip})


def teleport(b: Bench, pose: tuple[float, float, float], block: str) -> None:
    """Move the robot and the block in its hand together (tests only: saves the drive)."""
    w, d, r = b.kit.world, b.kit.world.data, b.kit.robot
    old = w.base_pose()
    turn = pose[2] - old[2]
    c, s = math.cos(turn), math.sin(turn)
    i, v = w.block_q[block], w.block_v[block]
    dx, dy = d.qpos[i] - old[0], d.qpos[i + 1] - old[1]
    d.qpos[i:i + 2] = pose[0] + c * dx - s * dy, pose[1] + s * dx + c * dy
    q = np.zeros(4)
    mujoco.mju_mulQuat(q, np.array([math.cos(turn / 2), 0, 0, math.sin(turn / 2)]), d.qpos[i + 3:i + 7].copy())
    d.qpos[i + 3:i + 7] = q
    d.qvel[v:v + 6] = 0
    d.qpos[w.base_q] = d.ctrl[w.base_u] = pose
    mujoco.mj_forward(w.model, d)
    r.pose, r.true_set, r._last_true = np.array(pose, float), np.array(pose, float), np.array(pose, float)


def judge_slot(b: Bench, block: str, slot: int) -> tuple[str, float]:
    """Why a delivered block is not good ('' if it is), and its distance from the slot in mm."""
    w, want = b.kit.world, b.kit.house.drop_slots[slot]
    at = w.block_pose(block)[0]
    off = math.hypot(at[0] - want[0], at[1] - want[1])
    top = b.kit.house.surfaces[DROP].height
    if off > SLOT_M:
        return f"{1000 * off:.0f} mm from the slot", 1000 * off
    if not w.block_upright(block) or abs(at[2] - top - HALF_M) > 0.003:
        return "not flat on the table", 1000 * off
    if not w.block_still(block):
        return "still moving", 1000 * off
    if w.block_touching(block) != {DROP}:
        return f"touching {w.block_touching(block)}", 1000 * off
    return "", 1000 * off


@guarded
def put(seed: int, slot: int, surfaces: tuple[str, ...]) -> Result:
    b = bench()
    p, kit, r = hold(b, seed, surfaces[seed % len(surfaces)]), b.kit, b.kit.robot
    run(r, labelled("carry", tuck(kit)))
    teleport(b, stand(kit.house.surfaces[DROP], 0.0), p.block)
    run(r, wait(0.2))
    run(r, place(kit, slot))
    b.referee.check()
    why, off = judge_slot(b, p.block, slot)
    return Result(not why, seed, "place" if why else "", why, {"slot mm": off, "repairs": len(b.commander.executor.retries)})


# -- full commands ---------------------------------------------------------------------------------------------------------

def judge_home(b: Bench) -> str:
    d, a = gap(b.kit.world.base_pose(), b.kit.house.home)
    r = b.kit.robot
    if d > 0.05 or a > math.radians(5):
        return f"{100 * d:.1f} cm and {math.degrees(a):.1f} deg from home"
    if not r.tucked() or r.carrying or r.finger_gap() < 0.06:
        return "the arm is not folded and empty"
    return ""


def judge_fetch(b: Bench, out: Any, block: str, surface: str = "") -> tuple[str, str, float]:
    """(label, why, slot error) for a command that should have delivered ``block``, and driven only to ``surface`` for it."""
    if out.kind not in ("success", "recovered"):
        return out.label or "plan", out.message, 0.0
    b.referee.check()
    if out.block != block:
        return "plan", f"delivered {out.block}, not {block}", 0.0
    if surface and out.visited != [surface]:
        return "perception", f"drove to {' and '.join(out.visited)}, the block was on {surface}", 0.0
    why, off = judge_slot(b, block, out.slot)
    if why:
        return "place", why, off
    if why := judge_home(b):
        return "navigation", why, off
    if out.seconds > limits.COMMAND_MAX_S:
        return "limit", f"took {out.seconds:.0f} s", off
    return "", "", off


@guarded
def fetch(seed: int, surface: str, stage: int = 1) -> Result:
    """The whole job with the camera only, asked by a sentence and planned by the reference planner."""
    b = bench()
    ex = b.commander.executor
    use = in_use(b, surface)
    blocks = b.reset(seed, use, slip=stage == 3)
    ex.use_stage(3) if stage == 3 else ex.use_stage(stage, use)
    p = next(x for x in blocks if x.surface == surface)
    rng = np.random.default_rng(seed)
    name = block_words(p.block if rng.random() < 0.75 else "ANY_BLOCK")
    out = b.commander.say(f"bring the {name} from {ROOM_NAMES[p.room]}")
    label, why, off = judge_fetch(b, out, p.block, surface)
    return Result(not label, seed, label, why, {"slot mm": off, "s": out.seconds, "recovered": float(out.kind == "recovered"),
                                                **b.referee.estimate()})


@guarded
def missing(seed: int, surfaces: tuple[str, ...], stage: int = 1, kind: str = "both") -> Result:
    """An empty room, or another colour than asked: say so, and where the block is, without moving."""
    b = bench()
    ex, w = b.commander.executor, b.kit.world
    rng = np.random.default_rng(seed)
    surface = surfaces[seed % len(surfaces)]
    room, use = b.kit.house.surfaces[surface].room, in_use(b, surface)
    empty = kind == "empty" or (kind == "both" and rng.random() < 0.5)
    blocks = b.reset(seed, use, empty=(room,) if empty else (), slip=stage == 3)
    ex.use_stage(3) if stage == 3 else ex.use_stage(stage, use)
    there = next((p for p in blocks if p.room == room), None)
    asked = str(rng.choice([x for x in BLOCKS if there is None or x != there.block]))
    before = w.data.qpos.copy()
    out = b.commander.say(f"get the {block_words(asked)} from {ROOM_NAMES[room]}")
    b.referee.check()
    want = f"No block found in {ROOM_NAMES[room]}" if there is None else \
        f"{ROOM_NAMES[room].capitalize()} has the {block_words(there.block)}, not the {block_words(asked).split()[0]} one"
    if lies := next((p.room for p in blocks if p.block == asked), None):
        want += f". The {block_words(asked)} is in {ROOM_NAMES[lies]}"
    if out.kind != "nothing" or out.message != want:
        return Result(False, seed, out.label or "perception", f"said {out.message!r}, should be {want!r}")
    moved = b.kit.robot.time > 0 or not np.array_equal(before, w.data.qpos)
    return Result(not moved, seed, "navigation" if moved else "", "it moved, but there was nothing to fetch" if moved else "")


REFUSALS = (*sentences.KINDS, "not or except", "no block named", "from the hall", "two colours", "blank", "too long",
            "table full", "already delivered", "not at home", "room not reachable")


@guarded
def refuse(seed: int) -> Result:
    """Every kind of refusal in the spec: the right code, and nothing moves."""
    b = bench()
    kind = REFUSALS[seed % len(REFUSALS)]
    rng = np.random.default_rng(seed)
    b.reset(seed)
    ex, w = b.commander.executor, b.kit.world
    ex.use_stage(1)
    text, code = f"bring the red block from {ROOM_NAMES[FETCH_ROOMS[seed % 3]]}", "PLAN_NOT_POSSIBLE"
    keep = b.kit.map
    if kind in sentences.KINDS:
        s = sentences.refusals(str(seed), 1)[sentences.KINDS.index(kind)]
        text, code = s.instruction, s.code
    elif kind == "not or except":
        text = str(rng.choice([f"don't {text}", f"never {text}", f"{text} but not now", f"{text} without the arm"]))
        code = "INVALID_REQUEST"
    elif kind == "no block named":
        text, code = str(rng.choice(["go to the kitchen", "dance", "come here", "clean bedroom 1"])), "UNSUPPORTED_OBJECT"
    elif kind == "from the hall":
        text = str(rng.choice(["bring the red block from the hall", "get the cube from the living room",
                               "take the block from the drop table"]))
    elif kind == "two colours":
        text, code = "bring the red block and the green cube from the kitchen", "INVALID_REQUEST"
    elif kind == "blank":
        text, code = " " * int(rng.integers(1, 9)), "INVALID_REQUEST"
    elif kind == "too long":
        text, code = text + " please" * 30, "INVALID_REQUEST"
    elif kind == "table full":
        ex.slots.update(enumerate(BLOCKS))
    elif kind == "already delivered":
        ex.slots[0] = "RED_BLOCK"
    elif kind == "not at home":
        ex.kit.robot.pose[0] += 0.3
    else:
        s = b.kit.house.stage_surface(FETCH_ROOMS[seed % 3], 1)
        x, y = s.approach
        b.kit.map = Map(b.kit.house, extra=((x - 0.3, y - 0.3, x + 0.3, y + 0.3),))
    before = w.data.qpos.copy()
    try:
        out = b.commander.say(text)
    finally:
        b.kit.map = keep
    still = bool(np.array_equal(before, w.data.qpos))
    if out.kind == "refused" and out.code == code and still and out.message:
        return Result(True, seed)
    return Result(False, seed, "plan", f"{kind}: {text!r} gave {out.kind} {out.code or out.label}, moved: {not still}")


# -- mixed -------------------------------------------------------------------------------------------------------------------

EPISODE = 6                             # commands in one world


@guarded
def mixed(seed: int, stages: tuple[int, ...] = (1,), search: bool = False) -> Result:
    """Six commands in a row in one world: any block, room and slot, refusals, empty rooms and wrong colours."""
    b = bench()
    rng = np.random.default_rng(seed)
    h, w, ex = b.kit.house, b.kit.world, b.commander.executor
    use = {r: h.stage_surface(r, int(rng.choice(stages))).name for r in FETCH_ROOMS}
    room_of = {p.room: p.block for p in b.reset(seed, use, slip=search)}
    ex.use_stage(3) if search else ex.use_stage(1, use)
    numbers = {"fetched": 0.0, "refused": 0.0, "nothing": 0.0, "recovered": 0.0, "slot mm": 0.0, "s": 0.0}
    for n in range(EPISODE):
        kind = rng.choice(["fetch", "fetch", "fetch", "refuse", "wrong"]) if len(ex.slots) < 3 else "refuse"
        b.referee.start()
        before = w.data.qpos.copy()
        if kind == "refuse":
            s = sentences.refusals(f"{seed}/{n}", 1)[int(rng.integers(len(sentences.KINDS)))]
            out = b.commander.say(s.instruction)
            want = "PLAN_NOT_POSSIBLE" if len(ex.slots) == 3 else s.code
            if out.kind != "refused" or out.code != want or not np.array_equal(before, w.data.qpos):
                return Result(False, seed, "plan", f"command {n}: {s.instruction!r} gave {out.kind} {out.code}")
            numbers["refused"] += 1
            continue
        room = str(rng.choice(FETCH_ROOMS))
        there = room_of.get(room)
        free = [x for x in BLOCKS if x not in ex.slots.values()]
        if kind == "fetch" and there:
            asked = there if rng.random() < 0.7 else "ANY_BLOCK"
        else:
            asked = str(rng.choice([x for x in free if x != there] or ["ANY_BLOCK"]))
        s = sentences.fetches(f"{seed}/{n}", 1)[sentences.OBJECTS.index(asked) * 3 + FETCH_ROOMS.index(room)]
        out = b.commander.say(s.instruction)
        if there and asked in (there, "ANY_BLOCK"):
            label, why, off = judge_fetch(b, out, there, use[room])
            if label:
                return Result(False, seed, label, f"command {n}: {s.instruction!r}: {why}")
            numbers["slot mm"] = max(numbers["slot mm"], off)
            numbers["fetched"] += 1
            numbers["recovered"] += out.kind == "recovered"
            del room_of[room]
        else:
            b.referee.check()
            seen = [there] if there else []
            if out.kind != "nothing" or out.seen != seen or out.visited or judge_home(b):
                return Result(False, seed, out.label or "perception", f"command {n}: {s.instruction!r}: {out.kind} {out.message}")
            numbers["nothing"] += 1
        numbers["s"] = max(numbers["s"], out.seconds)
    for i, block in ex.slots.items():                               # earlier blocks must still stand where they were put
        if why := judge_slot(b, block, i)[0]:
            return Result(False, seed, "place", f"slot {i + 1} at the end: {why}")
    return Result(True, seed, numbers=numbers)


# -- the gates ----------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Condition:
    name: str
    test: Callable[..., Result]
    seeds: range
    commands: int = 1                   # commands per seed, for the count in the report


def stage1(first: int = 100000, first_mixed: int = 190000, runs: int = 300, long: int = 3000) -> list[Condition]:
    h = House.load()
    one = tuple(h.stage_surface(r, 1).name for r in FETCH_ROOMS)
    todo: list[tuple[str, Callable[..., Result], int]] = [
        *[(f"A drive to {r}", partial(drive, room=r), runs) for r in FETCH_ROOMS],
        ("A drive, 80 cm doors", drive_narrow, runs),
        *[(f"B find on {s}", partial(look, surface=s), runs) for s in one],
        ("B empty surface", partial(look_empty, surfaces=one), runs),
        *[(f"C pick on {s}", partial(grip, surface=s), runs) for s in one],
        *[(f"D carry from {s}", partial(carry, surface=s), runs) for s in one],
        *[(f"E place on slot {i + 1}", partial(put, slot=i, surfaces=one), runs) for i in range(3)],
        *[(f"full command, {s}", partial(fetch, surface=s), runs) for s in one],
        ("block missing or other colour", partial(missing, surfaces=one), runs),
        ("refusals", refuse, min(144, runs))]
    out, at = [], first
    for name, test, n in todo:
        out.append(Condition(name, test, range(at, at + n)))
        at += n
    n = math.ceil(long / EPISODE)
    return [*out, Condition("mixed in a row", mixed, range(first_mixed, first_mixed + n), EPISODE)]


def drive_narrow(seed: int) -> Result:
    return drive(seed, room=FETCH_ROOMS[seed % 3], door=0.80)


def stage2(first: int = 120000, first_mixed: int = 193000, runs: int = 300, long: int = 3000) -> list[Condition]:
    h = House.load()
    names = [h.stage_surface(r, s).name for s in (2, 1) for r in FETCH_ROOMS]
    n = math.ceil(long / EPISODE)
    return [*[Condition(f"full command, {s}", partial(fetch, surface=s), range(first + i * runs, first + (i + 1) * runs))
              for i, s in enumerate(names)],
            Condition("mixed over six surfaces", partial(mixed, stages=(1, 2)), range(first_mixed, first_mixed + n), EPISODE)]


# -- Stage 3 -----------------------------------------------------------------------------------------------------------------

NEAR_M, NEAR_RAD = 0.01, math.radians(2)
TOUR = 3                                # surfaces per run


@guarded
def arrive(seed: int) -> Result:
    """With wheels that slip: drive to surface after surface. How far is the robot from where it thinks it is at each?"""
    b = bench()
    kit, r, rng = b.kit, b.kit.robot, np.random.default_rng(seed)
    b.reset(seed, slip=True)
    off = turn = 0.0
    for name in rng.permutation(list(kit.house.surfaces))[:TOUR]:
        s = kit.house.surfaces[str(name)]
        run(r, labelled("navigation", base.go_to_surface(r, kit.map, s)))
        d, a = gap(kit.world.base_pose(), (*s.approach, s.heading))
        off, turn = max(off, d), max(turn, a)
    b.referee.check()
    ok = off <= NEAR_M and turn <= NEAR_RAD
    return Result(ok, seed, "" if ok else "navigation", "" if ok else f"{1000 * off:.1f} mm and {math.degrees(turn):.1f} deg off",
                  {"stop mm": 1000 * off, "stop deg": math.degrees(turn), "s": r.time, **b.referee.estimate()})


def spots(house: House, room: str) -> list[tuple[str, float, float]]:
    """15 places in a room: six on its smaller surface and nine on the larger one, corners, edges and middle."""
    small, large = sorted(house.fetch_surfaces(room), key=lambda s: s.spawn[2] - s.spawn[0])
    return [(s.name, float(x), float(y)) for s, deep in ((small, 2), (large, 3))
            for x in np.linspace(s.spawn[0], s.spawn[2], 3) for y in np.linspace(s.spawn[1], s.spawn[3], deep)]


def put_block(b: Bench, block: str, x: float, y: float, height: float, yaw: float = 0.0) -> None:
    w = b.kit.world
    i, v = w.block_q[block], w.block_v[block]
    w.data.qpos[i:i + 7] = x, y, height + b.kit.house.block_size / 2 + 5e-4, math.cos(yaw / 2), 0, 0, math.sin(yaw / 2)
    w.data.qvel[v:v + 6] = 0
    mujoco.mj_forward(w.model, w.data)


@guarded
def anywhere(seed: int, room: str) -> Result:
    """The block lies in one of the room's 15 places, in turn. The robot is told only the room."""
    b, rng = bench(), np.random.default_rng(seed)
    h, places = b.kit.house, spots(b.kit.house, room)
    surface, x, y = places[seed % len(places)]
    use = {r: str(rng.choice([s.name for s in h.fetch_surfaces(r)])) for r in FETCH_ROOMS} | {room: surface}
    p = next(p for p in b.reset(seed, use, slip=True) if p.room == room)
    put_block(b, p.block, x, y, h.surfaces[surface].height, p.yaw)
    b.commander.executor.use_stage(3)
    out = b.commander.say(f"bring the {block_words(str(rng.choice([p.block, 'ANY_BLOCK'])))} from {ROOM_NAMES[room]}")
    label, why, off = judge_fetch(b, out, p.block, surface)
    return Result(not label, seed, label, f"{p.block} at ({x:.2f}, {y:.2f}): {why}" if why else "",
                  {"slot mm": off, "s": out.seconds, "recovered": float(out.kind == "recovered"), **b.referee.estimate()})


def stage3(first: int = 130000, first_mixed: int = 196000, runs: int = 300, long: int = 3000) -> list[Condition]:
    h = House.load()
    names = tuple(s.name for r in FETCH_ROOMS for s in h.fetch_surfaces(r))
    todo: list[tuple[str, Callable[..., Result], int]] = [
        ("position at every surface", arrive, math.ceil(runs / TOUR)),
        *[(f"search, block on {s}", partial(fetch, surface=s, stage=3), runs) for s in names],
        ("room with no block", partial(missing, surfaces=names, stage=3, kind="empty"), runs),
        ("room with another colour", partial(missing, surfaces=names, stage=3, kind="colour"), runs),
        *[(f"straight to the block, 15 places in {ROOM_NAMES[r]}", partial(anywhere, room=r), round(1.15 * runs)) for r in FETCH_ROOMS]]
    out, at = [], first
    for name, test, n in todo:
        out.append(Condition(name, test, range(at, at + n), TOUR if test is arrive else 1))
        at += n
    n = math.ceil(long / EPISODE)
    return [*out, Condition("mixed: everything", partial(mixed, stages=(1, 2), search=True), range(first_mixed, first_mixed + n), EPISODE)]
