"""Supervised learned pick (``rl.pick_recovery``): checks every step of the pick-and-lift policy and recovers.

The policy alone misses about 1 pick in 150 on the held-out seeds, in two ways (seeds 30056, 30195, 30023, 30044):

* **Missed grasp.** The first grasp pushed the cube while the hand hid it from the camera, so the estimate went
  stale and the policy kept closing on empty air (the fingers shut to under a quarter of the cube's size).
* **Stall.** The fingers closed on an edge or a corner instead of across the cube, and the policy hovered there,
  closed, without ever lifting.
* **Diagonal hold.** The cube was lifted, but tilted about 45 degrees between the fingers, held across its
  diagonal; set down like that it lands on an edge and topples or rolls off the goal (seeds 20097, 20127, 20235).
  The fingers then stand wider apart than any face-to-face hold. Checked once the cube is lifted: the cube is put
  back down and let go before picking again.

Both are caught from what a real arm knows about itself, the gripper's width and the hand's height, never from
simulator state. The recovery is the same for both: open and rise, look again with the hand out of the camera's
view (as ``planning.executor`` does for instructions), then let the policy pick again with a fresh budget, at
most ``MAX_RECOVERIES`` times. Each recovery is recorded with its reason, so nothing fails silently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Generator

import numpy as np

from .planning.executor import CLEAR_VIEW, EMPTY_GRIP_FRACTION, UNSTICK

Policy = Callable[[np.ndarray], np.ndarray]

STALL_STEPS = 20          # steps since the fingers first closed without the hand rising above LIFTED_HAND_Z
LIFTED_HAND_Z = 0.06      # hand height (m) a lifting pick passes within a few steps of closing
RISE_STEPS = 4            # open and rise this many steps (about 10 cm) to let go of an edge and clear the cube
FIND_FRAMES = 2           # fresh detections in a row before picking again (camera)
LOOK_STEPS = 30           # give up looking after this many steps
MAX_RECOVERIES = 3
# Held face to face, the fingers are about 1 cube apart (measured: up to 1.26 on 277 upright development holds);
# across a 45 degree diagonal, sqrt(2) = 1.41 (measured 1.33-1.39 on the holds that later toppled or missed).
DIAGONAL_HOLD_FRACTION = 1.3
SET_DOWN_HAND_Z = 0.035   # lower the held cube until the hand is this high (cube about on the table), then let go
SET_DOWN_STEPS = 10
SET_DOWN = np.array([0.0, 0.0, -1.0, 1.0], dtype=np.float32)    # straight down, gripper still closed


@dataclass
class PickRun:
    obs: np.ndarray
    info: dict[str, Any]
    steps: int = 0
    recoveries: list[str] = field(default_factory=list)   # the reason for each: "missed" | "stalled" | "diagonal"
    gave_up: str = ""                                      # why it stopped without the cube, if it did


def held_up(env) -> Callable[[dict], bool]:
    """Completion check for ``PickPlaceEnv``: the cube is held now and at least the success height above where it
    rested. Its ``lifted`` flag stays set once the cube was ever lifted, so after a set-down it would end the pick
    before the policy has picked again."""
    def done(info: dict) -> bool:
        pos = info.get("object_position")
        return bool(info.get("grasped")) and pos is not None and \
            float(pos[2]) - env._object_z0 >= env.cfg.task.success_lift
    return done


# A supervisor is a generator: it yields the next action and is sent back the env's ``(obs, info)`` after it. One
# implementation then serves both ``drive`` (evaluation: step the env in a loop) and the live AI, which steps the env
# one display tick at a time (``agent.SupervisedPilot``), so both run exactly the same checks.
Steps = Generator[np.ndarray, "tuple[np.ndarray, dict]", Any]


def drive(env, steps: Steps, on_step: Callable[[], None] | None = None) -> Any:
    """Run a supervisor's ``steps`` on ``env`` to the end; returns what the generator returns."""
    on_step = on_step or (lambda: None)
    try:
        action = next(steps)
        while True:
            obs, _, _, _, info = env.step(action)
            on_step()
            action = steps.send((obs, info))
    except StopIteration as stop:
        return stop.value


