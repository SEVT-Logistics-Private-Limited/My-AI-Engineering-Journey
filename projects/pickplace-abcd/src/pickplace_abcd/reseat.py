"""The transport grasp (Phase 5, failure F9): re-seat the block before the swing, so it is carried in a known hold.

The release pick (``pick.ABCDPick``: learned pick + recoveries) ends with the block held and lifted, which is all
a pick at one station needs. In the tuning sweep 3 holds in 4,200 were not good enough to be carried: the block
sat up to 25 mm off the hand's centre line along the finger pads, or wedged against the palm (9-17 N) off-centre.
Carried, such a block turns between the fingers (more than 1 cm in the hand: the swing's slip stop) or falls
out (tuning seeds 15633 A>D, 16731 B>D, 17757 C>D). The robot cannot tell these holds apart: the overhead camera
sees nothing of a held block (the hand hides all of it), and width, hand height and the estimate at first
contact do not separate them (docs/failures.md, F9).

So the grasp is made good by construction instead of checked: the block is carried to the station's centre line
(its drop-zone centre, where the swing starts) and set down there, let go, looked at with the arm out of view (pushed over first if it rests on an edge, F8), and picked again by the live scripted
pick (``pipeline.PickPipeline``), which centres the hand on the camera's estimate, turns the wrist to the block's
seen yaw and closes at the block's centre height: a centred, shallow, face-to-face hold. The new hold's width is
checked; anything wrong is retried, at most ``RESEAT_TRIES`` times, each logged, then refused with its label.

Why the centre line (F11): picked again where it was, a rotated block near a back station's box edge left joint 1
at 160-161 degrees: the live IK starts from the current joints and shares the wrist turn between joints 1 and 3
(D7), past the swing's limit - margin (158) before the swing moved. On the centre line the pick needs joint 1 near
the station angle.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from pickplace.pick_recovery import DIAGONAL_HOLD_FRACTION
from pickplace.planning.executor import EMPTY_GRIP_FRACTION

from .failures import Stage
from .pick import (
    FLAT_Z_MARGIN,
    NARROW_HOLD_FRACTION,
    TIP_END,
    TIP_HAND_Z,
    TIP_SAFE_Z,
    TIP_START,
    TIP_TRIES,
)

RESEAT_TRIES = 2
SET_DOWN_CLEARANCE = 0.005           # hand this far above a flat block's centre height when letting go
RISE_Z = 0.15                        # straight up to here after letting go, clear of the block
LOOK_POSE = np.array([0.30, 0.0, 0.25])   # station frame: the arm out of the overhead camera's view
OPEN_STEPS = 10


@dataclass
class Reseat:
    ok: bool = False
    stage: Stage | None = None       # on refusal: grasp or perception
    reason: str = ""
    retries: list[str] = field(default_factory=list)   # why each attempt was repeated
    tips: int = 0                    # push-overs of a block left on an edge (F8)
    yaw: float = 0.0                 # the new hold's wrist yaw (station frame)
    width: float = float("nan")      # the new hold's finger width (m)


def reseat(env, size: float | None = None) -> Reseat:
    """Set the held block down, look, and pick it again with the scripted pick. ``env`` is a
    ``StationPickPlaceEnv`` after a successful release pick; on success it holds the block lifted, centred in the
    hand, with its estimator attached and its target at the hand (ready for ``motion.swing``)."""
    ctl, picker = env.controller, env._picker
    size = float(size or env.cfg.object.size)
    sync = None
    if env.obs_source == "perception":
        # The estimator follows the gripper every tick without a new camera frame: it starts from the look's
        # detection, records the block's offset when the fingers close on it, and attaches (rendering a frame
        # every tick would triple the re-seat's time and add nothing while the hand hides the block).
        def sync() -> None:
            env.estimator.update(None, ctl.ee_position(), ctl.gripper_width(), env._gripper_closed)
    res = Reseat()
    for attempt in range(RESEAT_TRIES + 1):
        _let_go(env, sync, np.asarray(env.layout.frame.drop_center, float))
        det = picker.perceive()
        if det is None:
            return _refuse(env, res, Stage.PERCEPTION, "the block is not seen after letting go")
        for axis in _tip_axes(env.wrist_yaw)[:TIP_TRIES]:
            if not _standing(det, size):
                break
            _push_over(env, det, axis, sync)
            res.tips += 1
            det = picker.perceive()
            if det is None:
                return _refuse(env, res, Stage.PERCEPTION, "the block is not seen after pushing it over")
        if sync is not None:
            env.estimator.update(det, ctl.ee_position(), ctl.gripper_width(), False)    # where the block is now
        env._gripper_closed = True                       # so the estimator sees the hold form (and attaches)
        picker.on_step = sync
        try:
            pick = picker.pick()
        finally:
            picker.on_step = None
        res.width = float(ctl.gripper_width())
        reason = _hold_problem(pick, res.width, size)
        if reason is None:
            res.ok, res.yaw = True, float(det.yaw)
            env._wrist_yaw, env._wrist_locked = res.yaw, True     # the hand holds the yaw it grasped at
            env.reprime()
            return res
        res.retries.append(reason)
    return _refuse(env, res, Stage.GRASP, f"{res.retries[-1]} after {RESEAT_TRIES} re-seats")


def _let_go(env, sync, set_down_xy: np.ndarray | None = None) -> None:
    """Carry whatever is held to ``set_down_xy`` (station frame; None: where it is) at its height, lower it until a
    flat block would rest on the floor, open, rise, and leave the camera's view."""
    ctl, yaw = env.controller, env.wrist_yaw
    hand = ctl.ee_position()
    if env._gripper_closed:
        if set_down_xy is not None:
            hand = np.r_[set_down_xy, hand[2]]
            ctl.move_linear(hand, yaw, on_step=sync)
        ctl.move_linear(np.r_[hand[:2], env.cfg.object.size / 2 + SET_DOWN_CLEARANCE], yaw, on_step=sync)
    env._gripper_closed = False
    ctl.actuate_gripper(closed=False, steps=OPEN_STEPS, on_step=sync)
    ctl.move_linear(np.r_[ctl.ee_position()[:2], RISE_Z], yaw, on_step=sync)
    ctl.move_linear(LOOK_POSE, 0.0, on_step=sync)
    env.release_wrist_alignment()


