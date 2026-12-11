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

``turn_and_pick`` (Phase 4) is one episode at a station: turn there from home (``motion.turn_to``), then this pick.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pickplace.pick_recovery import PickRun, Steps, SupervisedPick

from .failures import Stage
from .motion import TurnResult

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



# --------------------------------------------------------------- turn, then pick (Phase 4)
LOST_SIGHT = "lost sight of the cube"


@dataclass
class PickEpisode:
    """One turn-and-pick episode. ``outcome`` is "success" or the failure's stage (turn, limit, perception, grasp)."""
    outcome: str
    reason: str = ""
    turn: TurnResult | None = None
    recoveries: list[str] = field(default_factory=list)
    steps: int = 0
    lift: float = float("nan")       # simulator truth, scoring only
    width: float = float("nan")
    tilt: float = float("nan")


def turn_and_pick(env, picker: ABCDPick, seed: int, turn_from: str) -> PickEpisode:
    """Reset ``env`` (a ``StationPickPlaceEnv`` at the pick station) with the arm at home facing ``turn_from``,
    turn to the station, then run the release pick. Success: the turn finished within its limits and the pick
    ended with the cube held and lifted (the live ``held_up`` check)."""
    from .env import TurnError

    try:
        obs, info = env.reset(seed=seed, options={"turn_from": turn_from})
    except TurnError as exc:
        return PickEpisode(str(exc.result.stage), exc.result.reason, exc.result)
    run = picker.run(obs, info)
    ep = PickEpisode("success", turn=env.last_turn, recoveries=list(run.recoveries), steps=run.steps,
                     lift=float(env.scene.object_state().position[2] - env._object_z0),
                     width=float(env.controller.gripper_width()), tilt=float(env.scene.object_tilt()))
    if run.gave_up:
        ep.outcome, ep.reason = (str(Stage.PERCEPTION) if run.gave_up == LOST_SIGHT else str(Stage.GRASP)), run.gave_up
    elif not picker.done(run.info):
        ep.outcome, ep.reason = str(Stage.GRASP), "not held up"
    return ep