class SupervisedPick:
    """Run the pick-and-lift policy on ``env`` with checks and recovery. ``done(info)`` says when the pick is
    complete (the pick-and-lift task: ``is_success``; pick-and-place: ``lifted``)."""

    def __init__(self, env, policy: Policy, done: Callable[[dict], bool], steps_per_try: int,
                 on_step: Callable[[], None] | None = None):
        self.env, self.policy, self.done, self.steps_per_try = env, policy, done, steps_per_try
        self.on_step = on_step or (lambda: None)
        self.size = float(env.cfg.object.size)

    def run(self, obs: np.ndarray, info: dict[str, Any]) -> PickRun:
        run = PickRun(np.asarray(obs), info)
        drive(self.env, self.steps(run), self.on_step)
        return run

    def steps(self, run: PickRun) -> Steps:
        """The supervised pick, one action at a time; ``run`` holds its state and result."""
        while True:
            reason = yield from self._try(run)
            if reason is None:                                # picked
                return run
            if len(run.recoveries) >= MAX_RECOVERIES:
                run.gave_up = f"{reason} after {MAX_RECOVERIES} recoveries"
                return run
            run.recoveries.append(reason)
            if reason == "diagonal":
                yield from self._set_down(run)
            if not (yield from self.back_off_and_look(run)):
                run.gave_up = "lost sight of the cube"
                return run

    # ------------------------------------------------------------------ steps
    @staticmethod
    def step(run: PickRun, action: np.ndarray) -> Steps:
        """One action: yield it, record what the env returned."""
        run.obs, run.info = yield np.asarray(action, dtype=np.float32)
        run.obs = np.asarray(run.obs)
        run.steps += 1

    def _try(self, run: PickRun) -> Steps:
        """One attempt of the policy: None once picked, else why it is being stopped."""
        low = 0                                               # steps since the first close, hand still low
        for _ in range(self.steps_per_try):
            if self.done(run.info):
                return self._check_hold(run)
            action = np.asarray(self.policy(run.obs[:10]), dtype=np.float32)
            yield from self.step(run, action)
            if self.done(run.info):
                return self._check_hold(run)
            width, hand_z = float(run.obs[3]), float(run.obs[2])
            if action[3] > 0 and width < EMPTY_GRIP_FRACTION * self.size:
                return "missed"
            low = 0 if hand_z >= LIFTED_HAND_Z else (low + 1 if (low or action[3] > 0) else 0)
            if low >= STALL_STEPS:              # the policy's own quick regrasps stay well under this
                return "stalled"
        return self._check_hold(run) if self.done(run.info) else "stalled"

    def _check_hold(self, run: PickRun) -> str | None:
        """Lifted: is the cube held face to face (None), or across its diagonal?"""
        return "diagonal" if float(run.obs[3]) > DIAGONAL_HOLD_FRACTION * self.size else None

    def _set_down(self, run: PickRun) -> Steps:
        """Lower the badly held cube back onto the table before letting go, so it is not dropped from a height."""
        for _ in range(SET_DOWN_STEPS):
            if float(run.obs[2]) <= SET_DOWN_HAND_Z:
                break
            yield from self.step(run, SET_DOWN)

    def back_off_and_look(self, run: PickRun) -> Steps:
        """Open and rise straight up, then (camera) look with the hand out of view: True once the cube is seen."""
        for _ in range(RISE_STEPS):
            yield from self.step(run, UNSTICK)
        if hasattr(self.env, "release_wrist_alignment"):
            self.env.release_wrist_alignment()                # let go: the cube's yaw is read again
        if self.env.obs_source != "perception":
            return True
        seen = 0
        for _ in range(LOOK_STEPS):
            visible = self.env.last_detection is not None and self.env.estimator.frames_since_detection == 0
            seen = seen + 1 if visible else 0
            if seen >= FIND_FRAMES:
                return True
            yield from self.step(run, CLEAR_VIEW if not visible else np.array([0, 0, 0, -1], dtype=np.float32))
        return False
