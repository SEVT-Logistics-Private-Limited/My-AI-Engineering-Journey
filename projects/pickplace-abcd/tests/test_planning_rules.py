"""The rule planner: the 60 shared cases, and the instruction phrases it reads (and refuses)."""

import pytest

from pickplace_abcd.executor import scene_for
from pickplace_abcd.planning import rules, spec

CASES = spec.load_cases()
RESPONSES = {r["case_id"]: r["expected_response"] for r in spec.load_cases("plan_response_cases_v2.jsonl")}


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["case_id"])
def test_shared_case(case):
    out = rules.plan(case["request"])
    exp = case["expected"]
    if exp["status"] == "SUCCESS":
        assert out["steps"] == exp["actions"] == RESPONSES[case["case_id"]]["steps"]
        spec.check_plan(out, case["request"])
    else:
        assert spec.check_error(out) == exp["error_code"]


@pytest.mark.parametrize("case", [c for c in CASES if c["expected"]["status"] == "SUCCESS"],
                         ids=lambda c: c["case_id"])
def test_shared_instruction_names_the_request_destination(case):
    assert rules.parse_instruction(case["request"]["instruction"]).destination == \
        case["request"]["destination_station"]


@pytest.mark.parametrize("text, dest, src", [
    ("move the block from A to C", "STATION_C", "STATION_A"),
    ("Move the block from station b to station d", "STATION_D", "STATION_B"),
    ("take the block off station a and put it on station b", "STATION_B", "STATION_A"),
    ("put it at station d", "STATION_D", None),
    ("move the block to a", "STATION_A", None),
    ("move a block to b", "STATION_B", None),
    ("to the back-left station", "STATION_B", None),
    ("move it to the front right corner", "STATION_D", None),
    ("move the cube to the blue station", "STATION_B", None),
    ("send the red block to the purple zone", "STATION_C", None),
    ("Can you place RED_BLOCK at STATION_C?", "STATION_C", None),
    ("move the block and a cube to C", "STATION_C", None),      # "and a": the article, not station A
    ("move it to C and a bit left", "STATION_C", None),
])
def test_parse_reads_exact_phrases(text, dest, src):
    assert rules.parse_instruction(text) == rules.Parsed(dest, src)


@pytest.mark.parametrize("text, code", [
    ("", "INVALID_REQUEST"),
    ("move it", "INVALID_REQUEST"),                        # no destination
    ("from A to B to C", "INVALID_REQUEST"),               # two destinations
    ("move the block to A and B", "INVALID_REQUEST"),      # read as A alone before the LIST_WORDS fix
    ("move the block to B or D", "INVALID_REQUEST"),
    ("move the block to C then A", "INVALID_REQUEST"),
    ("move the block to station e", "INVALID_STATION"),
    ("move the block to STATION_X", "INVALID_STATION"),
    ("move the blue block to C", "UNSUPPORTED_OBJECT"),
    ("move the cylinder to station a", "UNSUPPORTED_OBJECT"),
    ("x" * 1001, "INVALID_REQUEST"),
])
def test_parse_refuses_rather_than_guesses(text, code):
    with pytest.raises(rules.Refused) as exc:
        rules.parse_instruction(text)
    assert exc.value.code == code


def test_the_robot_scene_and_request_follow_the_contract():
    for at in spec.STATIONS:
        spec.check_scene(scene_for(at))
        req = rules.build_request("move the block to station A", scene_for(at), "STATION_A", "RED_BLOCK_01")
        out = rules.plan(req)
        if at == "STATION_A":
            assert out["error"]["code"] == "PLAN_NOT_POSSIBLE"
        else:
            spec.check_plan(out, req)
    assert rules.plan(rules.build_request("to B", scene_for(None), "STATION_B"))["error"]["code"] \
        == "PLAN_NOT_POSSIBLE"
