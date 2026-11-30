import dataclasses
import multiprocessing as mp
import queue
import time

import numpy as np
import pytest

from pickplace.remote.protocol import ControlsMsg, EventMsg
import cv2

from pickplace.remote.worker import TickMetrics, WorkerHandle, encode_jpeg, frame_interval, put_latest, shrink
from pickplace.teleop import VISUAL_LINKS


def test_put_latest_never_grows():
    q = mp.get_context("spawn").Queue(1)
    try:
        for i in range(50):
            put_latest(q, i)
        time.sleep(0.05)
        assert q.get(timeout=1) == 49
        with pytest.raises(queue.Empty):
            q.get_nowait()
    finally:
        q.close()


def test_frame_interval_follows_stream_fps(cfg):
    for fps, every in ((24, 1), (12, 2), (8, 3)):
        c = dataclasses.replace(cfg, remote=dataclasses.replace(cfg.remote, stream_fps=fps))
        assert frame_interval(c) == every


def test_shrink_keeps_the_aspect_and_stops_at_the_minimum():
    sizes = [(480, 360)]
    while (smaller := shrink(sizes[-1])) is not None:
        sizes.append(smaller)
    assert sizes == [(480, 360), (408, 306), (344, 258), (296, 222), (248, 186)]
    assert all(w % 8 == 0 and abs(w / h - 4 / 3) < 0.01 for w, h in sizes)


def test_jpeg_encoding_produces_a_jpeg():
    jpg = encode_jpeg(np.full((24, 32, 3), 128, np.uint8), 70)
    assert jpg[:2] == b"\xff\xd8" and jpg[-2:] == b"\xff\xd9"


def test_metrics_summary_resets():
    m = TickMetrics(step_ms=[1.0, 2.0, 3.0], ticks=10, late=1, frames=5)
    s = m.summary(seconds=1.0)
    assert s["fps"] == 5.0 and s["late_pct"] == 10.0 and s["step_ms"]["p50"] == 2.0
    assert m.ticks == 0 and m.step_ms == []


def _drain(q):
    items = []
    while True:
        try:
            items.append(q.get(timeout=0.01))
        except queue.Empty:
            return items


def _people_drive(cfg):
    """The streaming mechanics, without the AI's episodes (and their resets) starting by themselves."""
    return dataclasses.replace(cfg, autopilot=dataclasses.replace(cfg.autopilot, on_start=False))


def test_worker_streams_frames_takes_input_and_stops_cleanly(cfg):
    # A small frame keeps this a test of the mechanics, not of the CI runner's CPU.
    c = _people_drive(dataclasses.replace(cfg, remote=dataclasses.replace(cfg.remote, frame_size=[96, 72],
                                                                         stream_fps=12)))
    w = WorkerHandle("place", c, seed=0)
    w.start()
    try:
        deadline = time.monotonic() + 30
        events = []
        while not any(e[0] == "ready" for e in events) and time.monotonic() < deadline:
            events += _drain(w.events)
            time.sleep(0.05)
        assert any(e[0] == "ready" for e in events), events
        w.send("input", EventMsg(type="event", seq=1, name="toggle_gripper"))
        frames, states, t_end = [], [], time.monotonic() + 2.5
        while time.monotonic() < t_end:
            w.send("input", ControlsMsg(type="controls", seq=2 + len(states), held=("up",)))
            frames += _drain(w.frames)
            states += _drain(w.states)
            time.sleep(0.05)
        assert len(frames) >= 0.5 * 12 * 2.5, len(frames)               # ~12 fps, generous for slow runners
        seqs = [f[0] for f in frames]
        assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)     # newest only, never repeated
        assert frames[-1][2][:2] == b"\xff\xd8" and frames[-1][1] >= 2  # JPEG, tagged with the input seq
        assert states[-1]["gripper"] == "closed" and states[-1]["step"] > 20
        assert not states[-1]["deadman"]
    finally:
        w.stop()
    assert w.process.exitcode == 0


def test_worker_reports_a_crash(cfg):
    w = WorkerHandle("juggle", cfg)                       # unknown task: make_sim raises inside the worker
    w.start()
    try:
        w.process.join(30)
        assert w.process.exitcode not in (0, None)
        kinds = [e[0] for e in _drain(w.events)]
        assert "error" in kinds
    finally:
        w.stop()


def _wait_event(w, kind, timeout):
    deadline, seen = time.monotonic() + timeout, []
    while time.monotonic() < deadline:
        seen += _drain(w.events)
        found = [e for e in seen if e[0] == kind]
        if found:
            return found[0][1], seen
        time.sleep(0.05)
    raise AssertionError(f"no {kind!r} event: {seen}")


