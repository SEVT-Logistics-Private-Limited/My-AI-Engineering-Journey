"""What one recorded frame holds: LeRobot dataset format v2.1, as in ABCD Stage 2, for a robot that drives.

Based on projects/pickplace-abcd/src/pickplace_abcd/data/schema.py at fe42440. New in this version (``SCHEMA_VERSION`` 2):
the base moves, so its pose and speed are real numbers; a takeover's labels are those of this project; and
``privileged.state`` holds what only the simulator knows.

24 frames a second. The robot's control step is 20 ms, so frame k is the first step at or after k/24 s.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from ..failures import LABELS

CODEBASE_VERSION = "v2.1"
SCHEMA_VERSION = 2
FPS = 24
ROBOT_TYPE = "tidybot_house_fetch"
CHUNK_SIZE = 1000
IMAGE_SHAPE = (120, 160, 3)
PRE_ROLL_S = 2.0
BLOCKS = ("RED_BLOCK", "BLUE_BLOCK", "GREEN_BLOCK")
FAILURE_STAGES = ("none", *LABELS)

JOINTS = [f"joint_{k}" for k in range(1, 8)]
POSE = ("x", "y", "z", "qx", "qy", "qz", "qw")
# Joints (rad), the gap between the finger pads (m), the grip point in the robot's frame, and where the robot believes it is.
STATE_NAMES = [*JOINTS, "gripper_width", *(f"ee_{k}" for k in POSE), "base_x", "base_y", "base_yaw"]
# To the next frame, in the robot's frame: grip point's move and turn; gripper 0 open, 1 closed; the base's mean speed.
ACTION_NAMES = ["ee_dx", "ee_dy", "ee_dz", "ee_drx", "ee_dry", "ee_drz", "gripper", "base_vx", "base_vy", "base_wz"]
JOINT_TARGET_NAMES = [*JOINTS, "gripper"]
# The simulator's truth: never an input for a policy, only for judging one.
PRIVILEGED_NAMES = ["base_x", "base_y", "base_yaw", *(f"{b.lower()}_{k}" for b in BLOCKS for k in POSE)]
VIDEO_KEYS = ("observation.images.wrist", "observation.images.base")
VECTORS = {"observation.state": STATE_NAMES, "action": ACTION_NAMES, "action.joint_targets": JOINT_TARGET_NAMES,
           "privileged.state": PRIVILEGED_NAMES}
FLAGS = {"is_intervention": "bool", "is_pre_roll": "bool", "failure_stage": "int64", "next.done": "bool"}
BOOKKEEPING = {"timestamp": "float32", "frame_index": "int64", "episode_index": "int64", "index": "int64", "task_index": "int64"}
COLUMNS = (*VECTORS, *FLAGS, *BOOKKEEPING)


class SchemaError(ValueError):
    """A frame or a dataset that does not follow the schema."""


def features(videos: bool, fps: int = FPS) -> dict[str, dict[str, Any]]:
    h, w, c = IMAGE_SHAPE
    video = {"dtype": "video", "shape": list(IMAGE_SHAPE), "names": ["height", "width", "channels"],
             "info": {"video.height": h, "video.width": w, "video.channels": c, "video.codec": "h264", "video.pix_fmt": "yuv420p",
                      "video.is_depth_map": False, "video.fps": fps, "has_audio": False}}
    out: dict[str, dict[str, Any]] = {k: {"dtype": "float32", "shape": [len(n)], "names": list(n)} for k, n in VECTORS.items()}
    out |= {k: {"dtype": t, "shape": [1], "names": None} for k, t in (FLAGS | BOOKKEEPING).items()}
    out["failure_stage"]["names"] = list(FAILURE_STAGES)
    return out | ({k: dict(video) for k in VIDEO_KEYS} if videos else {})


def check_frame(frame: dict[str, Any]) -> None:
    """Every key there, the right shape, finite numbers, a known label."""
    if missing := [k for k in (*VECTORS, *FLAGS) if k not in frame]:
        raise SchemaError(f"frame is missing {missing}")
    for k, names in VECTORS.items():
        v = np.asarray(frame[k])
        if v.shape != (len(names),):
            raise SchemaError(f"{k}: shape {v.shape}, expected ({len(names)},)")
        if not np.isfinite(v).all():
            raise SchemaError(f"{k}: not finite")
    if not 0 <= int(frame["failure_stage"]) < len(FAILURE_STAGES):
        raise SchemaError(f"failure_stage {frame['failure_stage']} outside 0..{len(FAILURE_STAGES) - 1}")


def stage_index(label: str | None) -> int:
    if label is None:
        return 0
    if label not in FAILURE_STAGES:
        raise SchemaError(f"unknown label {label!r}; use one of {FAILURE_STAGES}")
    return FAILURE_STAGES.index(label)
