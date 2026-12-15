"""The executor (Phase 7): a typed instruction in, the block moved (or a labelled stop before any motion).

    ex = ABCDExecutor(env, lift_model, PlannerClient(url))      # url None: the rule planner answers
    ex.new_session(seed=7)                                      # the block at a random station, arm home facing front
    r = ex.command("move the block to station C", seed=7)       # r.outcome == "success", or a failure stage

A command runs in this order; every step checks its result and a failure stops it with a stage label
(``failures.Stage``) and the phase it stopped in:

======== =============================================================== ===================== =========
Phase    What                                                            Failure               Moves?
======== =============================================================== ===================== =========
parse    the rule reading of the instruction: destination (and "from X") ``plan``              no
find     the four-camera search, ``FIND_FRAMES`` looks in a row, the     ``perception``        no
         block at exactly one station, the same every time
check    "from X" names the station the block is at                      ``plan``              no
plan     a v2 request (scene from the search) to the planner; its answer ``plan`` (error code)  no
         checked against the request (``spec.check_plan``)
turn     PICK: turn to the block's station (``motion.turn_to``)          ``turn`` / ``limit``  yes
pick ... the full chain (``ABCDChain.carry``): pick, re-seat, swing,     its own stages        yes
         planned place at the PLACE station's zone, final check
end      END: arm home, both fingers clear of the block                  ``place``             yes
======== =============================================================== ===================== =========

**Who reads the instruction** (``reader``). ``"robot"`` (Phases 7-8, the default): the rule reading above fills
the request's ``destination_station`` and checks "from X". ``"planner"`` (Phase 9, spec v2.1): the robot sends the
instruction without ``destination_station``; the planner reads it (and checks "from X" against the scene) and its
checked plan's PLACE is the destination. The robot's own reading is still recorded (``robot_reading``), for the
record only: it never overrides the planner's. Only the parse and check phases differ; a refusal still stops the
robot before any motion.

The world persists between commands (the plan's start-and-reset rule): ``new_session`` puts the block at a random
station (or ``start_station``), at a random spot in its box (the env's draw, with its yaw range), and the arm at
home facing the front; after a command the block stays where it was placed and the next command starts from there
(``env.reset(options={"keep_object": True, "turn_from": ...})``). After a failed command, start a new session.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Literal

import numpy as np

from .chain import ABCDChain, ChainEpisode
from .env import FRONT, TurnError
from .failures import Stage
from .planning import rules
from .planning.client import PlannerClient
from .planning.spec import OBJECT_TYPE, STATIONS, ContractError, check_plan

BLOCK_ID = "RED_BLOCK_01"
FIND_FRAMES = 3          # looks in a row that must agree (the plan: "3 frames in a row")
FIND_TICKS = 5           # physics ticks held between looks
SESSION_SETTLE_TICKS = 20


@dataclass
class CommandResult:
    instruction: str
    seed: int
    outcome: str = "success"             # "success" or a failure stage
    reason: str = ""
    phase: str = ""                      # where it ended (see the module table); "done" on success
    found_at: str | None = None          # where the search saw the block
    destination: str | None = None       # from the instruction (reader "planner": the plan's PLACE)
    named_source: str | None = None      # "from X", if said (reader "robot")
    reader: str = "robot"                # who read the instruction: robot | planner
    robot_reading: str | None = None     # reader "planner": the robot's own reading, for the record (dest or code)
    answer_source: str = ""              # planner | fallback | rules
    answer_detail: str = ""              # fallback: why the planner's answer was not used
    error_code: str | None = None        # the planner's (or the rule reading's) v2 error code
    confidence: float | None = None
    plan_seconds: float = 0.0
    moved: bool = False                  # the arm moved (anything after the plan was accepted)
    chain: dict | None = None            # the chain episode's record (ChainEpisode)
    seconds: float = 0.0

    @property
    def ok(self) -> bool:
        return self.outcome == "success"

    def fail(self, stage: Stage | str, reason: str, phase: str) -> CommandResult:
        self.outcome, self.reason, self.phase = str(stage), reason, phase
        return self

    def to_dict(self) -> dict:
        return asdict(self)


def scene_for(station: str | None) -> dict:
    """The v2 scene the robot reports: its one block where the search saw it (or none), every station reachable
    (the layout's joint-limit audit: ``stations.validate``) and occupied only by that block."""
    objects = [] if station is None else [{"id": BLOCK_ID, "type": OBJECT_TYPE, "current_station": station}]
    return {"objects": objects,
            "stations": [{"name": s, "reachable": True, "occupant_ids": [BLOCK_ID] if s == station else []}
                         for s in STATIONS]}


@dataclass
class Look:
    station: str | None
    problem: str | None
    looks: list[tuple[str, ...]] = field(default_factory=list)


class ABCDExecutor:
    def __init__(self, env, lift_model, planner: PlannerClient | None = None, on_step=None,
                 reader: Literal["robot", "planner"] = "robot"):
        if tuple(env.layout.names) != STATIONS:
            raise ValueError(f"the layout's stations {env.layout.names} are not Plan Spec v2's {STATIONS}")
        if reader not in ("robot", "planner"):
            raise ValueError(f"reader must be 'robot' or 'planner', not {reader!r}")
        self.reader = reader
        self.env = env
        self.chain = ABCDChain(env, lift_model, on_step=on_step)
        self.planner = planner or PlannerClient()
        self.facing = FRONT

    # ------------------------------------------------------------------ session
    def new_session(self, seed: int, start_station: str | None = None) -> str:
        """A fresh world: the block at ``start_station`` (default: drawn from ``seed``, A-D with equal chance), at
        a random spot and yaw in its box; the arm at home facing the front, gripper open. Returns the station."""
        if start_station is None:
            start_station = STATIONS[int(np.random.default_rng(seed).integers(len(STATIONS)))]
        if start_station not in STATIONS:
            raise ValueError(f"unknown station {start_station!r}")
        env = self.env
        env.set_station(start_station)
        env.reset(seed=seed)                       # the block: the live draw in the station's box
        env.scene.arm_theta = 0.0                  # the arm: home, facing the front
        try:
            env.scene.reset_robot()
        finally:
            env.scene.arm_theta = None
        env.scene.step(SESSION_SETTLE_TICKS)
        self.facing = FRONT
        return start_station

    def look(self) -> Look:
        """``FIND_FRAMES`` four-camera searches, ``FIND_TICKS`` physics ticks apart, that must all name the same
        single station."""
        out = Look(None, None)
        for k in range(FIND_FRAMES):
            if k:
                self.env.scene.step(FIND_TICKS)
            found = self.env.cameras.find()
            out.looks.append(found.seen_at)
            if found.problem:
                out.problem = found.problem
                return out
        if len(set(out.looks)) != 1:
            out.problem = "the search does not agree with itself: " + " / ".join(map(str, out.looks))
            return out
        out.station = out.looks[0][0]
        return out

    # ------------------------------------------------------------------ one command
    def command(self, instruction: str, seed: int) -> CommandResult:
        t0 = time.perf_counter()
        res = CommandResult(instruction, seed, reader=self.reader)
        try:
            return self._command(res) if self.reader == "robot" else self._command_planner_reads(res)
        finally:
            res.seconds = time.perf_counter() - t0

    def _command(self, res: CommandResult) -> CommandResult:
        try:
            parsed = rules.parse_instruction(res.instruction)
        except rules.Refused as exc:
            res.error_code = exc.code
            return res.fail(Stage.PLAN, exc.message, "parse")
        res.destination, res.named_source = parsed.destination, parsed.source

        seen = self.look()
        if seen.problem:
            return res.fail(Stage.PERCEPTION, seen.problem, "find")
        res.found_at = seen.station
        if parsed.source is not None and parsed.source != seen.station:
            return res.fail(Stage.PLAN, f"the block is at {seen.station}, not {parsed.source}", "check")

        try:
            request = rules.build_request(res.instruction, scene_for(seen.station), parsed.destination, BLOCK_ID)
        except rules.Refused as exc:
            res.error_code = exc.code
            return res.fail(Stage.PLAN, exc.message, "plan")
        answer = self.planner.plan(request)
        res.answer_source, res.answer_detail, res.plan_seconds = answer.source, answer.detail, answer.seconds
        if answer.error_code is not None:
            res.error_code = answer.error_code
            return res.fail(Stage.PLAN, f"{answer.error_code}: {answer.body['error']['message']}", "plan")
        plan = answer.plan
        try:
            check_plan(plan, request)
        except ContractError as exc:
            return res.fail(Stage.PLAN, str(exc), "plan")
        res.confidence = float(plan["confidence"])
        return self._execute(res, plan, seen.station)

    def _command_planner_reads(self, res: CommandResult) -> CommandResult:
        """Phase 9: the planner reads the instruction (an instruction-only request, spec v2.1)."""
        try:
            res.robot_reading = rules.parse_instruction(res.instruction).destination
        except rules.Refused as exc:
            res.robot_reading = exc.code
        seen = self.look()
        if seen.problem:
            return res.fail(Stage.PERCEPTION, seen.problem, "find")
        res.found_at = seen.station
        try:
            request = rules.build_request(res.instruction, scene_for(seen.station), None, BLOCK_ID)
        except rules.Refused as exc:
            res.error_code = exc.code
            return res.fail(Stage.PLAN, exc.message, "plan")
        answer = self.planner.plan(request)
        res.answer_source, res.answer_detail, res.plan_seconds = answer.source, answer.detail, answer.seconds
        if answer.error_code is not None:
            res.error_code = answer.error_code
            return res.fail(Stage.PLAN, f"{answer.error_code}: {answer.body['error']['message']}", "plan")
        plan = answer.plan
        try:
            check_plan(plan, request)
        except ContractError as exc:
            return res.fail(Stage.PLAN, str(exc), "plan")
        res.destination = plan["steps"][2]["station"]
        if res.destination == seen.station:     # a plan to where the block already is would pick and put it back
            return res.fail(Stage.PLAN, f"the plan places at {res.destination}, where the block already is", "plan")
        res.confidence = float(plan["confidence"])
        return self._execute(res, plan, seen.station)

    def _execute(self, res: CommandResult, plan: dict, at: str) -> CommandResult:
        env = self.env
        b = plan["steps"][2]["station"]          # FIND, PICK, PLACE, END (the schema fixes the order)
        ep = ChainEpisode(f"{at[-1]}>{b[-1]}", res.seed, "planned")
        # FIND: the search above saw the plan's object, the robot's only block, at ``at``.
        # PICK: turn to ``at`` from where the arm faces, the world kept; the chain then picks.
        env.set_station(at)
        res.moved = True
        try:
            obs, info = env.reset(seed=res.seed, options={"turn_from": self.facing, "keep_object": True})
        except TurnError as exc:
            return res.fail(exc.result.stage, exc.result.reason, "turn")
        # PICK (continued) and PLACE: pick, re-seat, swing, place at b's zone, final check (at b only).
        self.chain.carry(ep, obs, info, b, "planned")
        res.chain = asdict(ep)
        if ep.outcome != "success":
            return res.fail(ep.outcome, ep.reason, ep.phase)
        self.facing = env.station
        # END: the place ends with the arm at home; the hand must be clear of the block.
        if any(env.scene.finger_contacts()):
            return res.fail(Stage.PLACE, "a finger still touches the block at the end", "end")
        res.phase = "done"
        return res


__all__ = ["BLOCK_ID", "FIND_FRAMES", "ABCDExecutor", "CommandResult", "scene_for"]
