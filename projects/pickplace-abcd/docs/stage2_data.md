# Stage 2: data foundations (recorder, takeover, dataset)

Stage 2 of the [Physical AI direction](physical_ai_direction.md): simulator-independent foundations, proven in
PyBullet, at no cost. It was started before the Stage 1 sign-off ([decision record](stage1_decision_record.md),
PROPOSED) at the user's request; nothing here depends on those decisions. The release path is unchanged: the
recorder only watches, and takeover happens between commands, never inside a skill.

Code: [src/pickplace_abcd/data/](../src/pickplace_abcd/data/). Install with the `data` extra (`pyarrow`,
`imageio-ffmpeg`; `requirements.txt` includes it).

## 2.1 Schema: LeRobot v2.1, mobile-ready

[schema.py](../src/pickplace_abcd/data/schema.py). One episode = one command. Layout: `meta/info.json`,
`tasks.jsonl`, `episodes.jsonl`, `episodes_stats.jsonl`; `data/chunk-000/episode_XXXXXX.parquet`;
`videos/chunk-000/<camera>/episode_XXXXXX.mp4` (H.264, yuv420p); plus our own
`replay/chunk-000/episode_XXXXXX.jsonl.gz` (the command log that rebuilds the episode exactly).

| Key | Shape | What |
|---|---|---|
| `observation.state` | 18 | q1–q7, gripper width, end effector in the robot base frame (xyz + quaternion xyzw), base x, y, yaw (zeros: fixed base) |
| `observation.images.wrist` | 128×128×3 video | camera on the hand, looking along the fingers |
| `observation.images.overview` | 128×128×3 video | top-down, all four stations |
| `action` | 10 | end-effector delta to the next frame (dx, dy, dz, rotation vector; from forward kinematics, so scripted turns and swings are covered), gripper 0 open / 1 closed, base vx, vy, ωz (zeros) |
| `action.joint_targets` | 9 | the native command: 7 joint targets + 2 finger targets |
| `is_intervention` | 1 | the operator is driving |
| `is_pre_roll` | 1 | the 2 s (48 frames) before an intervention |
| `failure_stage` | 1 | index into `none, plan, perception, turn, grasp, transit, limit, place, navigation` (set only during an intervention: the stop that caused it) |
| `next.done`, `timestamp`, `frame_index`, `episode_index`, `index`, `task_index` | 1 | LeRobot bookkeeping |

24 frames per second: one frame per 10 physics steps (240 Hz), the same clock as the policies. Loading checked
with LeRobot 0.3.3 (`LeRobotDataset`: 6 episodes, 2,843 frames, videos decoded, shapes as above). LeRobot ≥ 0.4
uses format v3.0 and ships a v2.1 → v3.0 converter; the conversion is **not tested** here.

## 2.2 Recorder

- [tap.py](../src/pickplace_abcd/data/tap.py) logs every call that changes the simulation for one physics
  client: motor commands, state resets, world edits (bodies, shapes, constraints, dynamics) and steps. Replaying
  the log from the same start is bit-identical; ids of created bodies are checked. Any other state-changing call
  is caught and the episode refused, so a recording that cannot be replayed is never written silently. World
  edits were added after the first record gate ([F13](failures.md): a visual-only goal-marker swap changed
  Bullet's contact order).
- [recorder.py](../src/pickplace_abcd/data/recorder.py) takes a frame every 10 physics steps from the physics
  clock (so the turn inside `env.reset` is covered too) and builds the action from the next frame.
- [writer.py](../src/pickplace_abcd/data/writer.py) writes and `validate`s the dataset (features, shapes, finite
  values, indices, timestamps, labels, video frame counts, replay logs).
- Cost: about 20 s per recorded command (two camera renders per frame) vs 2.8 s unrecorded; replay about 1.1 s.

## 2.3 Takeover switch

[takeover.py](../src/pickplace_abcd/data/takeover.py). When the robot stops safely (a labelled failure), the
operator drives with the v10 teleop mapping (imported, unchanged). The `autopilot` event hands back: the arm rises
clear, opens, goes home and settles until the turn's start check passes; the executor then runs the command again
from the world as it is. Safety limits enforced in code on every operator tick:

| Limit | Rule |
|---|---|
| Workspace | the commanded target is clipped to the station's box (v10 `workspace`: x 0.30–0.75, y −0.30–0.30, z 0.01–0.35 m) |
| Speed | at most 1 cm per tick (0.24 m/s); faster input is scaled down |
| Joint 1 | within 8° of its limit (158°) the arm holds and the session ends without a hand-back |
| Hand-back | refused while a finger touches the block |

Fault injection for gates and data: when the arm first moves, the block jumps to a random spot and yaw at a
third station. The robot's view is now wrong, so it must stop safely; a scripted operator (lift, 36 random held
controls, sometimes at top speed, hand back) takes over.

## 2.4 Small expert dataset

[scripts/make_dataset.py](../scripts/make_dataset.py), tuning seeds only. The dataset is not committed (video);
its manifest is: [data/stage2_dataset.json](data/stage2_dataset.json).

## Gate results

RESULTS_PLACEHOLDER