def test_worker_shrinks_slow_frames_and_renders_only_for_watchers(cfg):
    # 640x480 at 24 fps is far over the render budget (29 ms) for any CPU renderer: frames must shrink.
    c = _people_drive(dataclasses.replace(cfg, remote=dataclasses.replace(cfg.remote, frame_size=[640, 480],
                                                                         stream_fps=24)))
    w = WorkerHandle("place", c, seed=0)
    w.start()
    try:
        ready, _ = _wait_event(w, "ready", 30)
        assert ready["renderer"] in ("tiny", "egl") and ready["frame_size"] == [640, 480]
        change, _ = _wait_event(w, "frame_size", 30)
        assert change["from"] == [640, 480] and change["to"] == [544, 408] and change["render_ms"] > change["budget_ms"]
        time.sleep(0.3)
        _drain(w.frames)
        deadline, frames = time.monotonic() + 5, []
        while not frames and time.monotonic() < deadline:
            time.sleep(0.05)
            frames = _drain(w.frames)
        assert cv2.imdecode(np.frombuffer(frames[-1][2], np.uint8), cv2.IMREAD_COLOR).shape[1] < 640
        w.send("watchers", 0)                              # nobody connected: no rendering
        time.sleep(0.5)
        _drain(w.frames)
        _drain(w.states)
        time.sleep(1.0)
        assert _drain(w.frames) == [] and _drain(w.states) != []      # physics and state go on
        w.send("watchers", 1)
        deadline = time.monotonic() + 5                    # someone again: frames resume
        while not _drain(w.frames):
            assert time.monotonic() < deadline, "rendering did not resume"
            time.sleep(0.05)
    finally:
        w.stop()


def test_worker_sends_poses_to_a_3d_view_and_renders_only_for_video(cfg):
    c = _people_drive(dataclasses.replace(cfg, remote=dataclasses.replace(cfg.remote, frame_size=[96, 72],
                                                                         stream_fps=12)))
    w = WorkerHandle("place", c, seed=0)
    w.start()
    try:
        _wait_event(w, "ready", 30)
        w.send("watchers", {"video": 0, "3d": 1})          # everyone draws the scene themselves
        time.sleep(0.5)
        _drain(w.frames)
        time.sleep(1.0)
        assert _drain(w.frames) == []                       # no rendering for a 3D view
        state = _drain(w.states)[-1]
        assert len(state["links"]) == len(VISUAL_LINKS) and all(len(pose) == 7 for pose in state["links"])
        assert len(state["cube_pose"]) == 7 and state["tick"] > 20 and state["input_seq"] == 0
        w.send("watchers", {"video": 1, "3d": 1})           # someone on the video stream: frames resume
        deadline = time.monotonic() + 5
        while not _drain(w.frames):
            assert time.monotonic() < deadline, "rendering did not resume"
            time.sleep(0.05)
        w.send("watchers", {"video": 1, "3d": 0})           # nobody in 3D: no poses
        time.sleep(0.5)
        _drain(w.states)
        time.sleep(0.2)
        assert "links" not in _drain(w.states)[-1]
    finally:
        w.stop()
    assert w.process.exitcode == 0


def test_worker_ai_drives_and_streams_what_its_camera_sees(cfg):
    from pickplace.remote.protocol import ControlsMsg

    w = WorkerHandle("place", cfg, seed=0)
    w.start()
    try:
        ready, _ = _wait_event(w, "ready", 30)
        assert ready["autopilot"] and ready["ai_driving"]
        w.send("watchers", {"video": 0, "3d": 1, "camera": 1})
        deadline, cams, states = time.monotonic() + 10, [], []
        while len(cams) < 4 and time.monotonic() < deadline:
            cams += _drain(w.cameras)
            states += _drain(w.states)
            time.sleep(0.02)
        assert len(cams) >= 4, "no camera frames while the AI drives"
        seq, overlay, jpeg = cams[-1]
        assert [c[0] for c in cams] == sorted({c[0] for c in cams})          # newest only, never repeated
        image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        assert image.shape == (cfg.camera.height, cfg.camera.width, 3) and overlay["size"] == [320, 240]
        assert overlay["cube"] in ("seen", "in_hand", "hidden") and len(overlay["estimate"]) == 3
        assert states and states[-1]["driver"] == "ai" and states[-1]["ai"]["time_scale"] == cfg.autopilot.time_scale
        w.send("input", ControlsMsg(type="controls", seq=1, held=("up",)))  # a person takes the wheel
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            fresh = _drain(w.states)
            if fresh and fresh[-1]["driver"] == "human":
                break
            time.sleep(0.02)
        else:
            raise AssertionError("the move did not take over")
        time.sleep(0.3)
        _drain(w.cameras)
        time.sleep(0.5)
        assert _drain(w.cameras) == []                                       # the camera inset is the AI's
    finally:
        w.stop()
    assert w.process.exitcode == 0


def test_worker_runs_without_the_ai_when_its_policies_are_missing(cfg, tmp_path):
    c = dataclasses.replace(cfg, autopilot=dataclasses.replace(cfg.autopilot, pick_policy=str(tmp_path / "gone.npz")))
    w = WorkerHandle("place", c, seed=0)
    w.start()
    try:
        ready, seen = _wait_event(w, "ready", 30)
        assert not ready["autopilot"] and not ready["ai_driving"]
        assert any(e[0] == "autopilot_unavailable" and "gone.npz" in e[1] for e in seen)
        deadline = time.monotonic() + 5
        while not (states := _drain(w.states)) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert states and states[-1]["driver"] == "human" and states[-1]["ai"] is None
    finally:
        w.stop()
