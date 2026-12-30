"""R9: the recorder, its dataset, the exact replay and taking over after a safe stop."""

import gc
import json

import numpy as np
import pytest

from house_fetch.arm import TUCK
from house_fetch.camera import Camera
from house_fetch.data import checks, pictures, schema
from house_fetch.data.dataset import EPISODE_KEYS, Writer, read_rows, validate
from house_fetch.data.recorder import Recorder, replay, step_of

pytest.importorskip("pyarrow")
INFO = {"seed": 1, "stage": 1, "source": "test", "outcome": "success", "label": ""}


@pytest.mark.timeout(120)
@pytest.mark.parametrize("seed", [14000, 14001, 14002])                   # stages 3, 1, 2
def test_recording_changes_nothing_and_replays_exactly(seed):
    r = checks.recorded(seed)
    assert r.ok, r


@pytest.mark.timeout(180)
@pytest.mark.parametrize("fault", list(checks.FAULTS))
def test_a_person_takes_over_after_a_safe_stop(fault):
    r = checks.takeover(14100, fault=fault)
    assert r.ok, r


@pytest.mark.timeout(180)
@pytest.mark.parametrize("seed,fault", [(40401, "slips away"), (40453, "covered lens"), (42003, "slips away"),
                                        (42045, "pulled out"), (45094, "pulled out"), (48206, "slips away"),
                                        (49811, "pulled out"), (40060, "pulled out"), (43143, "covered lens"), (143285, "covered lens"),
                                        (565265, "covered lens"), (21505, "covered lens"), (32224, "covered lens")])
def test_takeovers_that_once_failed(seed, fault):               # H29, H30, H31, H31, H34, H35, H38, H43, H44, H48, H61, H61, H61
    r = checks.takeover(seed, fault=fault)
    assert r.ok, r


@pytest.fixture
def short(kit):
    """Two seconds: drive a little, turn, close the fingers."""
    rec, r = Recorder(kit), kit.robot
    kit.world.reset(14200, arm=TUCK, start=(2.5, 3.0, 0.7))
    r.reset()
    rec.begin("a short drive")
    for i in range(100):
        r.drive(0.3 if i < 60 else 0.0, 0.0, 0.5)
        r.fingers(float(i > 50))
        r.tick()
    return rec.end(INFO)


def test_frames_follow_the_clock(short):
    assert [step_of(k) for k in (0, 1, 2, 24, 48)] == [0, 3, 5, 50, 100]
    assert len(short) == 49 and len(short.sent) == 100
    assert short.frames["next.done"].tolist() == [False] * 48 + [True]


def test_the_action_says_what_the_robot_did(short):
    f, names = short.frames, schema.ACTION_NAMES
    a, s = f["action"], f["observation.state"]
    assert a.shape[1] == len(names) == 10 and s.shape[1] == len(schema.STATE_NAMES) == 18
    # The base's speed in its own frame, summed up, is the way it went.
    x, y, turn = s[0, -3:]
    for vx, vy, w in a[:-1, 7:]:
        x, y = x + (np.cos(turn) * vx - np.sin(turn) * vy) / 24, y + (np.sin(turn) * vx + np.cos(turn) * vy) / 24
        turn += w / 24
    assert np.allclose((x, y, turn), s[-1, -3:], atol=0.02) and turn > 0.8
    assert a[0, 6] == 0 and a[-1, 6] == 1
    assert np.allclose(s[:, :7], f["action.joint_targets"][:, :7], atol=0.02)
    assert np.allclose(s[:, -3:], f["privileged.state"][:, :3], atol=1e-5)             # stage 1: it knows its place


def test_a_replay_that_differs_is_noticed(kit, short):
    assert replay(kit.world, short) is None
    short.sent[70, 3] += 1e-9
    assert replay(kit.world, short) == next(k for k in range(49) if step_of(k) > 70)
    short.sent[70, 3] -= 1e-9
    short.sent[99, 3] += 1e-9
    assert replay(kit.world, short) == 48


def test_something_else_moving_the_world_is_recorded_too(kit):
    rec, r, w = Recorder(kit), kit.robot, kit.world
    p = w.reset(14201, arm=TUCK)[0]
    r.reset()
    rec.begin("a push")
    for i in range(40):
        if i == 20:
            w.data.qpos[w.block_q[p.block]] += 0.01
        r.tick()
    ep = rec.end(INFO)
    assert list(ep.jumps) == [20] and replay(w, ep) is None
    del ep.jumps[20]
    assert replay(w, ep) == next(k for k in range(len(ep)) if step_of(k) >= 20)


def test_a_dataset_is_checked(tmp_path, short):
    w = Writer(tmp_path)
    assert [w.add(short), w.add(short)] == [0, 1]
    w.close()
    assert validate(tmp_path) == {"episodes": 2, "frames": 98, "tasks": 1}
    rows = read_rows(tmp_path / "meta" / "episodes.jsonl")
    assert all(tuple(r) == EPISODE_KEYS for r in rows) and json.loads(rows[0]["details"])["steps"] == 100
    with pytest.raises(FileExistsError):
        Writer(tmp_path)
    info = json.loads((tmp_path / "meta" / "info.json").read_text())
    (tmp_path / "meta" / "info.json").write_text(json.dumps(info | {"total_frames": 99}))
    with pytest.raises(schema.SchemaError, match="total_frames"):
        validate(tmp_path)


@pytest.mark.parametrize(("column", "change", "why"), [
    ("action", lambda v: v * np.nan, "not finite"), ("action", lambda v: v[:, :9], "expected"),
    ("failure_stage", lambda v: v + 1, "failure_stage"), ("next.done", lambda v: ~v, "next.done"),
    ("is_pre_roll", None, "missing")])
def test_a_wrong_frame_is_refused(tmp_path, short, column, change, why):
    short.frames = {k: change(v) if k == column and change else v for k, v in short.frames.items() if k != column or change}
    with pytest.raises(schema.SchemaError, match=why):
        Writer(tmp_path).add(short)


def test_an_old_camera_never_blinds_another(kit):
    before = kit.floor_camera.take().rgb
    old = Camera(kit.robot)                                         # H17: cleaned up by Python, not closed
    kit.floor_camera.take()
    del old
    gc.collect()
    assert np.array_equal(kit.floor_camera.take().rgb, before)
    cameras = [Camera(kit.robot, "base", (160, 120)) for _ in range(2)]
    assert all(c.take().rgb.any() for c in cameras)
    kit.floor_camera.take()
    for c in cameras:
        c.close()
    assert np.array_equal(kit.floor_camera.take().rgb, before)


def test_labels_are_those_of_the_plan():
    assert schema.FAILURE_STAGES == ("none", "plan", "navigation", "alignment", "perception", "grasp", "carry", "place", "limit")
    with pytest.raises(schema.SchemaError):
        schema.stage_index("turn")


def test_pictures_are_drawn_from_the_replay(tmp_path, kit, short):
    pytest.importorskip("imageio_ffmpeg")
    w = Writer(tmp_path)
    w.add(short)
    w.close()
    assert pictures.add(tmp_path, kit) == 98
    assert validate(tmp_path)["frames"] == 49
    stats = read_rows(tmp_path / "meta" / "episodes_stats.jsonl")[0]["stats"]
    assert set(schema.VIDEO_KEYS) < set(stats) and 0.05 < np.mean(stats[schema.VIDEO_KEYS[1]]["mean"]) < 0.95


