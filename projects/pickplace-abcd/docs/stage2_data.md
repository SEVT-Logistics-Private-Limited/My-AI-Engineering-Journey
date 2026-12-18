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
uses format v3.0 and ships a v2.1 → v3.0 converter. **Conversion tested (18 Dec 2026)** with LeRobot 0.7.1's
`convert_dataset_v21_to_v30` on all 4 shards: 4/4 converted; every numeric column identical to v2.1 (144 episodes,
74,815 frames); 42 sampled frames per shard: state identical, max pixel difference vs the v2.1 video 0/255. The
first attempt failed on shards 02/03 (F14 in [failures.md](failures.md): episode rows with different fields); after
the fix the dataset was rebuilt as `abcd_expert_v1b` (same seeds; data and videos byte-identical to the first build,
144/144 replay logs equal; only `episodes.jsonl` changed). The converter drops `replay/`, so the v2.1 copy stays the
master.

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

[scripts/make_dataset.py](../scripts/make_dataset.py), tuning seeds only: 12 pairs × (10 scripted-expert
commands + 2 fault-injected takeover commands) = 144 episodes, one LeRobot v2.1 dataset per shard. The dataset is
not committed (video); its manifest is: [data/stage2_dataset.json](data/stage2_dataset.json). Rebuild it with the
command in the README; the tree SHA-256 in the manifest checks a rebuild.

## Gate results

All on 18 Dec 2026, 0 failures allowed; reported as measured.

**2.2 record gate**: [data/stage2_record_gate.json](data/stage2_record_gate.json), fresh gate seeds 87944–88243, 12 pairs × 25:

| Test | Result |
|---|---|
| commands (both runs succeed) | 300/300 |
| on_off (recorded run bit-identical to unrecorded: result + final physics state) | 300/300 |
| dataset (`validate`) | 300/300 (4 shards) |
| replay (every frame's state + final state bit-identical) | 300/300 (143,432 frames) |

Run 1 on seeds 89300–89599 failed 299/300 on replay ([F13](failures.md),
[evidence](data/stage2_record_gate_run1_f13.json)); fixed, regression-tested, rerun from 0 on the fresh seeds above.
The takeover gate's first seeds (89600–89899) had started on the old code and were retired unused.
Per command: 2.7 s unrecorded, 19.5 s recorded (p95 26.0 s), 1.2 s replay.

**2.3 takeover gate**: [data/stage2_takeover_gate.json](data/stage2_takeover_gate.json), fresh gate seeds 88244–88543,
12 pairs × 25, run in three parts on three machines and merged ([parts](data/stage2_takeover_parts/); the merge
refuses a missing part or a command run twice):

| Test | Result |
|---|---|
| safe_stop (first attempt: a labelled stop, no error code) | 300/300 (all `perception`, during the pick) |
| safety (step ≤ 1 cm, hand ≤ 1 cm outside the box, no joint-1 stop) | 300/300: max step 0.0100 m, max outside 0.000 m, 0 limit stops; speed clamps 23.0 mean / 35 max, workspace clamps 6.6 / 16 per session |
| hand_back (accepted, arm home and still) | 300/300 |
| retry (second autonomous attempt succeeds) | 300/300 |
| labels (one intervention, its stage only, 48 pre-roll frames) | 300/300 |
| data (`validate` + bit-identical replay) | 300/300 (219,259 frames, 25,631 operator frames) |

These bound each failure rate below 1% (95% confidence: 0 in 300 → < 3/300). The scripted operator stands in
for a person; a real operator's inputs are filtered by the same code.

**2.4 dataset**: [data/stage2_dataset.json](data/stage2_dataset.json), tuning seeds 28000–28143: 144/144 kept
(120 expert, 24 takeover), 144/144 validated and replayed bit for bit, 74,815 frames (2,023 operator frames),
135 MB, tree SHA-256 `d819ea6d…`. Loaded with LeRobot 0.3.3: all four shards, 144 episodes, 74,815 frames, videos
decoded, shapes as in the schema.
