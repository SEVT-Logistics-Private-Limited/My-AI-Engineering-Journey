"""scripts/verify_release.py: the 300-in-a-row release matrix must count every run and never pass a failure."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("verify_release", PROJECT / "scripts" / "verify_release.py")
vr = importlib.util.module_from_spec(_spec)
sys.modules["verify_release"] = vr      # dataclasses look their module up
_spec.loader.exec_module(vr)

HYBRID = next(c for c in vr.CONDITIONS if c.name == "hybrid-camera")
PICK = next(c for c in vr.CONDITIONS if c.name == "pick-camera")


def _fake(monkeypatch, stdout, returncode=0, calls=None):
    def run(cmd):
        if calls is not None:
            calls.append(cmd)
        return subprocess.CompletedProcess(cmd, returncode, stdout, "boom")
    monkeypatch.setattr(vr, "_run", run)


def test_every_condition_runs_with_the_release_switches():
    names = [c.name for c in vr.CONDITIONS]
    assert len(names) == len(set(names))
    assert vr.RELEASE == ["--align-wrist", "--pick-recovery", "--place-recovery", "--occlusion-check", "expected_blob"]
    assert any(c.instructions for c in vr.CONDITIONS)


def test_a_shard_counts_successes_and_labels_failures_with_their_seed_and_stage(monkeypatch):
    calls = []
    _fake(monkeypatch, "episode   0: success   goal_err= 1 mm\nepisode   1: toppled   goal_err= 9 mm\n"
                       "episode   2: pick_failed  goal_err= 99 mm\nsummary line\n", calls=calls)
    res = vr._shard(HYBRID, 30100, 3)
    assert (res.n, res.ok, res.error) == (3, 1, "")
    assert res.failures == [(30101, "toppled", "place"), (30102, "pick_failed", "grasp")]
    assert calls[0][-9:] == ["--align-wrist", "--pick-recovery", "--place-recovery", "--occlusion-check", "expected_blob",
                             "--episodes", "3", "--seed", "30100"]


def test_episodes_a_supervisor_stepped_in_on_are_counted_whatever_their_outcome(monkeypatch):
    _fake(monkeypatch, "  pick recovered from: missed\nepisode   0: success\nepisode   1: success\n"
                       "  episode   2 placed again after: missed the goal by 4.0 cm\nepisode   2: missed_goal\n"
                       "  episode   3 place guard kept the gripper closed 2 steps (hand too high)\nepisode   3: success\n")
    res = vr._shard(HYBRID, 30000, 4)
    assert res.recovered == [30000, 30002, 30003] and res.ok == 3
    assert "recovered 3: 30000 30002 30003" in vr._row(res)


def test_a_lift_episode_that_failed_is_a_grasp_failure(monkeypatch):
    _fake(monkeypatch, "episode   0: fail     steps=100 lift=0.000 m\n")
    assert vr._shard(PICK, 30000, 1).failures == [(30000, "fail", "grasp")]


def test_a_crashed_or_short_shard_is_an_error_not_a_pass(monkeypatch):
    _fake(monkeypatch, "episode   0: success\n", returncode=1)
    res = vr._shard(HYBRID, 30000, 3)
    assert res.n == 1 and "1/3 episodes" in res.error


def test_an_unknown_outcome_is_refused(monkeypatch):
    _fake(monkeypatch, "episode   0: exploded\n")
    with pytest.raises(KeyError):
        vr._shard(HYBRID, 30000, 1)


def test_instructions_results_come_from_the_json(monkeypatch, tmp_path):
    def run(cmd):
        out = Path(cmd[cmd.index("--out") + 1])
        out.write_text(json.dumps({"n": 2, "ok": 1, "rows": [{"id": 0, "ok": True, "cause": None},
                                                              {"id": 1, "ok": False, "cause": "grasp",
                                                               "message": "I couldn't pick up the red block."}]}))
        assert "--grasp-recovery" in cmd and "expected_blob" in cmd
        return subprocess.CompletedProcess(cmd, 1, "", "")
    monkeypatch.setattr(vr, "_run", run)
    res = vr._instructions(2, 1, 60000)
    assert (res.n, res.ok, res.failures) == (2, 1, [(1, repr("I couldn't pick up the red block."), "grasp")])


def test_shards_cover_every_seed_exactly_once(monkeypatch):
    seen = []

    def shard(cond, seed, episodes):
        seen.extend(range(seed, seed + episodes))
        return vr.Result(cond.name, n=episodes, ok=episodes)
    monkeypatch.setattr(vr, "_shard", shard)
    with vr.ThreadPoolExecutor(4) as pool:
        res = vr.verify(HYBRID, 301, 30000, 4, pool)
    assert sorted(seen) == list(range(30000, 30301)) and res.n == res.ok == 301
