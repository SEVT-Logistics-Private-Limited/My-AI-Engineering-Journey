"""The recorded-data schema (Stage 2.1): LeRobot dataset format v2.1, mobile-ready.

One frame per control tick (24 Hz: 240 Hz physics, 10 substeps). Every feature is fixed-size so the same schema
serves the fixed-base Panda here and a mobile manipulator later (Stage 4): the base fields are zero for a fixed
base, and ``navigation`` is already a failure stage.

Frames (``data/chunk-XXX/episode_XXXXXX.parquet``):

    observation.state         18 x float32  arm joints (7, rad), gripper width (m), end-effector pose in the
                                            base frame (position m, quaternion xyzw), base pose (x, y, yaw)
    observation.images.wrist  128x128 RGB   video, the camera on the hand
    observation.images.overview 128x128 RGB video, fixed, above the base
    action                    10 x float32  unified action: end-effector delta to the next frame in the base
                                            frame (dx, dy, dz in m; rotation vector in rad), gripper command
                                            (0 open, 1 closed), base velocity (vx, vy in m/s, wz in rad/s)
    action.joint_targets      9 x float32   native action: the position targets the controller sent for the
                                            next tick (7 arm joints, 2 fingers)
    is_intervention           bool          a human (or scripted operator) drives this frame
    is_pre_roll               bool          within the 2 s before an intervention (oversampled in training)
    failure_stage             int64         index into FAILURE_STAGES: why the operator took over (0 = none)
    next.done                 bool          the last frame of the episode
    timestamp, frame_index, episode_index, index, task_index   (LeRobot's own columns)

The end-effector delta is computed from forward kinematics of the measured joints, so scripted turns and swings
(joint-space moves) have a well-defined action too. ``action.joint_targets`` is exact; the bit-exact replay uses
the command log kept beside the dataset (``replay/``), which also holds the physics steps between frames.
"""

from __future__ import annotations

from typing import Any

import numpy as np

CODEBASE_VERSION = "v2.1"
FPS = 24
ROBOT_TYPE = "franka_panda_abcd"
CHUNK_SIZE = 1000
IMAGE_SHAPE = (128, 128, 3)
PRE_ROLL_S = 2.0
FAILURE_STAGES = ("none", "plan", "perception", "turn", "grasp", "transit", "limit", "place", "navigation")

STATE_NAMES = ([f"joint_{k}" for k in range(1, 8)] + ["gripper_width"]
               + ["ee_x", "ee_y", "ee_z", "ee_qx", "ee_qy", "ee_qz", "ee_qw"] + ["base_x", "base_y", "base_yaw"])
ACTION_NAMES = ["ee_dx", "ee_dy", "ee_dz", "ee_drx", "ee_dry", "ee_drz", "gripper", "base_vx", "base_vy", "base_wz"]
JOINT_TARGET_NAMES = [f"joint_{k}" for k in range(1, 8)] + ["finger_left", "finger_right"]
VIDEO_KEYS = ("observation.images.wrist", "observation.images.overview")


def _video(fps: int) -> dict[str, Any]:
    h, w, c = IMAGE_SHAPE
    return {"dtype": "video", "shape": list(IMAGE_SHAPE), "names": ["height", "width", "channels"],
            "info": {"video.height": h, "video.width": w, "video.channels": c, "video.codec": "h264",
                     "video.pix_fmt": "yuv420p", "video.is_depth_map": False, "video.fps": fps,
                     "has_audio": False}}


def features(fps: int = FPS) -> dict[str, dict[str, Any]]:
    one = {"shape": [1], "names": None}
    return {
        "observation.state": {"dtype": "float32", "shape": [len(STATE_NAMES)], "names": STATE_NAMES},
        **{k: _video(fps) for k in VIDEO_KEYS},
        "action": {"dtype": "float32", "shape": [len(ACTION_NAMES)], "names": ACTION_NAMES},
        "action.joint_targets": {"dtype": "float32", "shape": [len(JOINT_TARGET_NAMES)],
                                 "names": JOINT_TARGET_NAMES},
        "is_intervention": {"dtype": "bool", **one},
        "is_pre_roll": {"dtype": "bool", **one},
        "failure_stage": {"dtype": "int64", "shape": [1], "names": list(FAILURE_STAGES)},
        "next.done": {"dtype": "bool", **one},
        "timestamp": {"dtype": "float32", **one},
        "frame_index": {"dtype": "int64", **one},
        "episode_index": {"dtype": "int64", **one},
        "index": {"dtype": "int64", **one},
        "task_index": {"dtype": "int64", **one},
    }


# The per-frame columns the recorder fills (the rest are bookkeeping the writer adds).
FRAME_KEYS = ("observation.state", "action", "action.joint_targets", "is_intervention", "is_pre_roll",
              "failure_stage")


class SchemaError(ValueError):
    """A frame or a dataset that does not follow the schema."""


def check_frame(frame: dict[str, Any]) -> None:
    """One recorded frame: every key present, the right shape and a finite value."""
    feats = features()
    missing = [k for k in (*FRAME_KEYS, *VIDEO_KEYS) if k not in frame]
    if missing:
        raise SchemaError(f"frame is missing {missing}")
    for k in FRAME_KEYS:
        v = np.asarray(frame[k])
        want = tuple(feats[k]["shape"])
        if v.shape != want and not (want == (1,) and v.shape == ()):
            raise SchemaError(f"{k}: shape {v.shape}, expected {want}")
        if v.dtype.kind == "f" and not np.all(np.isfinite(v)):
            raise SchemaError(f"{k}: not finite")
    stage = int(np.asarray(frame["failure_stage"]).reshape(-1)[0])
    if not 0 <= stage < len(FAILURE_STAGES):
        raise SchemaError(f"failure_stage {stage} outside 0..{len(FAILURE_STAGES) - 1}")
    for k in VIDEO_KEYS:
        img = np.asarray(frame[k])
        if img.shape != IMAGE_SHAPE or img.dtype != np.uint8:
            raise SchemaError(f"{k}: {img.shape} {img.dtype}, expected {IMAGE_SHAPE} uint8")


def stage_index(stage: str | None) -> int:
    if stage is None:
        return 0
    try:
        return FAILURE_STAGES.index(str(stage))
    except ValueError:
        raise SchemaError(f"unknown failure stage {stage!r}; use one of {FAILURE_STAGES}") from None
