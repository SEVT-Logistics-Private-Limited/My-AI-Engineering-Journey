import dataclasses
import multiprocessing as mp
import queue
import time

import numpy as np
import pytest

from pickplace.remote.protocol import ControlsMsg, EventMsg
from pickplace.remote.worker import TickMetrics, WorkerHandle, encode_jpeg, frame_interval, put_latest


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


def test_worker_streams_frames_takes_input_and_stops_cleanly(cfg):
    # A small frame keeps this a test of the mechanics, not of the CI runner's CPU.
    c = dataclasses.replace(cfg, remote=dataclasses.replace(cfg.remote, frame_size=[96, 72], stream_fps=12))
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
