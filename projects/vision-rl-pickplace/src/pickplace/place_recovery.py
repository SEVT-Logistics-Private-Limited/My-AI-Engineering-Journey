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

from .pick_recovery import (
    EMPTY_GRIP_FRACTION,
    SET_DOWN,
    SET_DOWN_HAND_Z,
    SET_DOWN_STEPS,
    PickRun,
    Policy,
    SupervisedPick,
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
        while True:
            reason = self._try(run)
            if reason is None or run.info.get("is_success"):
                return run
            if len(run.recoveries) >= MAX_REPLACES:
                run.gave_up = f"{reason} after {MAX_REPLACES} re-places"
                return run
            run.recoveries.append(reason)
            picked = self.picker.run(run.obs, run.info)          # the cube was just seen: pick it, with checks
            run.obs, run.info, run.steps = picked.obs, picked.info, run.steps + picked.steps
            run.recoveries += [f"pick {r}" for r in picked.recoveries]
            if picked.gave_up or run.info.get("is_success"):
                run.gave_up = picked.gave_up and f"re-pick: {picked.gave_up}"
                return run

    # ------------------------------------------------------------------ steps
    def _step(self, run: PickRun, action: np.ndarray) -> None:
        self.picker._step(run, action)

    def _try(self, run: PickRun) -> str | None:
        """One place attempt: None once the cube is seen on the goal, else why it is being placed again."""
        for _ in range(self.steps_per_try):
            action = np.asarray(self.place(run.obs), dtype=np.float32).copy()
            hand_z = float(run.obs[2])
            if action[3] <= 0 and hand_z > RELEASE_HAND_Z:
                action[3] = 1.0                                 # no letting go in the air
                self.kept_closed += 1
            self._step(run, action)
            if run.info.get("is_success"):
                return None
            if action[3] <= 0:                                  # let go low: rise, look, judge
                return self._after_release(run)
            if float(run.obs[3]) < EMPTY_GRIP_FRACTION * self.size:
                return self._after_release(run, "dropped")      # closed on nothing: the cube slipped out
        self._set_down(run)                                     # held on past the budget: put it down here
        return self._after_release(run, "timed out")

    def _set_down(self, run: PickRun) -> None:
        for _ in range(SET_DOWN_STEPS):
            if float(run.obs[2]) <= SET_DOWN_HAND_Z:
                break
            self._step(run, SET_DOWN)

    def _after_release(self, run: PickRun, reason: str | None = None) -> str | None:
        if not self.picker._back_off_and_look(run):            # straight up, open (no sweep), then look
            return reason or "lost sight of the cube"
        for _ in range(SETTLE_STEPS):
            if run.info.get("is_success"):
                return None
            before = run.obs[4:7].copy()
            self._step(run, HOLD_OPEN)
            if float(np.linalg.norm(run.obs[4:7] - before)) < REST_MOVE:
                break
        if run.info.get("is_success"):
            return None
        goal_dist = float(np.linalg.norm(run.obs[10:12] - run.obs[4:6]))
        if reason is None and goal_dist <= self.tolerance:
            return None
        return reason or f"missed the goal by {goal_dist * 100:.1f} cm"


__all__ = ["GOAL_MARGIN", "MAX_REPLACES", "RELEASE_HAND_Z", "SupervisedPlace"]
