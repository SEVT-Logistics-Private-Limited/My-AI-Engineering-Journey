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

A cube set down from a diagonal or narrow hold can come to rest balanced on one edge, tipped 45 degrees (failure
F8): the live recovery assumes it falls flat. Picked again like that, the fingers close across the same diagonal,
every time (tuning seed 15981 at B: four diagonal holds, then a give-up). So after a set-down, once the camera sees
the cube again, a cube whose centre stands higher than a flat one's (``FLAT_Z_MARGIN``) is pushed over first: the
closed fingers sweep sideways at mid height into its upper face, across the plane the diagonal hold tipped it in,
and it falls flat. Each push is recorded (``ABCDPick.tips``); at most ``TIP_TRIES`` per recovery.

``turn_and_pick`` (Phase 4) is one episode at a station: turn there from home (``motion.turn_to``), then this pick.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from pickplace.pick_recovery import PickRun, Steps, SupervisedPick

from .failures import Stage
from .motion import TurnResult

# Face to face the fingers stand at least 0.987 of the cube apart (39.5 mm of 40, 3000 tuning picks); gripping two
# edges of a cube tipped 36-45 degrees, at most 0.968 (38.7 mm).
NARROW_HOLD_FRACTION = 0.975
NARROW = "narrow"
DIAGONAL = "diagonal"                 # the live supervisor's reason for a diagonal hold

# A flat cube's centre is seen at size/2 (camera error about 2 mm); balanced on an edge, at size/2 * (sqrt 2 - 1)
# = 8.3 mm higher (seen 10.9 mm higher at 15981@B); on a corner higher still.
FLAT_Z_MARGIN = 0.006
# The push (F8), relative to the cube's estimated centre along the tipping axis. The closed fingers come down
# beside the cube, clear of its widest extent (size/sqrt 2 = 28 mm, fingers about 10 mm thick, 15 mm spare),
# at a fingertip height between the 45-degree cube's side corner and its top (about 35 mm; fingertips 11 mm under
# the hand), then sweep in until their leading side is 10 mm past the face: about 15 degrees of tipping, past the
# balance point, and still short of where the flat cube lands.
TIP_START, TIP_END = -0.055, -0.020
TIP_HAND_Z, TIP_SAFE_Z = 0.046, 0.10
TIP_TRIES = 2                         # the hold's finger axis first, then across it
MOVE_TOLERANCE, MOVE_STEPS = 0.003, 25


class ABCDPick(SupervisedPick):
    """``SupervisedPick`` that also refuses an edge-to-edge (narrow) hold (F2) and pushes over a cube left standing
    on an edge after a set-down (F8)."""

    def run(self, obs, info) -> PickRun:
        self.tips: list[str] = []
        return super().run(obs, info)

    def _check_hold(self, run: PickRun) -> str | None:
        # The wrist yaw of the hold: the plane a bad hold tipped the cube in is the fingers' (F8).
        self._hold_yaw = float(getattr(self.env, "wrist_yaw", 0.0) or 0.0)
        reason = super()._check_hold(run)
        if reason is None and float(run.obs[3]) < NARROW_HOLD_FRACTION * self.size:
            return NARROW
        return reason

    def back_off_and_look(self, run: PickRun) -> Steps:
        # The live loop sets a diagonal hold down before backing off; a narrow hold gets the same.
        set_down = bool(run.recoveries) and run.recoveries[-1] in (NARROW, DIAGONAL)
        if run.recoveries and run.recoveries[-1] == NARROW:
            yield from self._set_down(run)
        seen = yield from super().back_off_and_look(run)
        if not (seen and set_down):
            return seen
        yaw = getattr(self, "_hold_yaw", 0.0)
        for axis in (np.array([-np.sin(yaw), np.cos(yaw)]), np.array([np.cos(yaw), np.sin(yaw)]))[:TIP_TRIES]:
            if not self.standing():
                return True
            yield from self._tip(run, axis)
            self.tips.append(f"tip after {run.recoveries[-1]}")
            seen = yield from super().back_off_and_look(run)
            if not seen:
                return False
        return True              # still standing: the pick tries anyway, and its checks report what happens

    # ------------------------------------------------------------------ F8: a cube left standing on an edge
    def standing(self) -> bool:
        """The camera sees the cube's centre higher than a flat cube's: it rests on an edge or a corner."""
        return float(self.env.object_estimate[2]) > self.size / 2 + FLAT_Z_MARGIN

    def _tip(self, run: PickRun, axis: np.ndarray) -> Steps:
        """Push the standing cube over: closed fingers down beside it, a sideways sweep into it along ``axis``."""
        c = np.asarray(self.env.object_estimate, float)[:2]
        start, end = c + TIP_START * axis, c + TIP_END * axis
        for target in (np.r_[run.obs[:2], TIP_SAFE_Z], np.r_[start, TIP_SAFE_Z], np.r_[start, TIP_HAND_Z],
                       np.r_[end, TIP_HAND_Z]):
            yield from self._move_to(run, target)

    def _move_to(self, run: PickRun, target: np.ndarray) -> Steps:
        """Straight towards ``target`` (the hand, station frame), fingers closed, at most ``MOVE_STEPS`` steps."""
        scale = float(self.env.cfg.rl.action_scale)
        for _ in range(MOVE_STEPS):
            d = np.asarray(target, float) - np.asarray(run.obs[:3], float)
            if np.linalg.norm(d) <= MOVE_TOLERANCE:
                return
            yield from self.step(run, np.r_[np.clip(d / scale, -1.0, 1.0), 1.0])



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
