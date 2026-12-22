"""Running a plan: the six steps of Plan Spec v3, each reported as running, done, recovered or stopped with a label.

Planning and checking the plan are in ``planning/client.py``. The executor keeps what the robot remembers between
commands: which drop slots are taken. Blocks stay where they are until ``new_world``.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field

from . import base, limits
from .failures import Stop
from .find import find
from .house import DROP, FETCH_ROOMS, Surface
from .kit import CLEARANCE_M, FREE_SPEED, Kit
from .motion import tuck
from .nav import NoRoute
from .pick import pick
from .place import place
from .robot import Skill, labelled, run, wrap

HOME_TOL_M, HOME_TOL_RAD = 0.05, math.radians(5)
ROOM_NAMES = {"KITCHEN": "the kitchen", "BEDROOM_1": "bedroom 1", "BEDROOM_2": "bedroom 2", "HALL": "the hall"}
Event = tuple[str, str, str]            # step (GO_TO, FIND ...), state (running, done, recovered, stopped), text


def block_words(block: str) -> str:
    return {"ANY_BLOCK": "block"}.get(block, block.lower().replace("_", " "))


@dataclass
class Outcome:
    """How a command ended. ``success``, ``recovered`` and ``nothing`` (a correct 'not there') are good endings."""

    kind: str                           # success, recovered, nothing, refused, stopped
    message: str
    label: str = ""
    code: str = ""                      # the planner's error code when refused
    block: str | None = None
    slot: int | None = None
    seconds: float = 0.0
    seen: list[str] = field(default_factory=list)
    planner: str = ""                   # service or fallback

    @property
    def ok(self) -> bool:
        return self.kind in ("success", "recovered", "nothing")


class Executor:
    def __init__(self, kit: Kit, report: Callable[[Event], None] | None = None):
        self.kit = kit
        self.report = report or (lambda event: None)
        self.slots: dict[int, str] = {}                     # drop slot -> block
        self.surfaces: dict[str, list[Surface]] = {}
        self.retries: list[str] = []
        self._step = "GO_TO"                                # the step being run, for reports
        kit.say = self._heard
        self.use_stage(1)

    def use_stage(self, stage: int, in_use: dict[str, str] | None = None) -> None:
        """Which surfaces to look at in each room. Stages 1 and 2 are told; Stage 3 searches the whole room."""
        h = self.kit.house
        if in_use:
            self.surfaces = {r: [h.surfaces[in_use[r]]] for r in FETCH_ROOMS}
        elif stage in (1, 2):
            self.surfaces = {r: [h.stage_surface(r, stage)] for r in FETCH_ROOMS}
        else:
            self.surfaces = {r: h.fetch_surfaces(r) for r in FETCH_ROOMS}

    def new_world(self, slip: int | None = None) -> None:
        """Forget everything about blocks: call after the world was reset. ``slip``: the seed of the wheels' flaws (Stage 3)."""
        self.kit.robot.reset()
        self.kit.check.keep(CLEARANCE_M)
        if slip is not None:
            self.kit.lose_position(slip)
        self.kit.free_speed = FREE_SPEED
        self.slots.clear()
        self.retries.clear()

    # -- facts for the planner -----------------------------------------------------------------------------------------

    def at_home(self) -> bool:
        r, home = self.kit.robot, self.kit.house.home
        return bool(math.hypot(r.pose[0] - home[0], r.pose[1] - home[1]) <= HOME_TOL_M
                    and abs(wrap(r.pose[2] - home[2])) <= HOME_TOL_RAD and r.tucked())

    def free_slots(self) -> list[int]:
        return [i for i in range(len(self.kit.house.drop_slots)) if i not in self.slots]

    def scene(self) -> dict:
        r, h = self.kit.robot, self.kit.house
        room = h.room_of(float(r.pose[0]), float(r.pose[1]))
        return {"robot_at": "HALL" if self.at_home() else room if room in FETCH_ROOMS else None,
                "holding": r.carrying, "free_drop_slots": len(self.free_slots()),
                "delivered": [self.slots[i] for i in sorted(self.slots)],
                "rooms": [{"name": n, "reachable": self.reachable(n)} for n in FETCH_ROOMS]}

    def reachable(self, room: str) -> bool:
        m, h = self.kit.map, self.kit.house
        try:
            return all(len(m.route(h.home[:2], m.park(s), 0.5).xy) > 0 for s in self.surfaces[room])
        except NoRoute:
            return False

    # -- running -------------------------------------------------------------------------------------------------------

    def execute(self, plan: dict) -> Outcome:
        """Run a checked plan to its end (command line, tests and gates). The page steps ``skill`` itself."""
        return run(self.kit.robot, self.skill(plan))

    def skill(self, plan: dict) -> Skill:
        """The whole command as one skill. Returns an ``Outcome``; never raises ``Stop``."""
        r = self.kit.robot
        start, self.retries = r.time, []
        r.deadline = start + limits.COMMAND_MAX_S
        self._step = "GO_TO"
        try:
            out = yield from self._steps(plan["steps"])
        except Stop as e:
            r.freeze()
            self.report((self._step, "stopped", str(e)))
            out = Outcome("stopped", f"Stopped safely: {e.reason}", label=e.label, block=r.carrying)
        r.deadline = math.inf
        out.seconds = r.time - start
        return out

    def _steps(self, steps: list[dict]) -> Skill:
        kit, r = self.kit, self.kit.robot
        room, wanted = steps[0]["location"], steps[1]["object"]
        found, surface, others = None, None, []
        yield from self._leave()
        if why := (yield from labelled("navigation", base.find_place(r, kit.map))):
            raise Stop("navigation", why)
        for s in self.route_order(room):
            self._at("GO_TO", "running", f"driving to {ROOM_NAMES[room]}")
            yield from self._leave()
            yield from labelled("navigation", base.go_near(r, kit.map, s))
            yield from labelled("alignment", base.dock(r, s))
            self._at("GO_TO", "done", f"in {ROOM_NAMES[room]}")
            self._at("FIND", "running", f"looking for the {block_words(wanted)}")
            seen = yield from labelled("perception", find(kit, s))
            if seen and wanted in ("ANY_BLOCK", seen.block):
                found, surface = seen, s
                break
            if seen:
                others.append(seen.block)
                self._at("FIND", "running", f"only the {block_words(seen.block)} here")
        if found is None:
            return (yield from self._empty_handed(room, wanted, others))
        self._at("FIND", "done", f"found the {block_words(found.block)}")
        self._at("PICK", "running", "gripping")
        yield from labelled("grasp", pick(kit, surface, found))
        self._at("PICK", "done", f"holding the {block_words(found.block)}")
        self._at("GO_TO", "running", "driving home")
        yield from labelled("carry", tuck(kit))
        table = kit.house.surfaces[DROP]
        yield from self._carry(base.go_near(r, kit.map, table))
        yield from self._carry(base.dock(r, table))
        self._at("GO_TO", "done", "at the drop table")
        slot = self.free_slots()[0]
        self._at("PLACE", "running", f"placing on slot {slot + 1}")
        yield from labelled("place", place(kit, slot))
        self.slots[slot] = found.block
        self._at("PLACE", "done", f"on slot {slot + 1}")
        yield from self._go_home()
        return Outcome("recovered" if self.retries else "success",
                       f"Done: {block_words(found.block)} from {ROOM_NAMES[room]}, slot {slot + 1}",
                       block=found.block, slot=slot, seen=[found.block])

    def _empty_handed(self, room: str, wanted: str, others: list[str]) -> Skill:
        text = (f"{ROOM_NAMES[room].capitalize()} has the {block_words(others[0])}, not the "
                f"{block_words(wanted).split()[0]} one" if others else f"No block found in {ROOM_NAMES[room]}")
        self._at("FIND", "done", text)
        yield from self._go_home()
        return Outcome("nothing", text, seen=others)

    def _go_home(self) -> Skill:
        kit = self.kit
        self._at("END", "running", "going home")
        yield from self._leave()
        yield from labelled("navigation", base.go_to(kit.robot, kit.map, kit.house.home[:2], kit.house.home[2]))
        if not self.at_home():
            raise Stop("navigation", "not at home at the end")
        self._at("END", "done", "at home")

    def _leave(self) -> Skill:
        """Fold the arm before driving."""
        yield from labelled("navigation", tuck(self.kit))

    def _carry(self, skill: Skill) -> Skill:
        """Driving with a block: every way to fail here is a ``carry`` failure except a blocked route."""
        yield from labelled("carry", skill)

    def route_order(self, room: str) -> list[Surface]:
        """The room's surfaces, the shortest tour first."""
        todo, here, out = list(self.surfaces[room]), tuple(self.kit.robot.pose[:2]), []
        m = self.kit.map
        while todo:
            if len(todo) > 1:
                start = m.nearest_free(*here)
                todo.sort(key=lambda s: m.route(start, m.park(s), 0.5).length)
            out.append(todo.pop(0))
            here = m.park(out[-1])
        return out

    # -- reporting -----------------------------------------------------------------------------------------------------

    def _at(self, step: str, state: str, text: str) -> None:
        self._step = step
        if state == "done" and self.retries and self.retries[-1].startswith(step):
            state = "recovered"
        self.report((step, state, text))

    def _heard(self, kind: str, text: str) -> None:
        self.retries.append(f"{self._step}: {text}")
        self.report((self._step, "running", text))
