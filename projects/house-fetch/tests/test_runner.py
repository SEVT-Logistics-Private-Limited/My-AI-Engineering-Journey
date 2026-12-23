"""A gate in parts on several machines says the same as in one piece."""

import json
import sys
from argparse import Namespace

import pytest

from house_fetch import runner
from house_fetch.gates import Condition, Result


def fake(seed):
    return Result(seed != 213, seed, "" if seed != 213 else "plan", "" if seed != 213 else "for the test", {"s": float(seed % 7)})


def build(first):
    return [Condition("one at a time", fake, range(first, first + 11)), Condition("six at a time", fake, range(first + 50, first + 54), 6)]


def gate(tmp_path, monkeypatch, part, first=100):
    out = tmp_path / f"{part[0]}.json"
    monkeypatch.setattr(sys, "argv", ["scripts/x.py", "--part", part, "--out", "gate.json"])
    code = runner.gate("gate X", build, {"first": first}, Namespace(workers=1, only="", part=part, out=out, stop=False), True)
    return code, json.loads(out.read_text())


def test_the_parts_add_up_to_the_whole_gate(tmp_path, monkeypatch, capsys):
    code, whole = gate(tmp_path, monkeypatch, "1/1")
    assert code == 0 and "PASSED: 35 runs, 0 failures" in capsys.readouterr().out
    parts = [gate(tmp_path, monkeypatch, f"{i}/3")[1] for i in (1, 2, 3)]
    assert "passed, part 3 of 3" in capsys.readouterr().out                     # a part never claims to be the gate
    d = runner.merge(parts)
    assert d["whole"] and d["parts"] == 3 and "--part" not in d["command"]
    for a, b in zip(d["conditions"], whole["conditions"], strict=True):
        assert (a["name"], a["seeds"], a["runs"], a["failures"]) == (b["name"], b["seeds"], b["runs"], [])
        assert a["runs"] == a["of"] and a["numbers"]["s"] == pytest.approx(b["numbers"]["s"], abs=0.002)

    with pytest.raises(ValueError, match="missing"):
        runner.merge(parts[:2])
    with pytest.raises(ValueError, match="doubled"):
        runner.merge([parts[0], parts[0], parts[2]])
    with pytest.raises(ValueError, match="same commit"):
        runner.merge([{**parts[0], "commit": "another"}, *parts[1:]])
    short = json.loads(json.dumps(parts))
    short[1]["conditions"][0]["runs"] -= 1
    with pytest.raises(ValueError, match="10 of 11 runs"):
        runner.merge(short)


def test_a_failure_in_one_part_fails_the_gate(tmp_path, monkeypatch):
    results = [gate(tmp_path, monkeypatch, f"{i}/2", first=205) for i in (1, 2)]
    assert sorted(code for code, _ in results) == [0, 1]
    failures = [f for c in runner.merge([d for _, d in results])["conditions"] for f in c["failures"]]
    assert [(f["seed"], f["label"]) for f in failures] == [(213, "plan")]
