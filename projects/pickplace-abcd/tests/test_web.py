"""Phase 10 web demo: the server (with a stand-in worker) and the simulation behind it (one real command)."""

from __future__ import annotations

import json
import math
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


# ---------------------------------------------------------------------- manual control
def hello(ws):
    ws.send_text(json.dumps({"type": "hello", "token": TOKEN}))
    until(ws, "scene")


def take(ws) -> FakeWorker:
    """Ask for the controls; the stand-in worker grants them."""
    ws.send_text(json.dumps({"type": "drive", "on": True}))
    assert until(ws, "drive")["you"] is True
    worker = FakeWorker.instances[-1]
    assert worker.sent[-1] == ("drive_start",)
    worker.q.put(("manual", {"on": True, "station": "STATION_B", "gripper_closed": False, "message": "go"}))
    until(ws, "manual", on=True)
    return worker


def test_one_driver_at_a_time_and_typed_commands_wait_for_the_hand_back(client):
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        hello(a)
        hello(b)
        worker = take(a)
        assert until(b, "status", driving=True)["busy"] is True
        b.send_text(json.dumps({"type": "drive", "on": True}))
        assert until(b, "error")["code"] == "busy"
        b.send_text(json.dumps({"type": "instruct", "text": "move the block to C"}))
        assert "driving" in until(b, "error")["message"]
        a.send_text(json.dumps({"type": "instruct", "text": "move the block to C"}))
        assert until(a, "error")["code"] == "driving"
        # Only the driver's controls reach the robot; another page's are refused (events) or dropped (held).
        b.send_text(json.dumps({"type": "event", "name": "toggle_gripper"}))
        assert until(b, "error")["code"] == "not_driver"
        b.send_text(json.dumps({"type": "controls", "held": ["up"]}))
        a.send_text(json.dumps({"type": "controls", "held": ["up", "forward", "up"]}))
        a.send_text(json.dumps({"type": "event", "name": "speed", "value": 2}))
        a.send_text(json.dumps({"type": "go", "station": "STATION_D"}))
        a.send_text(json.dumps({"type": "ping"}))
        until(a, "pong")
        assert worker.sent[1:] == [("controls", ["forward", "up"], None), ("event", "speed", 2), ("go", "STATION_D")]
        time.sleep(web.DRIVE_GAP_S)
        a.send_text(json.dumps({"type": "drive", "on": False}))
        a.send_text(json.dumps({"type": "ping"}))
        until(a, "pong")
        assert worker.sent[-1] == ("drive_stop", False, "handed back")
        worker.q.put(("manual", {"on": False, "reason": "handed back", "block_at": "STATION_D"}))
        worker.q.put(("idle", {"block_at": "STATION_D"}))
        assert until(a, "drive")["you"] is False
        until(b, "status", driving=False, busy=False)
        b.send_text(json.dumps({"type": "instruct", "text": "move the block to C"}))
        until(b, "status", busy=True)
        assert worker.sent[-1] == ("run", "move the block to C", 1)


@pytest.mark.parametrize("msg", [
    {"type": "controls", "held": ["fly"]},
    {"type": "controls", "held": "up"},
    {"type": "controls", "held": ["up"] * 12},
    {"type": "controls", "held": ["up"], "view": "north"},
    {"type": "controls", "held": ["up"], "view": True},
    {"type": "controls", "held": ["up"], "view": 1e9},
    {"type": "controls", "held": ["up"], "view": [0.5]},
    {"type": "event", "name": "reset"},
    {"type": "event", "name": "speed", "value": 3},
    {"type": "event", "name": "speed", "value": True},
    {"type": "go", "station": "STATION_E"},
    {"type": "drive", "on": "yes"},
])
def test_bad_control_messages_are_refused_and_nothing_reaches_the_robot(client, msg):
    with client.websocket_connect("/ws") as ws:
        hello(ws)
        worker = take(ws)
        ws.send_text(json.dumps(msg))
        assert until(ws, "error")["code"] in ("bad_message", "bad_station")
    assert worker.sent[1:] == [("drive_stop", True, "the driver left")]


def test_the_driver_leaving_hands_back_by_force_and_a_late_page_sees_the_drive(client):
    with client.websocket_connect("/ws") as a:
        hello(a)
        worker = take(a)
        with client.websocket_connect("/ws") as late:
            late.send_text(json.dumps({"type": "hello", "token": TOKEN}))
            assert until(late, "manual")["on"] is True                   # the drive's latest status on joining
    assert worker.sent[-1] == ("drive_stop", True, "the driver left")


def test_the_camera_heading_reaches_the_robot_wrapped_and_a_bad_one_is_refused(client):
    with client.websocket_connect("/ws") as ws:
        hello(ws)
        worker = take(ws)
        ws.send_text(json.dumps({"type": "controls", "held": ["turn_ccw", "forward"], "view": 7.0}))
        ws.send_text('{"type": "controls", "held": ["up"], "view": NaN}')          # JSON parsers accept NaN
        assert until(ws, "error")["code"] == "bad_message"
        ws.send_text('{"type": "controls", "held": ["up"], "view": Infinity}')
        assert until(ws, "error")["code"] == "bad_message"
        ws.send_text(json.dumps({"type": "ping"}))
        until(ws, "pong")
    kind, held, view = worker.sent[1]
    assert kind == "controls" and held == ["forward", "turn_ccw"] and abs(view - (7.0 - 2 * math.pi)) < 1e-12
    assert [m[0] for m in worker.sent[2:]] == ["drive_stop"]


