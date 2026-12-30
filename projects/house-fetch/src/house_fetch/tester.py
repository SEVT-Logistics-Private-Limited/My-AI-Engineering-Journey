"""Gate T: a difficult visitor at the page. Every answer must be right, and nothing may move when there is nothing to fetch.

A session is one visitor at the robot behind the page (``web/worker.py``), who sends the page's own messages: asks for the same room
and the same colour again, for what lies elsewhere and for a fourth block, clicks twice, does not wait, presses Reset in the middle
of a trip, takes the controls in between and carries blocks around. What the right answer is comes from the simulation, never from
what the robot remembers.
"""

from __future__ import annotations

import math
import random
import time
from collections import Counter
from functools import cache, partial
from types import SimpleNamespace

import numpy as np

from . import limits
from .command import FULL
from .executor import ROOM_NAMES, block_words
from .failures import Stop
from .gates import BLOCKS, Bench, Condition, Referee, Result, guarded, judge_fetch, judge_home, put_block
from .house import DROP, FETCH_ROOMS, HALF_M
from .manual import HELD
from .operators import Session, bring, pick_up
from .planning import sentences
from .web.worker import Demo

BUSY, DRIVING, STOPPED = "The robot is busy with a command", "Press Done first, then type a command", "Stopped by Reset"
BY_HAND = {"drives around": 0.25, "carries a block": 0.25, "moves a block": 0.3, "leaves a mess": 0.1, "presses Reset": 0.1}


@cache
def page(planner_url: str | None) -> tuple[Demo, Bench]:
    """The robot behind the page, with a referee. Kept between the sessions of one worker process."""
    demo = Demo(lambda kind, body: None, planner_url, stage=3)
    return demo, Bench(demo.kit, demo.commander, Referee(demo.kit.robot))


