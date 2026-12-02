"""The plan agreement: the pydantic mirror, the shared schema and the shared fixtures say the same thing."""

import json

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from pickplace.planning.fake_planner import FakePlanner
from pickplace.planning.fake_server import create_fake_planner_app
from pickplace.planning.spec import (
    LOCATIONS_V1, OBJECTS_V1, SPEC_VERSION, Health, PlanError, PlannerRejected, PlanRequest, PlanResponse,
    parse_steps, step_text,
)
from pickplace.planning.validate import PlanProblem, validate_plan
from planning_fixtures import load_cases, load_response_cases, load_schema, request_body

SCHEMA = load_schema()
CASES = load_cases()
RESPONSE_CASES = load_response_cases()
STEPS = [{"action": "FIND", "object": "RED_BLOCK"}, {"action": "PICK", "object": "RED_BLOCK"},
         {"action": "PLACE", "location": "GREEN_ZONE"}, {"action": "END"}]


def validator(name: str) -> Draft202012Validator:
    return Draft202012Validator({"$ref": f"#/$defs/{name}", "$defs": SCHEMA["$defs"]})


def request(instruction: str = "place the block in the green zone", **kw) -> dict:
    return {"spec_version": "1", "instruction": instruction, "objects": list(OBJECTS_V1),
            "locations": list(LOCATIONS_V1), **kw}


def response(**kw) -> dict:
    return {"spec_version": "1", "steps": STEPS, "confidence": 0.97, "model": "planner-500m@v1",
            "latency_ms": 840, **kw}


def both_accept(name: str, model, doc: dict) -> tuple[bool, bool]:
    """(schema accepts, pydantic model accepts)."""
    try:
        model.model_validate(doc)
        mine = True
    except ValidationError:
        mine = False
    return validator(name).is_valid(doc), mine


# --------------------------------------------------------------- the shared fixtures
def test_fixture_file_has_the_agreed_cases_with_unique_ids():
    ids = [c["id"] for c in CASES]
    assert len(ids) == 35 and len(set(ids)) == 35               # the 30 reviewed, plus revision 2's five
    assert {c["tier"] for c in CASES} >= {"easy", "wording", "unsupported", "cannot_plan", "bad_request"}
    hard2 = next(c for c in CASES if c["id"] == "hard-2")
    assert "yeet" not in hard2["request"]["instruction"]        # revision 2: an unambiguous placement


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_fixture_requests_follow_the_schema_unless_they_are_bad_requests(case):
    try:
        doc = json.loads(request_body(case))
    except ValueError:
        doc = None                                              # malformed JSON: no document at all
    ok = doc is not None and validator("request").is_valid(doc)
    assert ok == (case["tier"] != "bad_request")


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_fixture_expectations_follow_the_schema(case):
    expect = case["expect"]
    if "steps" in expect:
        assert all(validator("step").is_valid(s) for s in expect["steps"])
        assert [s["action"] for s in expect["steps"]] == ["FIND", "PICK", "PLACE", "END"]
    else:
        assert validator("error").is_valid({"error": expect["error"], "message": "x"})


def run_fake(case: dict) -> dict:
    try:
        plan = FakePlanner().plan(PlanRequest.model_validate_json(request_body(case)))
    except ValidationError:
        return {"error": "bad_request"}
    except PlannerRejected as exc:
        return {"error": exc.code}
    return {"steps": [s.model_dump() for s in plan.steps]}


@pytest.mark.parametrize("case", [c for c in CASES if c["fake"]], ids=lambda c: c["id"])
def test_fake_planner_passes_every_fixture_it_is_meant_to_handle(case):
    assert run_fake(case) == case["expect"]


@pytest.mark.parametrize("case", [c for c in CASES if c["fake"]], ids=lambda c: c["id"])
def test_fake_planner_service_passes_the_same_fixtures_over_http(case):
    from fastapi.testclient import TestClient

    with TestClient(create_fake_planner_app()) as client:
        res = client.post("/plan", content=request_body(case))
    if "steps" in case["expect"]:
        assert res.status_code == 200
        assert validator("response").is_valid(res.json())
        assert res.json()["steps"] == case["expect"]["steps"]
    else:
        assert res.status_code == 422
        assert validator("error").is_valid(res.json())
        assert res.json()["error"] == case["expect"]["error"]


