"""The planner contract is an unchanged copy, and the robot judges every shared answer correctly."""

import hashlib
import json

import pytest

from house_fetch.planning.spec import PLAN, SPEC, Rejected, check_error, check_plan, reference


def lines(name):
    return [json.loads(x) for x in (SPEC / name).read_text(encoding="utf-8").splitlines()]


def test_the_copy_is_unchanged():
    for line in (SPEC / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split()
        assert hashlib.sha256((SPEC / name.lstrip("*")).read_bytes()).hexdigest() == digest, name


@pytest.mark.parametrize("case", lines("plan_response_cases_v3.jsonl"), ids=lambda c: c["case_id"])
def test_14_answers_are_judged_correctly(case):
    if case["valid"]:
        check_plan(case["response"], case["request"])
    else:
        with pytest.raises(Rejected) as e:
            check_plan(case["response"], case["request"])
        assert e.value.by == case["rejected_by"]


def test_100_shared_cases_on_the_fallback_planner():
    cases = lines("plan_cases_v3.jsonl")
    assert len(cases) == 100
    for c in cases:
        status, body = reference.plan(c["request"])
        if status == 200:
            assert body["steps"] == c["expected"]["steps"], c["case_id"]
            check_plan(body, c["request"])
        else:
            assert body["error"]["code"] == c["expected"]["code"], c["case_id"]
            check_error(body)


def test_low_confidence_is_not_accepted():
    c = next(x for x in lines("plan_response_cases_v3.jsonl") if x["valid"])
    body = {**c["response"], "confidence": 0.89}
    with pytest.raises(Rejected):
        check_plan(body, c["request"])
    assert PLAN.is_valid(c["response"])