class Visitor:
    def __init__(self, seed: int, planner_url: str | None = None):
        self.seed, self.rng, self.count = seed, np.random.default_rng(seed), Counter()
        self.demo, self.b = page(planner_url)
        self.demo.emit, self.demo.random = self._hear, random.Random(seed)
        self.r, self.w, self.h = self.b.kit.robot, self.b.kit.world, self.b.kit.house
        self.heard: list[tuple[str, dict]] = []              # what the page was told since the visitor's last move, without the poses
        self.status: dict = {}                               # what it shows
        self.lay: dict[str, str] = {}                        # block -> the room it was last seen in
        self.typed = 0

    def _hear(self, kind: str, body: dict) -> None:
        if kind == "status":
            self.status = body
        if kind != "state":
            self.heard.append((kind, body))

    def told(self, kind: str) -> list[dict]:
        return [body for k, body in self.heard if k == kind]

    def go_on(self, seconds: float = limits.COMMAND_MAX_S + 10) -> None:
        """Wait until the robot has nothing left to do, or for so long."""
        d, end = self.demo, self.r.time + seconds
        while (d.asking or d.active) and self.r.time < end:
            if d.asking:
                time.sleep(0.001)
            d.step()

    # -- what is true ----------------------------------------------------------------------------------------------------

    def look(self) -> tuple[dict[str, str], dict[str, int]]:
        """Room -> the block in it, and block -> the drop slot it is on. A person sees that in the picture."""
        rooms, table = {}, {}
        for p in self.w.placements:
            x, y, _ = map(float, self.w.block_pose(p.block)[0])
            if (room := self.h.room_of(x, y)) in FETCH_ROOMS:
                rooms[room] = p.block
            else:
                table[p.block] = min(range(len(self.h.drop_slots)), key=lambda i: math.dist((x, y), self.h.drop_slots[i]))
        self.lay |= {block: room for room, block in rooms.items()}
        return {r: rooms[r] for r in FETCH_ROOMS if r in rooms}, table

    def right(self, block: str, room: str) -> tuple[str, list[str]]:
        """How a command must end, and what the page may say then."""
        rooms, table = self.look()
        name, here, there = block_words(block), ROOM_NAMES[room], rooms.get(room)
        if len(table) == len(BLOCKS):
            return "full", [FULL]
        if block in table:
            left = " and ".join(f"the {block_words(b)} is in {ROOM_NAMES[r]}" for r, b in rooms.items())
            return "refused", [f"That block is already on the drop table. {left.capitalize()}"]
        if there and block in (there, "ANY_BLOCK"):
            slot = min(set(range(len(BLOCKS))) - set(table.values()))
            return "success", [f"Done: {block_words(there)} from {here}, slot {slot + 1}"]
        others = [ROOM_NAMES[r] for r, b in rooms.items() if r != room and block in (b, "ANY_BLOCK")]
        if there:
            not_this = f"{here.capitalize()} has the {block_words(there)}, not the {name.split()[0]} one"
            return "nothing", [f"{not_this}. The {name} is in {others[0]}"]
        gone = [block_words(b) for b in table if self.lay[b] == room]
        if block != "ANY_BLOCK":
            end = f"The {name} is in {others[0]}"
        elif gone:
            end = f"Choose {' or '.join(others)}, or press Reset for new blocks"
        else:
            end = f"There is one in {' and one in '.join(others)}"
        return "nothing", [f"You already fetched the {b} from {here}. {end}" for b in gone] or [f"No block found in {here}. {end}"]

    def settled(self) -> None:
        """The robot is at home, and the page shows what is true: what is on the table, which rooms are empty because of that, and why
        no command can start, if none can."""
        rooms, table = self.look()
        slots = {i: b for b, i in table.items()}
        right = {"busy": "", "why": FULL if len(table) == len(BLOCKS) else "", "stopped": False, "can_drive": True,
                 "slots": [slots.get(i) for i in range(len(BLOCKS))]}
        gone = {(self.lay[b], b) for b in table if self.lay[b] not in rooms}
        shown = self.status["fetched"].items()
        if not set(shown) <= gone or {r for r, _ in shown} != {r for r, _ in gone}:
            right["fetched"] = gone
        if wrong := {k: self.status[k] for k, v in right.items() if self.status[k] != v}:
            raise Stop("plan", f"the page shows {wrong}, right is { {k: right[k] for k in wrong} }")
        if why := judge_home(self.b):
            raise Stop("navigation", why)

    # -- what the visitor does -------------------------------------------------------------------------------------------

    def words(self, block: str, room: str) -> str:
        """One of the page's buttons, or typed."""
        if self.rng.random() < 0.5:
            return f"bring the {block_words(block)} from {ROOM_NAMES[room]}"
        self.typed += 1
        pair = sentences.OBJECTS.index(block) * len(FETCH_ROOMS) + FETCH_ROOMS.index(room)
        return sentences.fetches(f"{self.seed}/{self.typed}", 1)[pair].instruction

    def ask(self, block: str, room: str) -> None:
        """A command, one in four with a double click. During a trip the visitor does not always wait either."""
        (end, answers), text = self.right(block, room), self.words(block, room)
        clicks, there = 1 + int(self.rng.random() < 0.25), self.look()[0].get(room)
        self.count["double clicks"] += clicks - 1
        self.heard.clear()
        self.b.referee.start(moved=True)
        was, at = self.r.time, self.w.data.qpos.copy()
        for _ in range(clicks):
            self.demo.handle(("instruct", text))
        refused = [FULL] * clicks if end == "full" else [BUSY] * (clicks - 1)
        if end == "success" and self.rng.random() < 0.25:
            self.go_on(self.rng.uniform(1, 20))
            self.demo.handle(("drive", True) if self.rng.random() < 0.5 else ("instruct", self.words("ANY_BLOCK", room)))
            refused.append(BUSY)
        self.go_on()
        if self.told("log"):
            raise RuntimeError(self.told("log")[0]["error"])
        errors, results = [m["message"] for m in self.told("error")], self.told("result")
        if end == "success" and len(results) == 1:
            label, why, off = judge_fetch(self.b, SimpleNamespace(**results[0]), there)
            if label:
                raise Stop(label, f"{text!r}: {why}")
            self.count["slot mm"] = max(self.count["slot mm"], off)
        elif self.r.time != was or not np.array_equal(at, self.w.data.qpos):
            raise Stop("navigation", f"{text!r}: it moved, but there was nothing to fetch")
        ends = ("success", "recovered") if end == "success" else (end,)
        good = not results if end == "full" else len(results) == 1 and results[0]["kind"] in ends and results[0]["message"] in answers
        if not good or errors != refused:
            raise Stop("plan", f"{text!r}: the page said {errors + [m['message'] for m in results]}, right is {refused + answers}")
        self.settled()

    def fetch(self) -> None:
        rooms, _ = self.look()
        room = str(self.rng.choice(list(rooms)))
        self.ask(str(self.rng.choice([rooms[room], "ANY_BLOCK"])), room)
        self.count["fetched"] += 1

    def tricks(self) -> None:
        """Two to four commands with nothing to fetch, and a sentence that no robot can do."""
        pairs = [(b, r) for b in (*BLOCKS, "ANY_BLOCK") for r in FETCH_ROOMS if self.right(b, r)[0] != "success"]
        for i in self.rng.choice(len(pairs), min(len(pairs), int(self.rng.integers(2, 5))), replace=False):
            end, answers = self.right(*pairs[i])
            self.count["a fourth block" if end == "full" else "a colour again" if end == "refused" else "a room again"
                       if answers[0].startswith("You already") else "lies elsewhere"] += 1
            self.ask(*pairs[i])
        odd = sentences.refusals(f"{self.seed}/{self.count['fetched']}", 1)[int(self.rng.integers(len(sentences.KINDS)))]
        self.heard.clear()
        self.demo.handle(("instruct", odd.instruction))
        self.go_on()
        full = len(self.look()[1]) == len(BLOCKS)
        said = [m["message"] for m in self.told("error")] if full else [m["code"] for m in self.told("result")]
        if said != [FULL if full else odd.code]:
            raise Stop("plan", f"{odd.instruction!r}: {said}")
        self.settled()

    def reset(self) -> None:
        """Reset, half the time pressed twice."""
        self.heard.clear()
        for _ in range(int(self.rng.integers(1, 3))):
            self.demo.handle(("reset",))
        self.new_blocks()

    def new_blocks(self) -> None:
        """One block in every room, none on the table, and the page has forgotten everything."""
        self.lay.clear()
        self.b.referee.start()
        rooms, table = self.look()
        if len(rooms) != len(FETCH_ROOMS) or table:
            raise Stop("plan", f"after a Reset: {rooms} in the rooms, {table} on the table")
        self.settled()

    def reset_on_the_way(self) -> None:
        """At any moment, from the reading of the sentence to the way home."""
        self.b.referee.start(moved=True)
        self.demo.handle(("instruct", self.words("ANY_BLOCK", str(self.rng.choice(list(self.look()[0]))))))
        self.go_on(0 if self.rng.random() < 0.1 else self.rng.uniform(0, 70))
        self.b.referee.check()
        going = bool(self.demo.asking or self.demo.running)
        self.count["Reset on the way"] += going
        self.reset()
        if [m["message"] for m in self.told("result")] != [STOPPED] * going:
            raise Stop("plan", f"Reset on the way: {self.told('result')}")

    def by_hand(self) -> None:
        """A turn at the controls. The robot must know afterwards what the person did to the blocks."""
        what = str(self.rng.choice(list(BY_HAND), p=list(BY_HAND.values())))
        if what == "carries a block" and not self.look()[0]:
            what = "moves a block"                            # all are on the table: it takes one off
        self.count[what] += 1
        watch, self.r.watch = self.r.watch, []                # by hand other rules hold: gate M checks them
        try:
            self.heard.clear()
            self.demo.handle(("drive", True))
            self.demo.handle(("instruct", self.words("ANY_BLOCK", "KITCHEN")))
            if [m["message"] for m in self.told("error")] != [DRIVING]:
                raise Stop("plan", f"a command while driving by hand: {self.told('error')}")
            if what == "carries a block":
                self._carry()
            elif what in ("moves a block", "leaves a mess"):
                self._put(mess=what == "leaves a mess")
            else:
                self._drive_around()
            if what == "presses Reset":
                return self.reset()
            self.demo.handle(("drive", False))
            self.go_on()
        finally:
            self.r.watch = watch
        end = self.told("manual")[-1]
        if end["on"] or end["label"] or bool(end["reset"]) != (what == "leaves a mess"):
            raise Stop(end.get("label") or "plan", f"{what}, then Done: {end}")
        if end["reset"]:
            if [m["why"] for m in self.told("world")] != [end["reset"]]:
                raise Stop("plan", f"{what}: the page does not say why there are new blocks")
            return self.new_blocks()
        self.settled()

    def _drive_around(self) -> None:
        for _ in range(int(self.rng.integers(1, 5))):
            if self.rng.random() < 0.3:
                self.demo.handle(("event", "go", str(self.rng.choice(FETCH_ROOMS))))
            keys, view = tuple(map(str, self.rng.choice(HELD, 2, replace=False))), float(self.rng.uniform(-math.pi, math.pi))
            for _ in range(round(self.rng.uniform(0.2, 3) / limits.TICK_S)):
                self.demo.handle(("controls", keys, view))
                self.demo.step()

    def _carry(self) -> None:
        """From its room to the table, with the keys."""
        s, rooms = Session(self.b, self.rng, self.demo.manual), self.look()[0]
        room = str(self.rng.choice(list(rooms)))
        z = self.w.block_pose(rooms[room])[0][2] - HALF_M
        surface = min(self.h.fetch_surfaces(room), key=lambda s: abs(s.height - z))
        keys = bool(self.rng.random() < 0.5)
        if why := pick_up(s, rooms[room], surface, room, keys) or bring(s, rooms[room], keys):
            raise Stop("grasp", f"by hand: {why}")

    def _put(self, mess: bool) -> None:
        """A block to another place: into an empty room or onto the table, or where typed commands cannot find it."""
        rooms, table = self.look()
        block = str(self.rng.choice(BLOCKS))
        room = next((r for r, b in rooms.items() if b == block), "")
        empty = [r for r in FETCH_ROOMS if r not in rooms]
        slots = [i for i in range(len(BLOCKS)) if i not in table.values()] if room else []
        yaw = float(self.rng.uniform(-math.pi / 4, math.pi / 4))
        if mess:
            put_block(self.b, block, 2.2, 1.0, 0.0, yaw)      # the floor of the hall
        elif slots and (not empty or self.rng.random() < 0.5):
            x, y = self.h.drop_slots[int(self.rng.choice(slots))]
            put_block(self.b, block, x, y, self.h.surfaces[DROP].height, yaw)
        else:
            surfaces = self.h.fetch_surfaces(str(self.rng.choice(empty)))
            s = surfaces[int(self.rng.integers(len(surfaces)))]
            put_block(self.b, block, float(self.rng.uniform(*s.spawn[::2])), float(self.rng.uniform(*s.spawn[1::2])), s.height, yaw)
        for _ in range(25):                                   # it settles
            self.demo.step()


@guarded
def visit(seed: int, planner_url: str | None = None) -> Result:
    """Blocks until the table is full, with tricks before each, and once a turn by hand: at the start, in between or when the table is
    full. Then Reset, also on the way."""
    v = Visitor(seed, planner_url)
    v.reset()
    by_hand, n, full = int(v.rng.integers(len(BLOCKS) + 1)), 0, False
    while not full or n <= by_hand:
        if n == by_hand:
            v.by_hand()
        v.tricks()
        full = len(v.look()[1]) == len(BLOCKS)
        if not full:
            v.fetch()
        n += 1
    v.reset()
    if v.rng.random() < 0.5:
        v.fetch()
    v.reset_on_the_way()
    v.fetch()
    v.tricks()
    return Result(True, seed, numbers={k: float(x) for k, x in v.count.items()})


def gate(first: int = 155000, runs: int = 300, planner_url: str | None = None) -> list[Condition]:
    return [Condition("a difficult visitor", partial(visit, planner_url=planner_url), range(first, first + runs))]
