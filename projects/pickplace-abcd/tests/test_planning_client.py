"""The planner client over HTTP: plans and refusals pass through checked; anything else falls back, never hangs."""

import json
import time

import httpx
import pytest
from starlette.testclient import TestClient

from pickplace_abcd.executor import scene_for
from pickplace_abcd.planning import rules, spec
from pickplace_abcd.planning.client import MAX_REPLY_BYTES, PlannerClient
from pickplace_abcd.planning.server import STATUS, create_app

URL = "http://planner.test"
CASES = spec.load_cases()


def served() -> PlannerClient:
    return PlannerClient(URL, http=TestClient(create_app()))


def answering(handler) -> PlannerClient:
    return PlannerClient(URL, timeout_s=0.6, transport=httpx.MockTransport(handler))


def request(dest="STATION_C", at="STATION_A"):
    return rules.build_request(f"move the block to {dest}", scene_for(at), dest, "RED_BLOCK_01")


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["case_id"])
def test_shared_cases_over_http(case):
    with served() as client:
        ans = client.plan(case["request"])
    assert ans.source == "planner"
    if case["expected"]["status"] == "SUCCESS":
        assert ans.plan["steps"] == case["expected"]["actions"]
    else:
        assert ans.error_code == case["expected"]["error_code"]


def test_status_codes_follow_the_planner_side():
    assert STATUS == {"INVALID_REQUEST": 400, "UNSUPPORTED_OBJECT": 422, "INVALID_STATION": 422,
                      "PLAN_NOT_POSSIBLE": 422}
    app = TestClient(create_app())
    assert app.get("/healthz").json() == {"status": "ok", "spec_version": "2"}
    assert app.post("/plan", json=request()).status_code == 200
    assert app.post("/plan", json=request("STATION_A")).status_code == 422
    assert app.post("/plan", json={"spec_version": "1"}).status_code == 400
    assert app.post("/plan", content=b"[1, 2]", headers={"content-type": "application/json"}).status_code == 400


def test_healthy():
    with served() as client:
        assert client.healthy()
    with answering(lambda r: httpx.Response(200, json={"ok": True, "loaded": True})) as client:
        assert not client.healthy()             # a v1 planner's health body is not a v2 planner
    assert not PlannerClient(None).healthy()


def test_no_url_uses_the_rule_planner():
    ans = PlannerClient(None).plan(request())
    assert ans.source == "rules" and ans.plan["steps"][2] == {"action": "PLACE", "station": "STATION_C"}


@pytest.mark.parametrize("handler, why", [
    (lambda r: httpx.Response(500, text="boom"), "HTTP 500"),
    (lambda r: httpx.Response(200, text="not json"), "not JSON"),
    (lambda r: httpx.Response(200, json={"spec_version": "2", "steps": []}), "schema"),
    (lambda r: httpx.Response(422, json={"error": "cannot_plan"}), "schema"),          # a v1 refusal body
    (lambda r: httpx.Response(200, content=b" " * (MAX_REPLY_BYTES + 1)), "bytes"),
    (lambda r: (_ for _ in ()).throw(httpx.ConnectError("refused")), "ConnectError"),
])
def test_an_unusable_answer_falls_back_to_the_rules(handler, why):
    with answering(handler) as client:
        ans = client.plan(request())
    assert ans.source == "fallback" and why in ans.detail
    assert ans.plan == rules.plan(request())


def test_a_plan_for_another_request_is_not_used():
    wrong = rules.plan(request("STATION_D"))           # a valid plan, but to D
    with answering(lambda r: httpx.Response(200, json=wrong)) as client:
        ans = client.plan(request("STATION_C"))
    assert ans.source == "fallback" and "asked for STATION_C" in ans.detail
    assert ans.plan["steps"][2]["station"] == "STATION_C"


def test_a_refusal_is_the_answer_not_an_outage():
    body = rules.error_body("PLAN_NOT_POSSIBLE", "destination occupied")
    with answering(lambda r: httpx.Response(422, json=body)) as client:
        ans = client.plan(request())
    assert ans.source == "planner" and ans.error_code == "PLAN_NOT_POSSIBLE"


def test_a_slow_planner_is_not_waited_for():
    def slow(r):
        time.sleep(1.5)
        return httpx.Response(200, json=rules.plan(json.loads(r.content)))
    t0 = time.perf_counter()
    with PlannerClient(URL, timeout_s=0.6, transport=httpx.MockTransport(slow)) as client:
        ans = client.plan(request())
    # MockTransport calls the handler inline, so the wait is the handler's; the check is that the answer is not used
    assert ans.source == "fallback" and "0.6" in ans.detail and time.perf_counter() - t0 < 3
