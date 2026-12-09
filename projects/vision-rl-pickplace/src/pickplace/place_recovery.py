"""Supervised learned place (``rl.place_recovery``): guards the place-skill policy and re-places a missed cube.

On the held-out seeds the fully learned controller (learned pick, then the place skill) misses about 1 place in
35, and the traces show one root cause behind most of it (test seeds 30014, 30061, 30071, 30166):

* **No retreat after the release.** The skill was trained on episodes that end the moment the cube rests,
  released, on the goal; it never learned what to do after letting go. It opens on the goal with the hand at the
  floor, then keeps the hand there and sweeps it sideways: an open finger stays against the cube (never
  "released": ``not_released``), tips it onto that finger (``toppled``) or drags it off the goal (``missed_goal``)
  or out of the workspace (``left_workspace``).
* **Off the goal, nothing to fall back on.** Once the cube is down off the goal, or slipped out of the fingers on
  the way, the skill stalls next to it until the episode ends (seed 30072).
* **High release.** Opening with the cube still in the air (``released_too_high``, seed 30030).

The guard uses only what a real arm knows: its commanded gripper, the fingers' width, the hand's height and the
camera's estimate of the cube (``obs``), never simulator state.

* The policy may open only with the hand low (``RELEASE_HAND_Z``); higher up the gripper stays closed.
* Once it opens low, the guard takes over: straight up with the gripper open (no sweep), then a look with the hand
  out of the camera's view, waiting until the cube is seen at rest. If it is within the goal tolerance (less
  ``GOAL_MARGIN`` for the camera's error), the place is done.
* Otherwise, and when the cube slipped out or the policy held on past its budget (set down, then let go), the
  supervised pick (``pick_recovery.SupervisedPick``) picks it up again and the skill places it again, at most
  ``MAX_REPLACES`` times. Each re-place is recorded with its reason, so nothing fails silently.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from .agent import LearnedPickPlace
from .pick_recovery import (
    EMPTY_GRIP_FRACTION,
    SET_DOWN,
    SET_DOWN_HAND_Z,
    SET_DOWN_STEPS,
    PickRun,
    Policy,
    Steps,
    SupervisedPick,
    drive,
    held_up,
)

# Hand height (m) at or below which the policy may open: the cube's bottom is then within about 1.5 cm of the
# table (hand about 1.3 cm below the cube's top face), under place.max_release_height (2 cm). The skill's own
# releases on the goal happen at 1.0-1.8 cm.
RELEASE_HAND_Z = 0.03
GOAL_MARGIN = 0.005      # accept a place seen this far inside the goal tolerance (camera error is a few mm)
MAX_REPLACES = 3
# Judge the place only once the cube is seen at rest: moved under REST_MOVE between two looks, at most SETTLE_STEPS
# looks. Seed 30218: let go with the hand still moving sideways, the cube slid from 1.6 cm to 3.1 cm off the goal
# after the first look.
REST_MOVE = 0.001
SETTLE_STEPS = 10
HOLD_OPEN = np.array([0.0, 0.0, 0.0, -1.0], dtype=np.float32)


class SupervisedPlace:
    """Run the place-skill policy on a ``PickPlaceEnv`` with the cube already lifted, guard it and re-place.

    ``pick`` is the pick-and-lift policy (10-value observation) for re-picks, ``place`` the place skill (full
    observation). ``steps_per_try`` bounds each place attempt and each re-pick.
    """

    def __init__(self, env, pick: Policy, place: Policy, steps_per_try: int,
                 on_step: Callable[[], None] | None = None):
        self.env, self.place, self.steps_per_try = env, place, steps_per_try
        self.picker = SupervisedPick(env, pick, held_up(env), steps_per_try, on_step)
        self.size = float(env.cfg.object.size)
        self.tolerance = float(env.cfg.place.goal_tolerance) - GOAL_MARGIN
        self.kept_closed = 0      # steps the policy asked to open with the hand above RELEASE_HAND_Z (reported)

    def run(self, obs: np.ndarray, info: dict) -> PickRun:
        run = PickRun(np.asarray(obs), info)
        drive(self.env, self.steps(run), self.picker.on_step)
        return run

    def steps(self, run: PickRun) -> Steps:
        """The supervised place, one action at a time; ``run`` holds its state and result."""
        while True:
            reason = yield from self._try(run)
            if reason is None or run.info.get("is_success"):
                return run
            if len(run.recoveries) >= MAX_REPLACES:
                run.gave_up = f"{reason} after {MAX_REPLACES} re-places"
                return run
            run.recoveries.append(reason)
            picked = PickRun(run.obs, run.info)                   # the cube was just seen: pick it, with checks
            yield from self.repick(picked)
            run.obs, run.info, run.steps = picked.obs, picked.info, run.steps + picked.steps
            run.recoveries += [f"pick {r}" for r in picked.recoveries]
            if picked.gave_up or run.info.get("is_success"):
                run.gave_up = picked.gave_up and f"re-pick: {picked.gave_up}"
                return run

    def repick(self, run: PickRun) -> Steps:
        return (yield from self.picker.steps(run))

    # ------------------------------------------------------------------ steps
    def _try(self, run: PickRun) -> Steps:
        """One place attempt: None once the cube is seen on the goal, else why it is being placed again."""
        for _ in range(self.steps_per_try):
            action = np.asarray(self.place(run.obs), dtype=np.float32).copy()
            hand_z = float(run.obs[2])
            if action[3] <= 0 and hand_z > RELEASE_HAND_Z:
                action[3] = 1.0                                 # no letting go in the air
                self.kept_closed += 1
            yield from SupervisedPick.step(run, action)
            if run.info.get("is_success"):
                return None
            if action[3] <= 0:                                  # let go low: rise, look, judge
                return (yield from self._after_release(run))
            if float(run.obs[3]) < EMPTY_GRIP_FRACTION * self.size:
                return (yield from self._after_release(run, "dropped"))   # closed on nothing: the cube slipped out
        yield from self._set_down(run)                          # held on past the budget: put it down here
        return (yield from self._after_release(run, "timed out"))

    def _set_down(self, run: PickRun) -> Steps:
        for _ in range(SET_DOWN_STEPS):
            if float(run.obs[2]) <= SET_DOWN_HAND_Z:
                break
            yield from SupervisedPick.step(run, SET_DOWN)

    def _after_release(self, run: PickRun, reason: str | None = None) -> Steps:
        if not (yield from self.picker.back_off_and_look(run)):    # straight up, open (no sweep), then look
            return reason or "lost sight of the cube"
        for _ in range(SETTLE_STEPS):
            if run.info.get("is_success"):
                return None
            before = run.obs[4:7].copy()
            yield from SupervisedPick.step(run, HOLD_OPEN)
            if float(np.linalg.norm(run.obs[4:7] - before)) < REST_MOVE:
                break
        if run.info.get("is_success"):
            return None
        goal_dist = float(np.linalg.norm(run.obs[10:12] - run.obs[4:6]))
        if reason is None and goal_dist <= self.tolerance:
            return None
        return reason or f"missed the goal by {goal_dist * 100:.1f} cm"


class SupervisedEpisode:
    """The fully learned controller with both supervisors, as ``evaluate.py --controller learned --pick-recovery
    --place-recovery`` runs it and the live AI drives it (``SupervisedPilot``): the supervised pick until the cube is
    held up, the supervised place, then up to ``SETTLE_STEPS`` steps with the hand still and open for the released
    cube to come to rest. ``steps`` returns the outcome; ``notes`` says what the supervisors did."""

    def __init__(self, env, pick: Policy, place: Policy, pick_steps: int, place_steps: int):
        self.picker = SupervisedPick(env, pick, held_up(env), pick_steps)
        self.placer = SupervisedPlace(env, pick, place, place_steps)
        self.pick_run: PickRun | None = None
        self.place_run: PickRun | None = None
        self.phase = "pick"
        self.steps_taken = 0

    def steps(self, obs: np.ndarray, info: dict) -> Steps:
        self.pick_run = PickRun(np.asarray(obs), info)
        yield from self.picker.steps(self.pick_run)
        run = self.pick_run
        if not run.info.get("lifted"):
            self.steps_taken = run.steps
            return "pick_failed"
        self.phase = "place"
        self.place_run = run = PickRun(run.obs, run.info)
        yield from self.placer.steps(run)
        for _ in range(SETTLE_STEPS):                         # hand up and open: let the released cube come to rest
            if run.info.get("is_success"):
                break
            yield from SupervisedPick.step(run, HOLD_OPEN)
        self.steps_taken = self.pick_run.steps + run.steps
        return run.info["outcome"]

    @property
    def info(self) -> dict:
        return (self.place_run or self.pick_run).info

    def notes(self) -> list[str]:
        """What the supervisors did, one line each (empty: the policies alone did it), so nothing is silent."""
        out = []
        if self.pick_run and (self.pick_run.recoveries or self.pick_run.gave_up):
            out.append(f"pick recovered from: {', '.join(self.pick_run.recoveries) or '-'}"
                       + (f"; gave up: {self.pick_run.gave_up}" if self.pick_run.gave_up else ""))
        if self.place_run and (self.place_run.recoveries or self.place_run.gave_up):
            out.append(f"placed again after: {'; '.join(self.place_run.recoveries) or '-'}"
                       + (f"; gave up: {self.place_run.gave_up}" if self.place_run.gave_up else ""))
        if self.placer.kept_closed:
            out.append(f"place guard kept the gripper closed {self.placer.kept_closed} steps (hand too high)")
        return out


class SupervisedPilot(LearnedPickPlace):
    """``SupervisedEpisode`` for the live AI ("Watch the AI"), one action per control step: the session calls
    ``act`` for the next action and ``observe`` with what the env returned. The episode ends when the cube is placed
    (``is_success``) or the supervisors are done (``finished``), never on the env's own time limit or a failure the
    supervisors can still undo, exactly as in the evaluation."""

    def __init__(self, env, pick: Policy, place: Policy, pick_steps: int, place_steps: int):
        super().__init__(pick, place, pick_steps=pick_steps)
        self.env, self.place_steps = env, place_steps
        self.reset()

    def reset(self) -> None:
        super().reset()
        self.episode: SupervisedEpisode | None = None
        self._steps: Steps | None = None
        self._next: np.ndarray | None = None
        self.finished, self.outcome = False, None

    def _advance(self, get) -> None:
        try:
            self._next = get()
        except StopIteration as stop:
            self.finished, self.outcome, self._next = True, stop.value, None

    def gave_up(self, info: dict) -> bool:
        return self.finished and self.outcome == "pick_failed"

    def act(self, obs: np.ndarray, info: dict) -> np.ndarray:
        if self._steps is None:
            self.episode = SupervisedEpisode(self.env, self.pick, self.place, self.pick_steps, self.place_steps)
            self._steps = self.episode.steps(obs, info)
            self._advance(lambda: next(self._steps))
        self.phase = self.episode.phase
        self.steps += 1
        return HOLD_OPEN.copy() if self._next is None else self._next

    def observe(self, obs: np.ndarray, info: dict) -> None:
        if self._steps is not None and not self.finished:
            self._advance(lambda: self._steps.send((obs, info)))

    def ends_episode(self, terminated: bool, truncated: bool, info: dict) -> bool:
        return bool(info.get("is_success")) or self.finished


__all__ = ["GOAL_MARGIN", "MAX_REPLACES", "RELEASE_HAND_Z", "SupervisedEpisode", "SupervisedPilot", "SupervisedPlace"]
