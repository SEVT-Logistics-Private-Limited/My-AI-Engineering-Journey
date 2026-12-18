"""Stage 2.1-2.2: the dataset schema, the writer and its validator, the command tap, exact replay, and the recorder."""

import json
import math
import shutil

import numpy as np
import pybullet as p
import pybullet_data
import pytest

pytest.importorskip("pyarrow")

from pickplace_abcd.data import schema
from pickplace_abcd.data.recorder import Episode, Recorder, rotvec_between
from pickplace_abcd.data.tap import CommandTap, TapError, load_log, replay, save_log
from pickplace_abcd.data.writer import LeRobotWriter, read_episode, read_jsonl, validate


# ---------------------------------------------------------------------- schema
def test_the_schema_names_every_vector_entry():
    f = schema.features()
    assert f["observation.state"]["shape"] == [len(schema.STATE_NAMES)] == [18]
    assert f["action"]["shape"] == [len(schema.ACTION_NAMES)] == [10]
    assert f["action.joint_targets"]["shape"] == [9]
    assert schema.FAILURE_STAGES[0] == "none" and "navigation" in schema.FAILURE_STAGES   # mobile-ready
    assert {"base_x", "base_y", "base_yaw"} <= set(schema.STATE_NAMES)
    assert {"base_vx", "base_vy", "base_wz"} <= set(schema.ACTION_NAMES)


def frame(k=0, **over):
    f = {"observation.state": np.zeros(18, np.float32), "action": np.zeros(10, np.float32),
         "action.joint_targets": np.zeros(9, np.float32), "is_intervention": False, "is_pre_roll": False,
         "failure_stage": 0, "next.done": False,
         "observation.images.wrist": np.full(schema.IMAGE_SHAPE, k % 255, np.uint8),
         "observation.images.overview": np.full(schema.IMAGE_SHAPE, 255 - k % 255, np.uint8)}
    f.update(over)
    return f


@pytest.mark.parametrize("bad", [
    {"action": np.zeros(7, np.float32)},
    {"observation.state": np.full(18, np.nan, np.float32)},
    {"failure_stage": 99},
    {"observation.images.wrist": np.zeros((64, 64, 3), np.uint8)},
])
def test_check_frame_refuses_a_bad_frame(bad):
    with pytest.raises(schema.SchemaError):
        schema.check_frame(frame(**bad))


def test_stage_index():
    assert schema.stage_index(None) == 0 and schema.FAILURE_STAGES[schema.stage_index("grasp")] == "grasp"
    with pytest.raises(schema.SchemaError):
        schema.stage_index("teleport")


def test_rotvec_between():
    q0 = p.getQuaternionFromEuler([0, 0, 0])
    assert np.allclose(rotvec_between(q0, q0), 0)
    q1 = p.getQuaternionFromEuler([0, 0, math.pi / 2])
    assert np.allclose(rotvec_between(q0, q1), [0, 0, math.pi / 2], atol=1e-9)
    q2 = p.getQuaternionFromEuler([0.3, -0.2, 0.1])
    assert np.allclose(rotvec_between(q2, q2), 0, atol=1e-12)


# ---------------------------------------------------------------------- writer and validator
def synthetic(n, task="move the block to C", **meta):
    frames = [frame(k) for k in range(n)]
    frames[-1]["next.done"] = True
    for k, f in enumerate(frames):
        f["observation.state"] = np.full(18, k, np.float32)
    return Episode(frames, [{"t": 0}, {"s": 10}], task, {"seed": 1, **meta})


def test_writer_round_trip_and_validate(tmp_path):
    w = LeRobotWriter(tmp_path / "ds")
    assert w.add(synthetic(30)) == 0 and w.add(synthetic(12, task="other")) == 1
    root = w.close()
    assert validate(root) == {"episodes": 2, "frames": 42, "tasks": 2}
    info = json.loads((root / "meta" / "info.json").read_text())
    assert info["codebase_version"] == "v2.1" and info["fps"] == 24 and info["total_videos"] == 4
    ep1 = read_episode(root, 1)
    assert ep1["index"][0] == 30 and list(ep1["frame_index"]) == list(range(12))
    assert np.array_equal(ep1["observation.state"][:, 0], np.arange(12, dtype=np.float32))
    assert read_jsonl(root / "meta" / "episodes.jsonl")[0]["seed"] == 1
    assert load_log(root / "replay" / "chunk-000" / "episode_000000.jsonl.gz") == [{"t": 0}, {"s": 10}]
    with pytest.raises(FileExistsError):
        LeRobotWriter(root)


