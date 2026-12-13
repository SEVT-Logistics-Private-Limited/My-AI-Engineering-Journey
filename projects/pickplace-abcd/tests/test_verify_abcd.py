"""Phase 8's mixed run: what each seed asks for, and how a command is judged (no simulation)."""

import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import verify_abcd as v

from pickplace_abcd.planning import rules
from pickplace_abcd.planning.spec import STATIONS

SEEDS = range(90000, 93000)


@pytest.mark.parametrize("at", STATIONS)
def test_every_command_reads_as_drawn(at):
    for s in SEEDS:
        text, expect = v.draw_command(s, at, STATIONS)
        if expect["kind"] == "move":
            assert expect["to"] != at
            assert rules.parse_instruction(text).destination == expect["to"], text
        elif expect["phase"] == "parse":
            with pytest.raises(rules.Refused) as exc:
                rules.parse_instruction(text)
            assert exc.value.code == expect["error_code"], text
        elif expect["kind"] == "wrong from":
            parsed = rules.parse_instruction(text)
            assert parsed.source not in (None, at) and parsed.destination != at, text
        else:                                   # already there: the planner refuses it
            assert rules.parse_instruction(text).destination == at


def test_the_draw_is_seeded_and_mixed():
    assert v.draw_command(90123, "STATION_A", STATIONS) == v.draw_command(90123, "STATION_A", STATIONS)
    kinds = Counter(v.draw_command(s, "STATION_C", STATIONS)[1]["kind"] for s in SEEDS)
    assert 0.15 < 1 - kinds["move"] / len(SEEDS) < 0.25
    assert set(kinds) == {"move", *v.REFUSALS}


def _rec(**kw):
    base = {"outcome": "success", "phase": "done", "reason": "", "answer_source": "planner", "answer_detail": "",
            "found_at": "STATION_A", "error_code": None, "moved": True}
    return base | kw


def test_judge():
    move = {"kind": "move", "to": "STATION_C"}
    assert v.judge(_rec(), move, "STATION_A", 0.1) is None
    assert "fallback" in v.judge(_rec(answer_source="fallback"), move, "STATION_A", 0.1)
    assert "found at" in v.judge(_rec(found_at="STATION_B"), move, "STATION_A", 0.1)
    assert "grasp" in v.judge(_rec(outcome="grasp", phase="pick"), move, "STATION_A", 0.1)

    refuse = {"kind": "already there", "phase": "plan", "error_code": "PLAN_NOT_POSSIBLE"}
    stop = _rec(outcome="plan", phase="plan", error_code="PLAN_NOT_POSSIBLE", moved=False)
    assert v.judge(stop, refuse, "STATION_A", 0.0) is None
    assert "moved" in v.judge(stop, refuse, "STATION_A", 1e-3)
    assert "moved" in v.judge(stop | {"moved": True}, refuse, "STATION_A", 0.0)
    assert "expected PLAN_NOT_POSSIBLE" in v.judge(stop | {"error_code": "INVALID_STATION"}, refuse, "STATION_A", 0)
    assert "refusal" in v.judge(_rec(), refuse, "STATION_A", 0.0)        # moved instead of refusing


def test_only_the_mixed_run_takes_seeds_from_90000():
    from chain_gate import parse_seeds

    assert parse_seeds("90000-90002", allow_mixed=True) == [90000, 90001, 90002]
    assert parse_seeds("17200-17201", allow_mixed=True) == [17200, 17201]
    for spec in ("90000-90002", "89999-90000"):
        with pytest.raises(ValueError):
            parse_seeds(spec)
    with pytest.raises(ValueError):
        parse_seeds("89999-90000", allow_mixed=True)          # one range only
