# Recording and taking over (R9)

Every run can be recorded and played back **exactly**: the replay ends in the same state, to the last bit. A dataset uses the [LeRobot](https://github.com/huggingface/lerobot) v2.1 layout at 24 frames a second, as in ABCD Stage 2, extended for a robot that drives.

## Make a dataset

```bash
pip install -e ".[data]"
```

```bash
python scripts/make_dataset.py out/fetch --episodes 20 --pictures
```

Each episode is one typed command in a new world. Pictures are drawn afterwards from the replay, because drawing is slow on a CPU: 3 episodes with both cameras took 129 s here, on a machine that was busy with other tests. At the end the whole dataset is read back and checked.

## What is in it

| Column | Size | What |
|---|---|---|
| `observation.state` | 18 | 7 joints, finger gap, grip point (position and rotation), where the robot believes it is |
| `action` | 10 | to the next frame: grip point's move and turn, gripper, speed of the base (forward, left, turning) |
| `action.joint_targets` | 8 | 7 joint targets and the gripper |
| `privileged.state` | 24 | the simulator's truth: base and blocks. For judging only, never an input |
| `observation.images.wrist`, `.base` | 160 × 120 | with `--pictures` |
| `is_intervention`, `is_pre_roll`, `failure_stage` | 1 each | a person drives; the 2 s before that; the label of the stop |

`replay/` holds the start state and every command sent. It is ours, not LeRobot's: keep the folder as the master copy when converting to v3.0. An exact replay needs the same MuJoCo version and the same kind of processor.

## Taking over after a safe stop

1. The robot stops, says why, and holds still.
2. **Take the controls** on the page: manual mode starts where the robot stands, with the arm as it is.
3. The person finishes the job and presses **Done**. The arm folds and the robot drives home.
4. The next typed command works. In a recording, the person's frames and the 2 s before them are marked.

If the robot touches something it must not, only Reset works.

## How it is tested

```bash
python scripts/record_gate.py --runs 20 --first 20000
```

- **Recorded = unrecorded:** the same command without and with the recorder gives the same result and the same final state; the dataset is written, read back and replayed.
- **Takeover:** five things go wrong on purpose (the block slips away, is pulled out, is pushed off, time runs out, the lens is covered). A scripted person finishes the job by hand within every limit of gate M.
