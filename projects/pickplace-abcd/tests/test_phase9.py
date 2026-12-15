"""Phase 9 prep: instruction-only requests (spec v2.1), the rule planner reading them, and the held-out sentences.

No simulator here; the executor's planner-reads mode is tested in ``test_executor.py``."""

from itertools import permutations

import pytest
from starlette.testclient import TestClient

from pickplace_abcd.executor import BLOCK_ID, scene_for
from pickplace_abcd.planning import rules, spec, wordings
from pickplace_abcd.planning.client import PlannerClient
from pickplace_abcd.planning.server import create_app

NAMINGS = {"STATION_A": ("A", "station a", "STATION_A", "the front left corner", "the green zone"),
           "STATION_B": ("B", "station b", "STATION_B", "the back left corner", "the blue zone"),
           "STATION_C": ("C", "station c", "STATION_C", "the back right corner", "the purple zone"),
           "STATION_D": ("D", "station d", "STATION_D", "the front right corner", "the yellow zone")}


def request(text, at="STATION_A", destination=None):
    return rules.build_request(text, scene_for(at), destination, BLOCK_ID)


# ---------------------------------------------------------------------- the contract
def test_an_instruction_only_request_follows_the_amended_schema():
    req = request("move the block to C")
    assert "destination_station" not in req and spec.instruction_only(req)
    spec.check_request(req)
    with pytest.raises(spec.ContractError, match="instruction"):
        spec.check_request({k: v for k, v in req.items() if k != "instruction"})
    with pytest.raises(spec.ContractError):        # the field, when sent, still follows the v2 schema
        spec.check_request(dict(req, destination_station=""))


def test_check_plan_for_an_instruction_only_request_still_checks_the_object():
    req = request("move the block to C")
    plan = rules.plan(req)
    spec.check_plan(plan, req)                     # no destination to compare: any well-formed PLACE
    plan["steps"][0]["object_id"] = plan["steps"][1]["object_id"] = "RED_BLOCK_02"
    with pytest.raises(spec.ContractError, match="request selected"):
        spec.check_plan(plan, req)


# ---------------------------------------------------------------------- the rule planner reads the instruction
@pytest.mark.parametrize("a, b", list(permutations(spec.STATIONS, 2)))
def test_every_pair_and_every_naming(a, b):
    for name in NAMINGS[b]:
        body = rules.plan(request(f"put the block on {name}" if len(name) > 1 else f"move it to {name}", a))
        assert body["steps"][2] == {"action": "PLACE", "station": b}, (name, body)


def test_destination_station_stays_authoritative():
    body = rules.plan(request("move the block to station d", destination="STATION_B"))
    assert body["steps"][2]["station"] == "STATION_B"


@pytest.mark.parametrize("text, at, code", [
    ("move the block from B to D", "STATION_A", "PLAN_NOT_POSSIBLE"),     # "from" is not where the block is
    ("move the block to A", "STATION_A", "PLAN_NOT_POSSIBLE"),            # already there
    ("move it to A and B", "STATION_C", "INVALID_REQUEST"),
    ("move it over there", "STATION_C", "INVALID_REQUEST"),
    ("move it to station e", "STATION_C", "INVALID_STATION"),
    ("move the ball to C", "STATION_A", "UNSUPPORTED_OBJECT"),
])
def test_refusals(text, at, code):
    body = rules.plan(request(text, at))
    assert body["error"]["code"] == code, body


def test_from_the_right_station_is_a_plan():
    body = rules.plan(request("move the block from A to D", "STATION_A"))
    assert body["steps"][2]["station"] == "STATION_D"


def test_the_server_and_client_answer_instruction_only_requests_over_http():
    with PlannerClient("http://planner.test", http=TestClient(create_app())) as client:
        ans = client.plan(request("send the red block to the yellow zone", "STATION_B"))
        assert (ans.source, ans.plan["steps"][2]["station"]) == ("planner", "STATION_D"), ans
        ans = client.plan(request("move the block to station B", "STATION_B"))
        assert (ans.source, ans.error_code) == ("planner", "PLAN_NOT_POSSIBLE"), ans


