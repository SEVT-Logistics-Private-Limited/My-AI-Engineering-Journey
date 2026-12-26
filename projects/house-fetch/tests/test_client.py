"""The planner link: a checked answer, one retry on a broken connection, five seconds, then the robot's own planner."""

import contextlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from house_fetch.planning.client import PlannerClient
from house_fetch.planning.spec import reference, request

SCENE = {"robot_at": "HALL", "holding": None, "free_drop_slots": 3, "delivered": [],
         "rooms": [{"name": r, "reachable": True} for r in ("KITCHEN", "BEDROOM_1", "BEDROOM_2")]}
ASK = request("bring the red block from the kitchen", SCENE)
GOOD = reference.plan(ASK)[1]


def client(handler, **kw):
    return PlannerClient("http://planner", http=httpx.Client(transport=httpx.MockTransport(handler)), **kw)


def test_no_address_uses_the_rules():
    a = PlannerClient().ask(ASK)
    assert a.source == "rules" and a.plan == GOOD


def test_a_plan_and_a_refusal_from_the_service():
    a = client(lambda r: httpx.Response(200, json=reference.plan(json.loads(r.content))[1])).ask(ASK)
    assert a.source == "service" and a.plan["steps"] == GOOD["steps"]
    body = {"spec_version": "3", "error": {"code": "INVALID_LOCATION", "message": "no such room"}}
    a = client(lambda r: httpx.Response(422, json=body)).ask(ASK)
    assert (a.source, a.plan, a.code, a.message) == ("service", None, "INVALID_LOCATION", "no such room")


def other(steps=None, **kw):
    return {**GOOD, **({"steps": steps} if steps else {}), **kw}


@pytest.mark.parametrize("reply", [
    httpx.Response(500, text="oops"), httpx.Response(200, text="not json"), httpx.Response(200, json=[1]),
    httpx.Response(200, json=other(confidence=0.5)), httpx.Response(200, json=other(steps=GOOD["steps"][:-1])),
    httpx.Response(422, json={"error": "?"}), httpx.Response(404, json={}), httpx.Response(200, content=b"x" * 70_000),
    httpx.Response(302, headers={"location": "http://elsewhere/plan"})])
def test_anything_else_falls_back_and_says_why(reply):
    a = client(lambda r: reply).ask(ASK)
    assert a.source == "fallback" and a.detail and a.plan == GOOD


def test_a_plan_the_scene_does_not_allow_is_not_run():
    ask = request(ASK["instruction"], {**SCENE, "free_drop_slots": 0})
    a = client(lambda r: httpx.Response(200, json=GOOD)).ask(ask)
    assert a.source == "fallback" and "scene" in a.detail and a.code == "PLAN_NOT_POSSIBLE"


def test_one_retry_on_a_broken_connection_not_two():
    calls = []

    def flaky(r, broken=1):
        calls.append(1)
        if len(calls) <= broken:
            raise httpx.RemoteProtocolError("closed")
        return httpx.Response(200, json=GOOD)
    a = client(flaky).ask(ASK)
    assert a.source == "service" and "asked again" in a.detail and len(calls) == 2
    calls.clear()
    assert client(lambda r: flaky(r, broken=5)).ask(ASK).source == "fallback" and len(calls) == 2


def test_a_slow_planner_is_left_after_the_limit():
    class Drip(httpx.SyncByteStream):
        def __iter__(self):
            while True:
                time.sleep(0.05)
                yield b" "
    t = time.perf_counter()
    a = client(lambda r: httpx.Response(200, stream=Drip()), timeout_s=0.4).ask(ASK)
    assert a.source == "fallback" and "0.4 s" in a.detail and time.perf_counter() - t < 1.0


@pytest.fixture
def thinker():
    """A real planner on this computer that thinks for ``seconds`` before it answers."""
    class Handler(BaseHTTPRequestHandler):
        seconds = 0.0

        def do_POST(self):
            asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            time.sleep(self.seconds)
            with contextlib.suppress(OSError):                  # the robot may have stopped waiting
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(reference.plan(asked)[1]).encode())

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield Handler, f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_the_whole_limit_is_the_planners_to_use(thinker):               # H32
    handler, url = thinker
    handler.seconds = 0.7                                       # more than a third of the limit, less than all of it
    a = PlannerClient(url, timeout_s=1.0).ask(ASK)
    assert a.source == "service" and a.plan["steps"] == GOOD["steps"] and 0.7 <= a.seconds < 1.0
    handler.seconds = 2.0
    a = PlannerClient(url, timeout_s=1.0).ask(ASK)
    assert a.source == "fallback" and a.plan == GOOD and "1 s" in a.detail and 1.0 <= a.seconds < 1.3


def test_health():
    ok = {"status": "ok", "spec_version": "3", "planner_version": "x", "reader": "rules"}
    assert client(lambda r: httpx.Response(200, json=ok)).health() == ok
    assert client(lambda r: httpx.Response(200, json={**ok, "spec_version": "2"})).health() is None
    assert client(lambda r: httpx.Response(200, json=[])).health() is None
    assert PlannerClient().health() is None
    assert PlannerClient("http://localhost:80x").health() is None        # a mistyped port is no planner, not a crash
