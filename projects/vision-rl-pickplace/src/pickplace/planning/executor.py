"""The executor: runs a validated plan one control step at a time, inside the simulation's loop.

It is a state machine, not a loop: ``act`` is called once per control step (the way the "Watch the
AI" autopilot is) and returns the next action, so the server never blocks. The plan's steps use
skills that already exist (FIND also backs the hand out of the camera's way when the arm hides the cube,
and PLACE lifts the hand off a cube it has let go of but is still touching):

====== ================== ================================================ ==============
Step   Skill              Success check                                    Time limit
====== ================== ================================================ ==============
FIND   the detector       the camera sees the cube in N frames in a row    2 s
PICK   learned pick       grasped and lifted at least ``success_lift``     ~150 steps
PLACE  learned place      cube inside the zone, released, resting, upright ~200 steps
END    none               (the plan is done)
====== ================== ================================================ ==============

PLACE's goal is the zone's centre: the env puts it in the observation the place policy reads
(``PickPlaceEnv.reset(options={"target_zone": ...})``). A failed step is retried ``retries`` times, then the plan stops and says
which step failed and why. A failed grasp often knocks the cube away while the arm hides it, leaving the
camera's estimate stale, so a retry that has to pick (PICK, or PLACE with the cube on the floor) first looks
again: it backs the hand out of the way until the cube is seen in ``find_frames`` frames, then picks. ``cancel`` stops it at once (a person took the controls).

Steps are read by their ``action`` (``spec.Step`` objects or anything with the same fields), so
this module needs no pydantic. Each step reports ``running``, ``done`` or ``failed`` as events.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..config import ExecutorConfig
from ..failures import stage_of_mode
from .names import the

Policy = Callable[[np.ndarray], np.ndarray]
HOLD = np.array([0.0, 0.0, 0.0, -1.0], dtype=np.float32)      # stay put, gripper open
# FIND with the cube hidden behind the arm: back the hand towards the robot's base. Measured over the
# 10 of 40 random starts where the arm hides the cube, this uncovers it in 1-6 control steps every
# time; rising straight up did it in 2 of 10 and sideways in 10 of 10 but unpredictably far.
CLEAR_VIEW = np.array([-1.0, 0.0, 0.0, -1.0], dtype=np.float32)
# PLACE with the gripper open but still touching the cube: rise, gripper open.
UNSTICK = np.array([0.0, 0.0, 1.0, -1.0], dtype=np.float32)
LIFT_TOLERANCE = 1e-3
# Grasp recovery: fingers closer than this fraction of the cube's size are closed on nothing (holding the cube
# keeps them at least 0.75 cube apart: perception.ObjectStateEstimator.HOLD_WIDTH_RANGE). Read from the
# gripper's own width, which a real arm reports too; no simulator state is used.
EMPTY_GRIP_FRACTION = 0.25


@dataclass(frozen=True)
class Sight:
    """What grounding found out about the object this control step (the camera, or the simulator's truth)."""

    ok: bool                   # located, reachable and, from the camera, visible in the newest frame
    detail: str = ""           # if not ok: why, for the person
    fatal: bool = False        # waiting will not help (out of reach, not in the scene)


@dataclass(frozen=True)
class StepEvent:
    index: int
    status: str                # "running" | "done" | "failed"
    detail: str = ""


@dataclass(frozen=True)
class Failure:
    index: int
    action: str
    message: str
    stage: str = ""            # plan | perception | grasp | place (pickplace.failures)


@dataclass
class PlanExecutor:
    steps: Sequence[Any]
    pick: Policy               # the learned pick-and-lift policy: acts on obs[:10]
    place: Policy              # the learned place skill: acts on all 17 values
    cfg: ExecutorConfig
    period_s: float            # one control step, seconds
    success_lift: float        # task.success_lift
    cube_size: float
    index: int = -1
    status: str = "running"    # running | done | failed | cancelled
    failure: Failure | None = None
    elapsed_steps: int = 0
    events: list[StepEvent] = field(default_factory=list)
    _mode: str = field(default="", init=False)          # find | refind | pick | place | regrasp
    _after: str = field(default="", init=False)         # refind: what to do once the cube is seen again
    _n: int = field(default=0, init=False)              # control steps spent on this attempt
    _seen: int = field(default=0, init=False)           # consecutive frames the cube was seen (FIND)
    _attempt: int = field(default=0, init=False)
    _last_detail: str = field(default="", init=False)
    _holding: bool = field(default=False, init=False)   # the cube is grasped now (from the newest info)
    _visible: bool = field(default=True, init=False)    # FIND: the newest frame shows the cube
    _stuck: int = field(default=0, init=False)         # PLACE: consecutive steps open-handed but still touching the cube
    _recoveries: int = field(default=0, init=False)     # grasp recoveries in this step
    _width: float = field(default=1.0, init=False)      # the gripper's opening, from the newest observation

    def __post_init__(self) -> None:
        if not self.steps:
            raise ValueError("a plan needs at least one step")
        self._begin(0)

    # ---------------------------------------------------------------- public
    @property
    def finished(self) -> bool:
        return self.status != "running"

    @property
    def phase(self) -> str:
        """``pick`` or ``place``: what the learned skill is doing now (for the page's "AI" readout)."""
        return "place" if self._mode == "place" else "pick"

    @property
    def wants_sight(self) -> bool:
        """Whether the executor needs to know what the camera sees this control step (FIND, and looking again)."""
        return self._mode in ("find", "refind")

    @property
    def current(self) -> Any | None:
        return self.steps[self.index] if 0 <= self.index < len(self.steps) else None

    def drain(self) -> list[StepEvent]:
        out, self.events = self.events, []
        return out

    def cancel(self) -> None:
        if not self.finished:
            self.status = "cancelled"

    def act(self, obs: np.ndarray, info: dict[str, Any], sight: Sight, ended: bool = False) -> np.ndarray:
        """The next action, given the newest observation and info, what grounding sees, and whether the
        env ended the episode with its last step (``terminated``: a drop, a topple, the workspace edge)."""
        if self.finished:
            return HOLD.copy()
        self._width = float(np.asarray(obs)[3]) if np.size(obs) > 3 else 1.0
        self._check(info, sight, ended)
        if self.finished or self._mode in ("", "end"):
            return HOLD.copy()
        self._n += 1
        self.elapsed_steps += 1
        if self._mode in ("find", "refind"):           # look; if the arm is in the way, back it out of the view
            return (HOLD if self._visible else CLEAR_VIEW).copy()
        if self._mode in ("pick", "regrasp"):
            return self.pick(np.asarray(obs)[:10])
        if self._stuck >= self.cfg.unstick_steps:          # the hand rests against the cube it has let go of
            return UNSTICK.copy()
        return self.place(np.asarray(obs))

    # ----------------------------------------------------------------- steps
    def _check(self, info: dict[str, Any], sight: Sight, ended: bool) -> None:
        mode = self._mode
        self._holding = bool(info.get("grasped"))
        if mode == "find":
            self._visible = sight.ok
            if sight.fatal:
                return self._fail(sight.detail or f"I can't find {the(self.current.object)}.")
            self._seen = self._seen + 1 if sight.ok else 0
            if not sight.ok:
                self._last_detail = sight.detail
            if self._seen >= self.cfg.find_frames:
                return self._done()
            if self._n >= self._limit("find"):
                self._retry_or_fail(self._last_detail or f"I can't see {the(self.current.object)}.")
        elif mode == "pick":
            if self._holding_lifted(info):
                return self._done()
            if self._missed_grasp():
                return self._recover()
            if self._n >= self._limit("pick"):
                self._retry_or_fail(f"I couldn't pick up {the(self.current.object)}.")
        elif mode == "refind":                          # a retry that must pick: first see the cube again
            if sight.fatal:
                return self._fail(sight.detail or f"I can't find {the(self._object())} any more.")
            self._seen = self._seen + 1 if sight.ok else 0
            self._visible = sight.ok
            if self._seen >= self.cfg.find_frames:
                self._mode, self._n = self._after, 0
            elif self._n >= self._limit("find"):
                self._fail(f"I lost sight of {the(self._object())} after the failed attempt and couldn't find it again.")
        elif mode == "regrasp":                         # PLACE's retry, cube on the floor: pick it up again
            if self._holding_lifted(info):
                self._mode, self._n = "place", 0
            elif self._missed_grasp():
                self._recover()
            elif self._n >= self._limit("pick"):
                self._fail(f"I dropped {the(self._object())} and couldn't pick it up again.")
        elif mode == "place":
            if info.get("is_success"):
                return self._done()
            self._stuck = self._stuck + 1 if (info.get("outcome") == "not_released" and not self._holding) else 0
            if ended or self._n >= self._limit("place"):
                self._retry_or_fail(self._place_failure(info, ended))

    def _limit(self, mode: str) -> int:
        if mode == "find":
            return max(1, math.ceil(self.cfg.find_timeout_s / self.period_s))
        return self.cfg.pick_steps if mode == "pick" else self.cfg.place_steps

    def _missed_grasp(self) -> bool:
        """Grasp recovery is on, it has tries left, and the fingers have closed on nothing."""
        return (self.cfg.grasp_recovery and self._recoveries < self.cfg.max_recoveries
                and self._width < EMPTY_GRIP_FRACTION * self.cube_size)

    def _recover(self) -> None:
        """The grasp missed: the cube may have been pushed while the hand hid it, so the camera's estimate may be
        stale. Look again (hand out of the view, as a retry does), then pick on with a fresh time budget. This
        does not use up the step's retry."""
        self._recoveries += 1
        self._after, self._mode = self._mode, "refind"
        self._n = self._seen = 0
        self.events.append(StepEvent(self.index, "running", "missed: looking again"))

    def _holding_lifted(self, info: dict[str, Any]) -> bool:
        pos = info.get("object_position")
        if pos is None or not info.get("grasped"):
            return False
        return float(pos[2]) - self.cube_size / 2 >= self.success_lift - LIFT_TOLERANCE

    def _place_failure(self, info: dict[str, Any], ended: bool) -> str:
        zone = self.current.location.lower().replace("_", " ")
        outcome = info.get("outcome")
        reasons = {"released_too_high": "I dropped it from too high", "toppled": "it toppled over",
                   "left_workspace": "it left the table", "missed_goal": f"it landed outside the {zone}",
                   "not_at_rest": "it was still moving", "not_released": "I never let go of it"}
        why = reasons.get(outcome, "it didn't end up there") if (ended or outcome in reasons) else "I ran out of time"
        return f"I couldn't put {the(self._object())} in the {zone}: {why}."

    def _object(self) -> str:
        for s in self.steps:
            if s.action == "PICK":
                return s.object
        return "RED_BLOCK"

    # ------------------------------------------------------------ transitions
    def _begin(self, index: int, detail: str = "") -> None:
        self.index, self._n, self._seen, self._attempt, self._stuck, self._recoveries = index, 0, 0, 0, 0, 0
        action = self.steps[index].action
        self._mode = {"FIND": "find", "PICK": "pick", "PLACE": "place", "END": "end"}[action]
        self.events.append(StepEvent(index, "running", detail))
        if action == "END":                              # nothing to run: the plan is done
            self._done()

    def _done(self, detail: str = "") -> None:
        self.events.append(StepEvent(self.index, "done", detail))
        if self.index + 1 >= len(self.steps) or self.steps[self.index].action == "END":
            self.status = "done"
            return
        self._begin(self.index + 1)

    def _retry_or_fail(self, message: str) -> None:
        if self._attempt >= self.cfg.retries:
            return self._fail(message)
        self._attempt += 1
        self._n = self._seen = self._stuck = 0
        if self._mode == "pick" or (self._mode == "place" and not self._holding):
            # The failed attempt may have knocked the cube away while the arm hid it: look again, then pick
            # (PLACE with the cube on the floor: pick it up first).
            self._after = "pick" if self._mode == "pick" else "regrasp"
            self._mode = "refind"
        self.events.append(StepEvent(self.index, "running", "trying again"))

    def _fail(self, message: str) -> None:
        step = self.current
        self.events.append(StepEvent(self.index, "failed", message))
        self.failure = Failure(self.index, step.action, message, stage_of_mode(self._mode))
        self.status = "failed"
