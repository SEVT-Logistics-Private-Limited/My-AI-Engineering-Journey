"""Phase 10 web demo: the server (with a stand-in worker) and the simulation behind it (one real command)."""

from __future__ import annotations

import json
import queue
import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from pickplace_abcd.web import server as web

TOKEN = "t" * 20
SCENE = {"model": "live/models/panda.glb", "links": [], "stations": [{"name": "STATION_A"}], "period_s": 1 / 24}


class FakeWorker:
    """Answers like the worker process, at once: a run succeeds, a new block lands at A."""

    instances: list[FakeWorker] = []

    def __init__(self, planner_url, seed):
        self.q: queue.Queue = queue.Queue()
        self.sent: list[tuple] = []
        self.q.put(("ready", {"scene": SCENE, "block_at": "STATION_B", "planner": False}))
        FakeWorker.instances.append(self)

    def send(self, *msg):
        self.sent.append(msg)

    def finish(self):
        """Complete the last command (the test decides when the robot is done)."""
        kind, *args = self.sent[-1]
        if kind == "run":
            self.q.put(("command", {"id": args[1], "text": args[0]}))
            self.q.put(("result", {"id": args[1], "outcome": "success", "stage": None, "block_at": "STATION_C"}))
        self.q.put(("idle", {"block_at": "STATION_C"}))

    def get(self, timeout):
        return self.q.get(timeout=timeout)

    def alive(self):
        return True

    def stop(self, timeout=5.0):
        pass


@pytest.fixture
def client():
    FakeWorker.instances.clear()
    app = web.create_app(token=TOKEN, public=False, planner_url="", planner_dir="", worker_factory=FakeWorker)
    with TestClient(app) as c:
        yield c


def until(ws, kind: str, limit: int = 50, **fields) -> dict:
    """The next message of this type (and with these fields)."""
    for _ in range(limit):
        msg = json.loads(ws.receive_text())
        if msg["type"] == kind and all(msg.get(k) == v for k, v in fields.items()):
            return msg
    raise AssertionError(f"no {kind!r} message with {fields}")


def test_settings_are_refused_without_a_token_or_public_mode():
    with pytest.raises(RuntimeError):
        web.create_app(token=None, public=False, worker_factory=FakeWorker)
    with pytest.raises(RuntimeError):
        web.create_app(token="short", public=False, worker_factory=FakeWorker)


def test_a_wrong_token_is_refused(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"type": "hello", "token": "x" * 20}))
        assert json.loads(ws.receive_text())["code"] == "bad_token"


def test_a_command_runs_once_and_a_second_waits_for_the_first(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"type": "hello", "token": TOKEN}))
        assert until(ws, "scene")["stations"] == SCENE["stations"]
        ws.send_text(json.dumps({"type": "instruct", "text": "move the block\x00 to C"}))
        until(ws, "status", busy=True)
        ws.send_text(json.dumps({"type": "instruct", "text": "to D"}))
        assert until(ws, "error")["code"] == "busy"
        worker = FakeWorker.instances[-1]
        assert worker.sent == [("run", "move the block  to C", 1)]          # control characters removed
        worker.finish()
        assert until(ws, "result")["block_at"] == "STATION_C"
        until(ws, "status", busy=False)
        ws.send_text(json.dumps({"type": "instruct", "text": "to D"}))
        assert until(ws, "error")["code"] == "rate"                          # one every 3 s per page
        assert len(worker.sent) == 1


def idle_app(idle_s: float):
    FakeWorker.instances.clear()
    return web.create_app(public=True, planner_url="", planner_dir="", idle_s=idle_s, worker_factory=FakeWorker)


def test_a_page_with_no_command_is_closed_as_idle_so_the_app_can_scale_to_zero():
    with TestClient(idle_app(0.3)) as c, c.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"type": "hello"}))                       # public mode: no token
        until(ws, "scene")
        time.sleep(1.0)
        with pytest.raises(WebSocketDisconnect) as closed:
            for _ in range(50):
                ws.receive_text()
        assert (closed.value.code, closed.value.reason) == (4000, "idle")
    with pytest.raises(RuntimeError):
        web.create_app(public=True, idle_s=0, worker_factory=FakeWorker)


def test_a_command_restarts_the_idle_clock_and_pings_do_not():
    with TestClient(idle_app(2.0)) as c, c.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"type": "hello"}))
        until(ws, "scene")
        time.sleep(1.5)
        ws.send_text(json.dumps({"type": "ping"}))
        until(ws, "pong")
        ws.send_text(json.dumps({"type": "instruct", "text": "move the block to C"}))
        until(ws, "status", busy=True)
        FakeWorker.instances[-1].finish()
        until(ws, "result")
        time.sleep(1.2)                       # 2.7 s since joining, 1.2 s since the command: still open
        ws.send_text(json.dumps({"type": "ping"}))
        until(ws, "pong")


@pytest.mark.parametrize("msg, code", [
    ({"type": "instruct", "text": ""}, "bad_text"),
    ({"type": "instruct", "text": "x" * 201}, "bad_text"),
    ({"type": "instruct", "text": 5}, "bad_text"),
    ({"type": "new_block", "station": "STATION_E"}, "bad_station"),
    ({"type": "shell", "cmd": "ls"}, "bad_message"),
])
def test_bad_messages_are_refused_and_nothing_reaches_the_robot(client, msg, code):
    with client.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"type": "hello", "token": TOKEN}))
        until(ws, "scene")
        ws.send_text(json.dumps(msg))
        assert until(ws, "error")["code"] == code
    assert FakeWorker.instances[-1].sent == []


def test_only_the_listed_live_files_are_served_with_security_headers(client):
    assert client.get("/healthz").json()["ok"] is True
    r = client.get("/")
    assert r.status_code == 200 and "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/live/viewer3d.js").status_code == 200
    assert client.get("/live/vendor/three/three.module.min.js").status_code == 200
    for path in ("/live/app.js", "/live/vendor/three/../../../config/default.yaml", "/live/vendor/three/LICENSE",
                 "/static/../src/pickplace_abcd/web/server.py", "/static/index.html"):
        assert client.get(path).status_code == 404, path


def test_the_demo_simulation_runs_a_command_and_refuses_without_moving():
    """The worker's code path for real: one move with the rule planner, then a refusal; events in order."""
    from pickplace_abcd.web.sim import DemoSim

    events: list[tuple[str, dict]] = []
    sim = DemoSim(lambda k, p: events.append((k, p)), planner_url=None, pace=False, seed=1)
    try:
        assert [s["letter"] for s in sim.scene["stations"]] == list("ABCD")
        assert sim.new_block("STATION_A", seed=12000) == "STATION_A"
        r = sim.run("move the block to station C", seed=12001)
        assert r["outcome"] == "success" and r["block_at"] == "STATION_C" and r["at_stations"] == ["STATION_C"]
        kinds = [k for k, _ in events if k != "state"]
        assert kinds[:3] == ["block", "command", "plan"] and kinds[-1] == "result"
        steps = [p for k, p in events if k == "step"]
        assert [s["index"] for s in steps if s["status"] == "done"] == [0, 1, 2, 3]
        ticks = [p["tick"] for k, p in events if k == "state"]
        assert ticks == sorted(ticks) and len(set(ticks)) == len(ticks)          # the viewer needs rising ticks
        before = sim.poses()["cube_pose"]
        r = sim.run("make me tea", seed=12002)
        assert r["refused"] and not r["moved"] and r["stage"] == "plan" and sim.poses()["cube_pose"] == before
    finally:
        sim.close()
