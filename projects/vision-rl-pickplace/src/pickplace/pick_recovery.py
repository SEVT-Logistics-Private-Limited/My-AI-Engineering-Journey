"""Supervised learned pick (``rl.pick_recovery``): checks every step of the pick-and-lift policy and recovers.

The policy alone misses about 1 pick in 150 on the held-out seeds, in two ways (seeds 30056, 30195, 30023, 30044):

* **Missed grasp.** The first grasp pushed the cube while the hand hid it from the camera, so the estimate went
  stale and the policy kept closing on empty air (the fingers shut to under a quarter of the cube's size).
* **Stall.** The fingers closed on an edge or a corner instead of across the cube, and the policy hovered there,
  closed, without ever lifting.

Both are caught from what a real arm knows about itself, the gripper's width and the hand's height, never from
simulator state. The recovery is the same for both: open and rise, look again with the hand out of the camera's
view (as ``planning.executor`` does for instructions), then let the policy pick again with a fresh budget, at
most ``MAX_RECOVERIES`` times. Each recovery is recorded with its reason, so nothing fails silently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from .planning.executor import CLEAR_VIEW, EMPTY_GRIP_FRACTION, UNSTICK

Policy = Callable[[np.ndarray], np.ndarray]

STALL_STEPS = 20          # steps since the fingers first closed without the hand rising above LIFTED_HAND_Z
LIFTED_HAND_Z = 0.06      # hand height (m) a lifting pick passes within a few steps of closing
RISE_STEPS = 4            # open and rise this many steps (about 10 cm) to let go of an edge and clear the cube
FIND_FRAMES = 2           # fresh detections in a row before picking again (camera)
LOOK_STEPS = 30           # give up looking after this many steps
MAX_RECOVERIES = 3


@dataclass
class PickRun:
    obs: np.ndarray
    info: dict[str, Any]
    steps: int = 0
    recoveries: list[str] = field(default_factory=list)   # the reason for each: "missed" | "stalled"
    gave_up: str = ""                                      # why it stopped without the cube, if it did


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
        while True:
            reason = self._try(run)
            if reason is None:                                # picked
                return run
            if len(run.recoveries) >= MAX_RECOVERIES:
                run.gave_up = f"{reason} after {MAX_RECOVERIES} recoveries"
                return run
            run.recoveries.append(reason)
            if not self._back_off_and_look(run):
                run.gave_up = "lost sight of the cube"
                return run

    # ------------------------------------------------------------------ steps
    def _step(self, run: PickRun, action: np.ndarray) -> None:
        run.obs, _, _, _, run.info = self.env.step(np.asarray(action, dtype=np.float32))
        run.steps += 1
        self.on_step()

    def _try(self, run: PickRun) -> str | None:
        """One attempt of the policy: None once picked, else why it is being stopped."""
        low = 0                                               # steps since the first close, hand still low
        for _ in range(self.steps_per_try):
            if self.done(run.info):
                return None
            action = np.asarray(self.policy(run.obs[:10]), dtype=np.float32)
            self._step(run, action)
            if self.done(run.info):
                return None
            width, hand_z = float(run.obs[3]), float(run.obs[2])
            if action[3] > 0 and width < EMPTY_GRIP_FRACTION * self.size:
                return "missed"
            low = 0 if hand_z >= LIFTED_HAND_Z else (low + 1 if (low or action[3] > 0) else 0)
            if low >= STALL_STEPS:              # the policy's own quick regrasps stay well under this
                return "stalled"
        return None if self.done(run.info) else "stalled"

    def _back_off_and_look(self, run: PickRun) -> bool:
        for _ in range(RISE_STEPS):
            self._step(run, UNSTICK)
        if self.env.obs_source != "perception":
            return True
        seen = 0
        for _ in range(LOOK_STEPS):
            visible = self.env.last_detection is not None and self.env.estimator.frames_since_detection == 0
            seen = seen + 1 if visible else 0
            if seen >= FIND_FRAMES:
                return True
            self._step(run, CLEAR_VIEW if not visible else np.array([0, 0, 0, -1], dtype=np.float32))
        return False
