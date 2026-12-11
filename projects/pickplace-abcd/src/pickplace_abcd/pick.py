"""The ABCD pick: the live supervised pick plus a narrow-hold check (failure F2, docs/failures.md).

The live supervisor (``pickplace.pick_recovery.SupervisedPick``) already puts down a cube held across its diagonal
(fingers wider than ``DIAGONAL_HOLD_FRACTION`` of the cube). It does not catch the opposite edge case: the
descending fingers tip the cube about 11 degrees before closing, and in about 1 pick in 300 they close on a cube
tipped 36-45 degrees, gripping two of its edges instead of two faces. The fingers then stand *narrower* than the
cube (measured 25.8-38.7 mm on a 40 mm cube, against 39.5 mm and up for every face-to-face hold, 3000 tuning
picks). Set down like that, the cube can land on a corner and stay balanced there (seeds 50146 at B, 10097 at A).

The check uses only what a real arm knows, the fingers' width once the cube is lifted. The recovery is the live
one for a diagonal hold: lower the cube back onto the table, let go, back off, look and pick again, at most
``MAX_RECOVERIES`` times, each recorded with its reason.
"""

from __future__ import annotations

from typing import Any, Callable

from pickplace.pick_recovery import PickRun, Steps, SupervisedPick, held_up

# Face to face the fingers stand at least 0.987 of the cube apart (39.5 mm of 40, 3000 tuning picks); gripping two
# edges of a cube tipped 36-45 degrees, at most 0.968 (38.7 mm).
NARROW_HOLD_FRACTION = 0.975
NARROW = "narrow"


class ABCDPick(SupervisedPick):
    """``SupervisedPick`` that also refuses an edge-to-edge (narrow) hold."""

    def _check_hold(self, run: PickRun) -> str | None:
        reason = super()._check_hold(run)
        if reason is None and float(run.obs[3]) < NARROW_HOLD_FRACTION * self.size:
            return NARROW
        return reason

    def back_off_and_look(self, run: PickRun) -> Steps:
        # The live loop sets a diagonal hold down before backing off; a narrow hold gets the same.
        if run.recoveries and run.recoveries[-1] == NARROW:
            yield from self._set_down(run)
        return (yield from super().back_off_and_look(run))


def abcd_pick_run(env, model, obs, info, rec: Callable[[], None], max_steps: int) -> PickRun:
    """Run ``ABCDPick`` with the pick-and-lift ``model`` until the cube is held up. Requires ``rl.pick_recovery``."""
    if not env.cfg.rl.pick_recovery:
        raise ValueError("the ABCD pick extends the live supervised pick: set rl.pick_recovery")
    return ABCDPick(env, lambda o: model.predict(o, deterministic=True)[0], held_up(env), max_steps, rec).run(obs, info)


def abcd_learned_pick(env, model, obs, info, rec: Callable[[], None], max_steps: int) -> tuple[Any, dict, int]:
    """Drop-in for the live ``evaluate._learned_pick`` (same arguments and result) that runs ``ABCDPick``."""
    run = abcd_pick_run(env, model, obs, info, rec, max_steps)
    if run.recoveries or run.gave_up:
        print(f"  pick recovered from: {', '.join(run.recoveries) or '-'}"
              + (f"; gave up: {run.gave_up}" if run.gave_up else ""))
    return run.obs, run.info, run.steps