def test_episode_rows_share_one_set_of_fields(tmp_path):
    """Regression (F14): expert and takeover episodes wrote different fields to episodes.jsonl, and LeRobot's
    v2.1 -> v3.0 converter (one Arrow table) failed with KeyError 'destination'. Every row now has the same flat
    fields; the rest is one JSON string."""
    from pickplace_abcd.data.writer import EPISODE_KEYS

    w = LeRobotWriter(tmp_path / "ds")
    w.add(synthetic(10, destination="STATION_C", outcome="success", interventions=0))
    w.add(synthetic(10, attempts=[{"outcome": "perception"}], operator=[{"ticks": 48, "stopped": None}],
                    outcome="success", interventions=1))
    root = w.close()
    validate(root)
    rows = read_jsonl(root / "meta" / "episodes.jsonl")
    assert [tuple(r) for r in rows] == [EPISODE_KEYS, EPISODE_KEYS]
    assert json.loads(rows[0]["details"]) == {"destination": "STATION_C"}
    assert json.loads(rows[1]["details"])["operator"] == [{"ticks": 48, "stopped": None}]
    assert rows[0]["instruction"] is None and rows[1]["interventions"] == 1
    rows[1]["extra"] = 1                                  # a hand-edited row with another field is refused
    (root / "meta" / "episodes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    with pytest.raises(schema.SchemaError, match="fields differ"):
        validate(root)


def test_episode_metadata_with_a_wrong_type_or_nan_is_refused(tmp_path):
    w = LeRobotWriter(tmp_path / "ds")
    with pytest.raises(schema.SchemaError, match="seed"):
        w.add(synthetic(5, seed="1"))
    with pytest.raises(ValueError):
        w.add(synthetic(5, margin=float("inf")))


def test_validate_finds_a_missing_video_and_a_wrong_length(tmp_path):
    w = LeRobotWriter(tmp_path / "ds")
    w.add(synthetic(20))
    root = w.close()
    (root / "videos" / "chunk-000" / "observation.images.wrist" / "episode_000000.mp4").unlink()
    with pytest.raises(schema.SchemaError, match="missing"):
        validate(root)
    shutil.rmtree(root)
    w = LeRobotWriter(root)
    w.add(synthetic(20))
    w.close()
    eps = read_jsonl(root / "meta" / "episodes.jsonl")
    eps[0]["length"] = 21
    (root / "meta" / "episodes.jsonl").write_text(json.dumps(eps[0]) + "\n")
    with pytest.raises(schema.SchemaError):
        validate(root)


def test_the_writer_refuses_an_episode_that_breaks_the_schema(tmp_path):
    ep = synthetic(5)
    ep.frames[2]["failure_stage"] = 42
    with pytest.raises(schema.SchemaError):
        LeRobotWriter(tmp_path / "ds").add(ep)


# ---------------------------------------------------------------------- command tap and replay
def panda(client):
    p.setAdditionalSearchPath(pybullet_data.getDataPath(), physicsClientId=client)
    p.setGravity(0, 0, -9.81, physicsClientId=client)
    p.loadURDF("plane.urdf", physicsClientId=client)
    return p.loadURDF("franka_panda/panda.urdf", useFixedBase=True, physicsClientId=client)


def drive(client, robot, rng, ticks=60):
    for _ in range(ticks):
        q = rng.uniform(-0.5, 0.5, 7)
        p.setJointMotorControlArray(robot, list(range(7)), p.POSITION_CONTROL, targetPositions=q.tolist(),
                                    forces=[87.0] * 7, physicsClientId=client)
        p.setJointMotorControl2(robot, 9, p.POSITION_CONTROL, targetPosition=float(rng.uniform(0, 0.04)),
                                force=20.0, physicsClientId=client)
        for _ in range(10):
            p.stepSimulation(physicsClientId=client)


def joint_state(client, robot):
    return np.array([p.getJointState(robot, j, physicsClientId=client)[:2] for j in range(11)])


def test_a_replayed_log_is_bit_identical(tmp_path):
    a = p.connect(p.DIRECT)
    ticks = []
    try:
        robot = panda(a)
        with CommandTap(a, on_tick=lambda: ticks.append(1)) as tap:
            drive(a, robot, np.random.default_rng(0))
        final = joint_state(a, robot)
        assert len(ticks) == 60 and tap.steps == 600
        save_log(tap.log, tmp_path / "log.jsonl.gz")
    finally:
        p.disconnect(a)
    b = p.connect(p.DIRECT)
    try:
        robot = panda(b)
        replay(load_log(tmp_path / "log.jsonl.gz"), b)
        assert np.array_equal(joint_state(b, robot), final)
    finally:
        p.disconnect(b)


def test_the_tap_passes_calls_through_and_restores_pybullet():
    orig = p.stepSimulation
    c = p.connect(p.DIRECT)
    try:
        robot = panda(c)
        with CommandTap(c):
            with pytest.raises(TapError, match="already open"):
                CommandTap(c).__enter__()
            assert p.stepSimulation is not orig
        assert p.stepSimulation is orig
        with pytest.raises(ZeroDivisionError):
            with CommandTap(c):
                1 / 0
        assert p.stepSimulation is orig
        joint_state(c, robot)
    finally:
        p.disconnect(c)


def test_other_clients_are_not_recorded():
    a, b = p.connect(p.DIRECT), p.connect(p.DIRECT)
    try:
        panda(a)
        rb = panda(b)
        with CommandTap(a) as tap:
            drive(b, rb, np.random.default_rng(1), ticks=3)
        assert tap.log == [] and tap.steps == 0
    finally:
        p.disconnect(a)
        p.disconnect(b)


def test_replay_refuses_an_unknown_entry():
    c = p.connect(p.DIRECT)
    try:
        with pytest.raises(TapError):
            replay([{"c": "resetSimulation", "a": [], "k": {}}], c)
        with pytest.raises(TapError):
            replay([{"x": 1}], c)
    finally:
        p.disconnect(c)


def edit_world(client, robot, rng):
    """A goal-marker swap (visual-only body removed and re-created) in the middle of a drive with contacts."""
    vis = p.createVisualShape(p.GEOM_CYLINDER, radius=0.03, length=0.001, physicsClientId=client)
    marker = p.createMultiBody(baseMass=0, baseCollisionShapeIndex=-1, baseVisualShapeIndex=vis,
                               basePosition=[0.4, 0.2, 0.0005], physicsClientId=client)
    drive(client, robot, rng, ticks=20)
    p.removeBody(marker, physicsClientId=client)
    vis = p.createVisualShape(p.GEOM_CYLINDER, radius=0.03, length=0.001, physicsClientId=client)
    p.createMultiBody(baseMass=0, baseCollisionShapeIndex=-1, baseVisualShapeIndex=vis,
                      basePosition=[0.5, -0.1, 0.0005], physicsClientId=client)
    p.changeDynamics(robot, 9, lateralFriction=1.2, physicsClientId=client)
    drive(client, robot, rng, ticks=20)


def test_world_edits_are_logged_and_replayed_with_their_ids(tmp_path):
    """Regression (F13, record gate seed 89379): replacing the visual-only goal marker was not logged, and the
    replay drifted from the first contact-rich step. Body edits are now part of the log; returned ids are checked."""
    a = p.connect(p.DIRECT)
    try:
        robot = panda(a)
        with CommandTap(a) as tap:
            edit_world(a, robot, np.random.default_rng(2))
        final = joint_state(a, robot)
        names = [e["c"] for e in tap.log if "c" in e]
        assert {"createVisualShape", "createMultiBody", "removeBody", "changeDynamics"} <= set(names)
        assert all("r" in e for e in tap.log if e.get("c") in ("createVisualShape", "createMultiBody"))
        assert tap.unlogged == []
    finally:
        p.disconnect(a)
    b = p.connect(p.DIRECT)
    try:
        robot = panda(b)
        replay(tap.log, b)
        assert np.array_equal(joint_state(b, robot), final)
    finally:
        p.disconnect(b)
    c = p.connect(p.DIRECT)                     # a different start (one more body): the ids differ -> refused
    try:
        robot = panda(c)
        p.loadURDF("cube_small.urdf", [1, 1, 0.1], physicsClientId=c)
        with pytest.raises(TapError, match="returned"):
            replay(tap.log, c)
    finally:
        p.disconnect(c)


def test_a_call_that_cannot_be_replayed_is_caught():
    c = p.connect(p.DIRECT)
    try:
        panda(c)
        with CommandTap(c) as tap:
            p.setRealTimeSimulation(0, physicsClientId=c)
            p.getNumBodies(physicsClientId=c)                    # reads are fine
        assert tap.unlogged == ["setRealTimeSimulation"]
    finally:
        p.disconnect(c)


# ---------------------------------------------------------------------- the recorder on the real scene
@pytest.fixture(scope="module")
def station_env():
    from pickplace.config import load_config

    from pickplace_abcd.env import StationPickPlaceEnv

    env = StationPickPlaceEnv(load_config(), station="STATION_A")
    env.reset(seed=34100)
    yield env
    env.close()


def test_recorder_frames_actions_and_intervention_labels(station_env):
    env = station_env
    env.reset(seed=34101)
    world = env.scene.world
    rec = Recorder(world)
    ctl = env.controller
    rec.begin("test task")
    start = ctl.ee_position()
    for k in range(80):
        if k == 60:
            rec.set_intervention(True, "grasp")
        if k == 70:
            rec.set_intervention(False)
        ctl.command_pose(start + np.array([0.0, 0.0, -0.001 * k]))
        world.step(world.cfg.sim.control_substeps)
    ep = rec.end({"seed": 34101})
    assert len(ep) == 81                              # frame 0 + one per control tick
    iv = np.array([f["is_intervention"] for f in ep.frames])
    pre = np.array([f["is_pre_roll"] for f in ep.frames])
    stage = np.array([f["failure_stage"] for f in ep.frames])
    first = int(np.argmax(iv))
    assert iv.sum() == 10 and np.all(stage[iv] == schema.stage_index("grasp")) and np.all(stage[~iv] == 0)
    assert pre.sum() == 48 and np.all(pre[first - 48:first]) and not pre[first:].any()    # 2 s at 24 Hz
    assert ep.meta["interventions"] == 1 and len(ep.meta["final_state_sha256"]) == 64
    assert ep.frames[-1]["next.done"] and not any(f["next.done"] for f in ep.frames[:-1])
    z = np.array([f["observation.state"][10] for f in ep.frames])
    dz = np.array([f["action"][2] for f in ep.frames])
    assert np.allclose(dz[:-1], np.diff(z), atol=1e-6)          # the action is the motion to the next frame
    for f in ep.frames:
        schema.check_frame(f)
    with pytest.raises(RuntimeError):
        rec.end()


def test_a_recorded_command_matches_an_unrecorded_one_and_replays_exactly(tmp_path):
    """The recorder gate in miniature: one real command (camera mode, release switches on)."""
    from pickplace_abcd.data.runs import make_rig, replay_episode, run_plain, run_recorded

    rig = make_rig()
    try:
        text = "move the block from A to C"
        res0, digest = run_plain(rig, 34102, "STATION_A", text)
        res1, ep = run_recorded(rig, 34102, "STATION_A", text)
        assert res0.outcome == res1.outcome == "success"
        assert ep.meta["final_state_sha256"] == digest
        w = LeRobotWriter(tmp_path / "ds")
        w.add(ep)
        root = w.close()
        assert validate(root)["episodes"] == 1
        out = replay_episode(root, 0, rig)
        assert out["ok"], out
    finally:
        rig.close()


def test_the_recorder_refuses_an_episode_it_cannot_replay(station_env):
    world = station_env.scene.world
    rec = Recorder(world, cameras=False)
    rec.begin("x")
    p.setRealTimeSimulation(0, physicsClientId=world.client)
    with pytest.raises(TapError, match="cannot be replayed"):
        rec.end()
    rec.begin("y")                              # the recorder is usable again
    assert len(rec.end().frames) == 1


def test_the_marker_swap_seed_replays_exactly():
    """Regression (F13): the record gate's failing command, B -> A on seed 89379, now replays bit for bit."""
    from pickplace_abcd.data.runs import make_rig
    from pickplace_abcd.data.recorder import observe_state, state_digest

    rig = make_rig(cameras=False)
    try:
        rig.executor.new_session(89379, "STATION_B")
        rig.recorder.begin("move the cube to the front-left station")
        res = rig.executor.command("move the cube to the front-left station", 89379)
        ep = rig.recorder.end()
        assert res.outcome == "success" and len(ep) > 220
        assert any(e.get("c") == "removeBody" for e in ep.log)
        rig.executor.new_session(89379, "STATION_B")
        world = rig.env.scene.world
        bad = []
        replay(ep.log, world.client,
               lambda k: bad.append(k) if not np.array_equal(observe_state(world), ep.frames[k]["observation.state"]) else None)
        assert bad == [] and state_digest(world) == ep.meta["final_state_sha256"]
    finally:
        rig.close()