def test_control_messages_are_rate_limited(client):
    with client.websocket_connect("/ws") as ws:
        hello(ws)
        worker = take(ws)
        for _ in range(200):
            ws.send_text(json.dumps({"type": "controls", "held": ["up"]}))
        ws.send_text(json.dumps({"type": "ping"}))
        until(ws, "pong")
        sent = sum(m[0] == "controls" for m in worker.sent)
        assert web.CONTROL_RATE <= sent < 200


def test_an_idle_or_overlong_drive_is_handed_back(monkeypatch):
    monkeypatch.setattr(web, "DRIVE_IDLE_S", 0.4)
    with TestClient(idle_app(1.0)) as c, c.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"type": "hello"}))
        until(ws, "scene")
        worker = take(ws)
        for _ in range(20):
            ws.send_text(json.dumps({"type": "controls", "held": []}))   # resends of nothing are not input
            time.sleep(0.1)
            if worker.sent[-1][0] == "drive_stop":
                break
        assert worker.sent[-1] == ("drive_stop", True, "no input for 0 s")
        n = len(worker.sent)
        time.sleep(0.6)
        assert len(worker.sent) == n                                     # asked once


def test_the_worker_drive_loop_holds_still_without_input_and_ends_on_hand_back():
    """``worker.drive`` with a stand-in simulation: the dead-man empties the held controls after 300 ms."""
    from pickplace_abcd.web import worker as wk

    class Sim:
        def __init__(self):
            self.driving, self.ticks, self.stops, self.views = True, [], [], []

        def drive_tick(self, held, events, view=None):
            self.ticks.append((held, list(events), time.monotonic()))
            self.views.append(view)
            time.sleep(1 / 24)
            return True

        def drive_go(self, station):
            return True

        def drive_stop(self, force, reason):
            self.stops.append((force, reason))
            if force:
                self.driving = False
            return force

    q: queue.Queue = queue.Queue()
    sim = Sim()
    q.put(("controls", ["up"], 1.25))
    q.put(("event", "toggle_gripper", None))
    import threading

    def later():
        time.sleep(0.7)
        q.put(("drive_stop", False, "handed back"))      # refused (holding): still driving
        time.sleep(0.2)
        q.put(("drive_stop", True, "the driver left"))

    threading.Thread(target=later, daemon=True).start()
    assert wk.drive(sim, q) == "done"
    held = [h for h, _, _ in sim.ticks]
    t0 = sim.ticks[0][2]
    assert held[0] == frozenset({"up"}) and sim.ticks[0][1] == [("toggle_gripper", None)]
    assert sim.ticks[1][1] == []                                          # an event is applied once
    assert all(h == frozenset({"up"}) for h, _, t in sim.ticks if t - t0 < wk.DEADMAN_S - 0.05)
    assert all(h == frozenset() for h, _, t in sim.ticks if t - t0 > wk.DEADMAN_S + 0.1)
    assert sim.stops == [(False, "handed back"), (True, "the driver left")]
    assert set(sim.views) == {1.25}                                       # the camera heading is kept


def test_the_demo_simulation_drives_by_hand_and_hands_back():
    """``DemoSim``'s manual-control path for real: events, rising ticks, a refused hand-back, the reset rule."""
    from pickplace_abcd.web.sim import DemoSim

    events: list[tuple[str, dict]] = []
    sim = DemoSim(lambda k, p: events.append((k, p)), planner_url=None, pace=False, seed=1)
    try:
        sim.new_block("STATION_D", seed=13150)
        assert sim.drive_start() and sim.driving
        first = [p for k, p in events if k == "manual"][-1]
        assert first["on"] and first["station"] == "STATION_D" and first["message"] == "You have the controls"
        for _ in range(30):
            assert sim.drive_tick({"down"}, [])
        assert sim.drive_tick(set(), [("toggle_gripper", None)])
        assert [p for k, p in events if k == "manual"][-1]["gripper_closed"] is True
        assert sim.drive_go("STATION_D")                                 # already there: refused, still driving
        assert [p for k, p in events if k == "manual"][-1]["refused"] is True and sim.driving
        for _ in range(40):
            sim.drive_tick(set(), [])                                    # the fingers close and settle
        n = len(events)
        for _ in range(5):
            sim.drive_tick(set(), [])                                    # at rest: no new poses to send
        assert sum(k == "state" for k, _ in events[n:]) <= 1           # at most the once-a-second resend
        assert sim.drive_stop()
        end = [p for k, p in events if k == "manual"][-1]
        assert end["on"] is False and end["block_at"] == "STATION_D" and end["stats"]["ticks"] == 76
        assert not sim.driving and sim.block_at == "STATION_D"
        ticks = [p["tick"] for k, p in events if k == "state"]
        assert ticks == sorted(ticks) and len(set(ticks)) == len(ticks)
    finally:
        sim.close()