def test_schema_entry_points_resolve_to_the_documents_they_name():
    assert SCHEMA["x-entry-points"] == {k: f"#/$defs/{k}" for k in ("request", "response", "error", "health")}
    for name in SCHEMA["x-entry-points"]:
        Draft202012Validator.check_schema(SCHEMA["$defs"][name])


@pytest.mark.parametrize("case", RESPONSE_CASES, ids=lambda c: c["id"])
def test_model_outputs_are_judged_like_the_shared_cases(case):
    """Planner answers: the schema and the pydantic mirror reject the same ones, and the sim's checks catch
    the rest (a destination that exists in v1 but not in this scene)."""
    schema_ok, model_ok = both_accept("response", PlanResponse, case["response"])
    assert schema_ok == model_ok == (case["rejected_by"] != "schema")
    if not model_ok:
        return
    req = case["request"]
    try:
        validate_plan(PlanResponse.model_validate(case["response"]).steps, req["objects"], req["locations"])
        valid = True
    except PlanProblem:
        valid = False
    assert valid == case["valid"]


def test_health_endpoint_matches_the_schema():
    from fastapi.testclient import TestClient

    with TestClient(create_fake_planner_app()) as client:
        body = client.get("/healthz").json()
    assert validator("health").is_valid(body) and body["loaded"] is True
    Health.model_validate(body)


# ------------------------------------------------- the schema and the models agree
@pytest.mark.parametrize("doc", [
    request(),
    request(instruction="x" * 200),
    request(objects=["RED_BLOCK"], locations=["GREEN_ZONE"]),
    request(instruction=""),
    request(instruction="x" * 201),
    request(spec_version="2"),
    request(objects=[]),
    request(locations=[]),
    request(objects=["red_block"]),
    request(objects=["RED_BLOCK", "RED_BLOCK"]),
    request(extra=1),
    {"spec_version": "1", "instruction": "hi"},
])
def test_requests_are_judged_alike(doc):
    schema_ok, model_ok = both_accept("request", PlanRequest, doc)
    assert schema_ok == model_ok


@pytest.mark.parametrize("doc", [
    response(),
    response(confidence=0.0), response(confidence=1.0), response(confidence=1.01), response(confidence=-0.1),
    response(latency_ms=-1), response(latency_ms=1.5), response(model=""),
    response(steps=[]),
    response(steps=[{"action": "FIND"}]),
    response(steps=[{"action": "PLACE", "object": "RED_BLOCK"}]),
    response(steps=[{"action": "END", "object": "RED_BLOCK"}]),
    response(steps=[{"action": "JUMP"}]),
    response(steps=[{"action": "FIND", "object": "red block"}]),
    response(spec_version="2"),
    response(extra=True),
])
def test_responses_are_judged_alike(doc):
    schema_ok, model_ok = both_accept("response", PlanResponse, doc)
    assert schema_ok == model_ok


@pytest.mark.parametrize("doc", [
    {"error": "unsupported", "message": "no"}, {"error": "cannot_plan", "message": "no"},
    {"error": "bad_request", "message": "no"}, {"error": "boom", "message": "no"}, {"error": "unsupported"},
    {"error": "unsupported", "message": "x" * 501},
])
def test_errors_are_judged_alike(doc):
    schema_ok, model_ok = both_accept("error", PlanError, doc)
    assert schema_ok == model_ok


def test_a_valid_plan_round_trips_and_reads_like_the_spec():
    plan = PlanResponse.model_validate(response())
    assert plan.spec_version == SPEC_VERSION
    assert [step_text(s) for s in plan.steps] == ["FIND RED_BLOCK", "PICK RED_BLOCK", "PLACE GREEN_ZONE", "END"]
    assert plan.model_dump(mode="json")["steps"] == STEPS
    assert parse_steps(STEPS) == plan.steps