# ---------------------------------------------------------------------- the held-out sentences
@pytest.fixture(scope="module")
def drawn():
    return wordings.moves("test-key"), wordings.refusals("test-key")


def test_the_set_has_100_different_sentences_per_pair(drawn):
    moves, _ = drawn
    assert len(moves) == 12 * wordings.PER_PAIR
    for a, b in permutations(spec.STATIONS, 2):
        texts = [s.instruction.lower() for s in moves if (s.start, s.expect) == (a, b)]
        assert len(texts) == len(set(texts)) == wordings.PER_PAIR
    assert {s.naming for s in moves} == {"letter", "station", "name", "corner", "colour"}


def test_every_move_reads_as_its_destination_and_every_refusal_as_its_code(drawn):
    moves, refusals = drawn
    for s in moves:
        body = rules.plan(request(s.instruction, s.start))
        assert body.get("steps", [{}, {}, {}])[2].get("station") == s.expect, (s, body)
    assert len(refusals) == len(wordings.REFUSAL_CATEGORIES) * wordings.PER_REFUSAL
    for s in refusals:
        body = rules.plan(request(s.instruction, s.start))
        assert body.get("error", {}).get("code") == s.expect, (s, body)


def test_the_draw_depends_only_on_the_key(drawn):
    moves, refusals = drawn
    assert wordings.digest(wordings.moves("test-key") + wordings.refusals("test-key")) == \
        wordings.digest(moves + refusals)
    assert wordings.digest(wordings.moves("another-key")) != wordings.digest(moves)
    with pytest.raises(ValueError, match="key"):
        wordings.moves("")


def test_excluded_sentences_are_never_drawn(drawn):
    moves, _ = drawn
    banned = [s.instruction for s in moves[::7]]
    again = wordings.moves("test-key", exclude=[t.upper() for t in banned])
    assert not {t.lower() for t in banned} & {s.instruction.lower() for s in again}
    assert len(again) == len(moves)


# ---------------------------------------------------------------------- the gate's own rules
def _gate():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import phase9_gate
    return phase9_gate


def test_the_gate_reads_the_planner_sides_dev_cases_to_exclude(tmp_path):
    f = tmp_path / "dev.jsonl"
    f.write_text('{"request": {"instruction": "move it to C"}}\n{"instruction": "put it on B"}\n\nplain text\n')
    assert _gate().load_exclude(f) == ["move it to C", "put it on B", "plain text"]
    assert _gate().load_exclude(None) == []


@pytest.mark.parametrize("rec, ok", [
    ({"category": "move", "answer_source": "planner", "outcome": "success", "destination": "STATION_C"}, True),
    ({"category": "move", "answer_source": "fallback", "outcome": "success", "destination": "STATION_C"}, False),
    ({"category": "move", "answer_source": "planner", "outcome": "success", "destination": "STATION_D"}, False),
    ({"category": "move", "answer_source": "planner", "outcome": "grasp", "destination": "STATION_C"}, False),
    ({"category": "other_object", "answer_source": "planner", "outcome": "plan", "phase": "plan",
          "error_code": "UNSUPPORTED_OBJECT", "moved": False}, True),
    ({"category": "other_object", "answer_source": "planner", "outcome": "plan", "phase": "plan",
          "error_code": "INVALID_REQUEST", "moved": False}, False),
    ({"category": "other_object", "answer_source": "fallback", "outcome": "plan", "phase": "plan",
          "error_code": "UNSUPPORTED_OBJECT", "moved": False}, False),
])
def test_what_the_gate_counts_as_a_pass(rec, ok):
    expect = "STATION_C" if rec["category"] == "move" else "UNSUPPORTED_OBJECT"
    assert _gate().good(dict(rec, expect=expect)) is ok
