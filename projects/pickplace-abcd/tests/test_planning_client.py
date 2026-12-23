"""The planner client over HTTP: plans and refusals pass through checked; anything else falls back, never hangs."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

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
    with answering(slow) as client:
        ans = client.plan(request())
    assert ans.source == "fallback" and ans.detail == "no answer within 0.6 s" and 0.6 <= ans.seconds < 1.2


# ---------------------------------------------------------------------- F26: the whole limit, and never more
def _planner_that_thinks(seconds: float, drip: bool = False):
    """A real HTTP planner that answers after ``seconds``: silent until then, or (``drip``) with a header line every 0.1 s."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            plan = json.dumps(rules.plan(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))).encode()
            try:
                if drip:
                    self.wfile.write(b"HTTP/1.1 200 OK\r\n")
                    for i in range(int(seconds / 0.1)):
                        time.sleep(0.1)
                        self.wfile.write(b"X-Wait-%d: 1\r\n" % i)
                else:
                    time.sleep(seconds)
                    self.wfile.write(b"HTTP/1.1 200 OK\r\n")
                self.wfile.write(b"Content-Length: %d\r\n\r\n" % len(plan) + plan)
            except OSError:                             # the client gave up
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.mark.parametrize("drip", [False, True], ids=["silent", "drip"])
def test_the_whole_limit_is_the_planners_to_use(drip):
    """It was a third of it: httpx limits each phase of a call, and nearly all of the time is one phase, waiting."""
    server = _planner_that_thinks(1.0, drip)
    try:
        with PlannerClient(f"http://127.0.0.1:{server.server_port}", timeout_s=2.0) as client:
            ans = client.plan(request())
    finally:
        server.shutdown()
        server.server_close()
    assert ans.source == "planner" and ans.plan == rules.plan(request()) and 1.0 <= ans.seconds < 2.0


@pytest.mark.parametrize("drip", [False, True], ids=["silent", "drip"])
def test_no_planner_gets_more_than_the_limit(drip):
    """Not even one that keeps sending something: every single read is quick, the sum is not."""
    server = _planner_that_thinks(3.0, drip)
    try:
        with PlannerClient(f"http://127.0.0.1:{server.server_port}", timeout_s=0.8) as client:
            ans = client.plan(request())
    finally:
        server.shutdown()
        server.server_close()
    assert ans.source == "fallback" and ans.detail == "no answer within 0.8 s" and 0.8 <= ans.seconds < 2.0


def test_a_second_try_shares_the_same_limit():
    """0.4 s until the connection breaks leaves 0.2 s for the second try, not another 0.6 s."""
    tries = []

    def breaks_then_thinks(r):
        tries.append(r)
        time.sleep(0.4 if len(tries) == 1 else 2.0)
        raise httpx.ReadError("reset")
    with answering(breaks_then_thinks) as client:
        ans = client.plan(request())
    assert len(tries) == 2 and ans.source == "fallback" and 0.6 <= ans.seconds < 0.95


@pytest.mark.parametrize("url", ["planner.example.invalid", "http://127.0.0.1:abc", "http://[bad"])
def test_a_mistyped_address_falls_back_and_says_why(url):
    with PlannerClient(url) as client:
        ans = client.plan(request())
        assert ans.source == "fallback" and ans.plan and ans.detail
        assert client.healthy() is False


# ---------------------------------------------------------------------- F12: a connection broken before the answer
def _flaky(errors):
    """A planner whose first ``len(errors)`` requests fail with those errors; then it answers."""
    calls = []

    def handler(r):
        calls.append(r)
        if len(calls) <= len(errors):
            raise errors[len(calls) - 1]
        return httpx.Response(200, json=rules.plan(json.loads(r.content)))
    return handler, calls


@pytest.mark.parametrize("error", [httpx.RemoteProtocolError("Server disconnected without sending a response."),
                                   httpx.ConnectError("refused"), httpx.ReadError("reset")])
def test_a_broken_connection_is_asked_again_once(error):
    handler, calls = _flaky([error])
    with answering(handler) as client:
        ans = client.plan(request())
    assert len(calls) == 2 and ans.source == "planner" and ans.plan == rules.plan(request())
    assert ans.detail.startswith(f"retried once after {type(error).__name__}")


def test_two_broken_connections_fall_back():
    handler, calls = _flaky([httpx.RemoteProtocolError("closed")] * 2)
    with answering(handler) as client:
        ans = client.plan(request())
    assert len(calls) == 2 and ans.source == "fallback" and "retried once" in ans.detail


def test_a_timeout_is_not_asked_again():
    handler, calls = _flaky([httpx.ReadTimeout("slow")])
    with answering(handler) as client:
        ans = client.plan(request())
    assert len(calls) == 1 and ans.source == "fallback"


def test_keep_alive_race_with_a_real_server():
    """F12 as it happened: the server closes an idle keep-alive connection as the next request goes out. A server
    keep-alive (0.3 s) shorter than the client's (KEEPALIVE_EXPIRY_S) and gaps around it: every answer is the
    planner's."""
    import socket

    import uvicorn

    # The server is handed the socket it will serve on, still bound. Closing a probe socket and letting uvicorn bind
    # the same port number again leaves a gap in which another process (a parallel pytest-xdist worker, or any
    # outbound connection taking an ephemeral port) can take that port, and the server would never start.
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(), log_level="error", timeout_keep_alive=0.3))
    threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True).start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started, "the planner server did not start within 5 s"
        sources = []
        with PlannerClient(f"http://127.0.0.1:{port}") as client:
            for i in range(25):
                sources.append(client.plan(request()).source)
                time.sleep(0.3 + (i % 5 - 2) * 0.005)
    finally:
        server.should_exit = True
    assert sources == ["planner"] * 25