def _standing(det, size: float) -> bool:
    """The detector sees the top face: a block on an edge or a corner shows its centre high (F8)."""
    return float(det.position[2]) - size / 2 > size / 2 + FLAT_Z_MARGIN


def _tip_axes(yaw: float) -> list[np.ndarray]:
    return [np.array([-np.sin(yaw), np.cos(yaw)]), np.array([np.cos(yaw), np.sin(yaw)])]


def _push_over(env, det, axis: np.ndarray, sync) -> None:
    """F8's push with the arm's own moves: closed fingers down beside the block, then a sweep into it."""
    ctl = env.controller
    c = np.asarray(det.position, float)[:2]
    start, end = c + TIP_START * axis, c + TIP_END * axis
    env._gripper_closed = False                          # nothing held: the estimator must not attach to air
    ctl.actuate_gripper(closed=True, steps=OPEN_STEPS, on_step=sync)
    for target in (np.r_[start, TIP_SAFE_Z], np.r_[start, TIP_HAND_Z], np.r_[end, TIP_HAND_Z],
                   np.r_[end, RISE_Z], LOOK_POSE):
        ctl.move_linear(target, 0.0, on_step=sync)
    ctl.actuate_gripper(closed=False, steps=OPEN_STEPS, on_step=sync)


def _hold_problem(pick, width: float, size: float) -> str | None:
    """None for a face-to-face hold, lifted; else why the re-seat must be repeated."""
    if not pick.success:
        return f"scripted pick: {pick.outcome.value}"
    if width < EMPTY_GRIP_FRACTION * size:
        return "missed"
    if width < NARROW_HOLD_FRACTION * size:
        return "narrow"
    if width > DIAGONAL_HOLD_FRACTION * size:
        return "diagonal"
    return None


def _refuse(env, res: Reseat, stage: Stage, reason: str) -> Reseat:
    res.stage, res.reason = stage, reason
    env.reprime()
    return res
