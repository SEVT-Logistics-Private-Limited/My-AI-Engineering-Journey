"""Plan Spec v2, vendored from the planner side: the files are the ones recorded, and their fixtures follow them."""

import hashlib
import json

import pytest

from pickplace_abcd.planning import spec
from pickplace_abcd.planning.spec import ContractError

SOURCE = json.loads((spec.SPEC_DIR / "SOURCE.json").read_text())
CASES = spec.load_cases()
RESPONSES = {r["case_id"]: r for r in spec.load_cases("plan_response_cases_v2.jsonl")}
PLAN = {"spec_version": "2", "confidence": 0.95, "steps": [
    {"action": "FIND", "object": "RED_BLOCK", "object_id": "B1"}, {"action": "PICK", "object": "RED_BLOCK",
                                                                    "object_id": "B1"},
    {"action": "PLACE", "station": "STATION_C"}, {"action": "END"}]}


def test_vendored_files_are_the_recorded_ones():
    on_disk = {p.name for p in spec.SPEC_DIR.iterdir() if p.name not in ("SOURCE.json", "README.md")}
    assert on_disk == set(SOURCE["sha256"]), "a file was added or removed without updating SOURCE.json"
    for name, digest in SOURCE["sha256"].items():
        assert hashlib.sha256((spec.SPEC_DIR / name).read_bytes()).hexdigest() == digest, (
            f"{name} differs from the planner side's commit {SOURCE['commit'][:7]}: copy, don't edit (README.md)")


def test_the_vendored_spec_is_the_approved_v21_release():
    """Phase 9 runs against the approved release (tag spec-v2.1); v2.1 makes destination_station optional."""
    assert SOURCE["commit"] == "2d93d7d67f9cf71979485004dd1d53ba864e6c3e" and SOURCE["status"].startswith("APPROVED v2.1")
    request = spec.load("request_schema_v2.json")
    assert request["required"] == ["spec_version", "instruction", "scene"]
    assert "destination_station" in request["properties"]


def test_the_shared_cases_are_the_agreed_sixty():
    assert len(CASES) == 60 and len({c["case_id"] for c in CASES}) == 60
    assert set(RESPONSES) == {c["case_id"] for c in CASES}
    assert sum(c["expected"]["status"] == "SUCCESS" for c in CASES) == 35


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["case_id"])
def test_every_response_fixture_follows_the_contract(case):
    fx = RESPONSES[case["case_id"]]["expected_response"]
    if case["expected"]["status"] == "SUCCESS":
        spec.check_request(case["request"])
        spec.check_plan(fx, case["request"])
        assert fx["steps"] == case["expected"]["actions"]
    else:
        assert spec.check_error(fx) == case["expected"]["error_code"]


def test_check_plan_refuses_a_plan_that_does_not_answer_the_request():
    req = next(c["request"] for c in CASES if c["case_id"] == "V2-VALID-02")      # RED_BLOCK_01 to STATION_C
    ok = json.loads(json.dumps(PLAN).replace("B1", "RED_BLOCK_01"))
    spec.check_plan(ok, req)
    wrong_place = json.loads(json.dumps(ok).replace("STATION_C", "STATION_D"))
    with pytest.raises(ContractError, match="asked for STATION_C"):
        spec.check_plan(wrong_place, req)
    with pytest.raises(ContractError, match="request selected"):
        spec.check_plan(PLAN, req)
    mixed = json.loads(json.dumps(ok))
    mixed["steps"][1]["object_id"] = "OTHER"
    with pytest.raises(ContractError, match="FIND names"):
        spec.check_plan(mixed, req)


@pytest.mark.parametrize("change", [
    lambda b: b.update(confidence=0.85),                         # below the threshold: the planner must refuse
    lambda b: b["steps"].pop(),                                  # three steps
    lambda b: b["steps"].reverse(),                              # out of order
    lambda b: b.update(spec_version="1"),
    lambda b: b["steps"][2].update(station="STATION_X"),
    lambda b: b.update(extra=True),
])
def test_check_plan_refuses_a_body_outside_the_schema(change):
    body = json.loads(json.dumps(PLAN))
    change(body)
    with pytest.raises(ContractError):
        spec.check_plan(body)


def test_check_error_accepts_only_the_four_codes():
    assert spec.check_error({"spec_version": "2", "error": {"code": "PLAN_NOT_POSSIBLE", "message": "m"}}) \
        == "PLAN_NOT_POSSIBLE"
    for bad in ({"spec_version": "2", "error": {"code": "TIMEOUT", "message": "m"}},
                {"spec_version": "2", "error": {"code": "PLAN_NOT_POSSIBLE", "message": ""}},
                {"spec_version": "2", "error": "PLAN_NOT_POSSIBLE"}):
        with pytest.raises(ContractError):
            spec.check_error(bad)
