"""Phase 10 web demo: the server (with a stand-in worker) and the simulation behind it (one real command).

Every page gets its own robot (``Room``); more pages than ``max_robots`` wait in line."""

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
        self.stopped = False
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
        self.stopped = True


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


def test_the_page_imports_every_module_it_needs_and_each_is_served(client):
    """F25's viewer is a page module of its own: a module the page imports but the server does not list is a
    blank page (the import fails), which no Python test would otherwise notice."""
    import re
    from pathlib import Path

    from pickplace_abcd.web.server import PAGE_FILES

    web = Path(__file__).resolve().parents[1] / "web"
    for name in [n for n in PAGE_FILES if n.endswith(".js")]:
        for imported in re.findall(r'from "\./([\w.]+\.js)"', (web / name).read_text()):
            assert imported in PAGE_FILES, f"{name} imports {imported}, which the server does not serve"
            assert client.get(f"/static/{imported}").status_code == 200
    assert "new DriveViewer(" in (web / "app.js").read_text()


def test_the_drive_viewer_relies_only_on_what_the_live_viewer_still_has():
    """F25: ``web/viewer.js`` is the live project's viewer with its pacing turned on (``{ pace: true }``, in the
    live viewer since v12). The live project is never edited from here, so if it drops or renames what the page
    relies on, this test fails (instead of a silent blank view, or a page that never paces its frames and starves
    the held-key messages again, or one that never offers the controls because ``onSettled`` never comes)."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    live = (root.parent / "vision-rl-pickplace" / "web" / "viewer3d.js").read_text()
    for member in ("export class Viewer", "export function levelFor", "{ pace = false } = {}",
                   "if (this.pacing) this.pace(now);", "this.hooks.onSettled?.()"):
        assert member in live, f"the live viewer no longer has: {member}"
    mine = (root / "web" / "viewer.js").read_text()
    assert 'import { Viewer } from "/live/viewer3d.js";' in mine and "export class DriveViewer extends Viewer" in mine
    assert "super(container, scene, hooks, quality, { pace: true });" in mine, \
        "the drive viewer must turn on the live viewer's pacing"


def test_after_a_slow_planner_the_motion_is_shown_at_its_own_speed(monkeypatch):
    """F26: the seconds the planner thought were made up by showing the start of the motion several times too fast."""
    from pickplace_abcd.executor import scene_for
    from pickplace_abcd.planning import rules
    from pickplace_abcd.web.sim import DemoSim

    shown: list[tuple[float, int]] = []
    sim = DemoSim(lambda k, p: shown.append((time.monotonic(), p["tick"])) if k == "state" else None,
                  planner_url=None, pace=True, seed=1)
    try:
        answers_at_once = sim.planner.plan

        def thinks(request):
            time.sleep(1.0)
            return answers_at_once(request)

        monkeypatch.setattr(sim.planner, "plan", thinks)
        request = rules.build_request("move the block to C", scene_for("STATION_A"), "STATION_C", "RED_BLOCK_01")
        with sim._tap():                                 # a command: ask the planner, then a second of motion
            sim.executor.planner.plan(request)
            for _ in range(24):
                sim._on_tick()
    finally:
        sim.close()
    ticks = [k for _, k in shown]
    assert ticks == list(range(ticks[0], ticks[0] + 24))
    assert shown[-1][0] - shown[0][0] > 0.8 * 23 * sim.period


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


def take(ws, worker: FakeWorker | None = None) -> FakeWorker:
    """Ask for the controls; the page's stand-in worker (the newest, unless given) grants them."""
    ws.send_text(json.dumps({"type": "drive", "on": True}))
    assert until(ws, "drive")["you"] is True
    worker = worker or FakeWorker.instances[-1]
    assert worker.sent[-1] == ("drive_start",)
    worker.q.put(("manual", {"on": True, "station": "STATION_B", "gripper_closed": False, "message": "go"}))
    until(ws, "manual", on=True)
    return worker


def test_each_page_drives_its_own_robot_and_typed_commands_wait_for_its_hand_back(client):
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        hello(a)
        hello(b)
        wa, wb = FakeWorker.instances                                     # one robot per page
        take(a, wa)
        a.send_text(json.dumps({"type": "instruct", "text": "move the block to C"}))
        assert until(a, "error")["code"] == "driving"
        # The other page's robot is free: it is not driving, and its command runs on its own robot.
        b.send_text(json.dumps({"type": "instruct", "text": "move the block to C"}))
        assert until(b, "status", busy=True)["driving"] is False
        assert wb.sent == [("run", "move the block to C", 1)]
        b.send_text(json.dumps({"type": "event", "name": "toggle_gripper"}))
        assert until(b, "error")["code"] == "not_driver"                   # b has not taken its controls
        a.send_text(json.dumps({"type": "controls", "held": ["up", "forward", "up"]}))
        a.send_text(json.dumps({"type": "event", "name": "speed", "value": 2}))
        a.send_text(json.dumps({"type": "go", "station": "STATION_D"}))
        a.send_text(json.dumps({"type": "ping"}))
        until(a, "pong")
        assert wa.sent[1:] == [("controls", ["forward", "up"], None), ("event", "speed", 2), ("go", "STATION_D")]
        time.sleep(web.DRIVE_GAP_S)
        a.send_text(json.dumps({"type": "drive", "on": False}))
        a.send_text(json.dumps({"type": "ping"}))
        until(a, "pong")
        assert wa.sent[-1] == ("drive_stop", False, "handed back")
        wa.q.put(("manual", {"on": False, "reason": "handed back", "block_at": "STATION_D"}))
        wa.q.put(("idle", {"block_at": "STATION_D"}))
        assert until(a, "drive")["you"] is False
        until(a, "status", driving=False, busy=False)
        time.sleep(web.INSTRUCT_GAP_S)
        a.send_text(json.dumps({"type": "instruct", "text": "move the block to C"}))
        until(a, "status", busy=True)
        assert wa.sent[-1] == ("run", "move the block to C", 1)
        assert all(m[0] == "run" for m in wb.sent)                       # nothing of a's reached b's robot


def test_a_page_leaving_hands_back_by_force_and_stops_only_its_own_robot(client):
    with client.websocket_connect("/ws") as a:
        hello(a)
        with client.websocket_connect("/ws") as b:
            hello(b)
            wa, wb = FakeWorker.instances
            take(b, wb)
        a.send_text(json.dumps({"type": "ping"}))
        until(a, "pong")
        assert wb.sent[-1] == ("drive_stop", True, "the driver left")
        for _ in range(50):
            if wb.stopped:
                break
            time.sleep(0.02)
        assert wb.stopped and not wa.stopped
        assert client.get("/healthz").json()["robots"] == 1


def line_app(max_robots: int, max_clients: int = 20, idle_s: float = 600.0, reclaim_s: float | None = None):
    FakeWorker.instances.clear()
    return web.create_app(public=True, planner_url="", planner_dir="", max_robots=max_robots,
                          max_clients=max_clients, idle_s=idle_s, reclaim_s=reclaim_s, worker_factory=FakeWorker)


def test_a_page_over_the_robot_cap_waits_in_line_and_gets_the_next_free_robot():
    with TestClient(line_app(2)) as c, c.websocket_connect("/ws") as a, c.websocket_connect("/ws") as b:
        for ws in (a, b):
            ws.send_text(json.dumps({"type": "hello"}))
            until(ws, "scene")
        with c.websocket_connect("/ws") as late:
            late.send_text(json.dumps({"type": "hello"}))
            assert until(late, "queue") == {"type": "queue", "position": 1, "robots": 2}
            late.send_text(json.dumps({"type": "instruct", "text": "move the block to C"}))
            assert until(late, "error")["code"] == "waiting"             # nothing to command yet
            late.send_text(json.dumps({"type": "ping"}))
            until(late, "pong")
            health = c.get("/healthz").json()
            assert (health["ok"], health["robots"], health["max_robots"], health["waiting"]) == (True, 2, 2, 1)
            assert len(FakeWorker.instances) == 2                         # no third robot was started
            a.close()
            assert until(late, "scene")["stations"] == SCENE["stations"]  # a's robot freed: late gets a fresh one
            assert until(late, "status", ready=True)["robots"] == 2
            assert len(FakeWorker.instances) == 3 and FakeWorker.instances[0].stopped
            late.send_text(json.dumps({"type": "instruct", "text": "move the block to C"}))
            until(late, "status", busy=True)
            assert FakeWorker.instances[2].sent == [("run", "move the block to C", 1)]
        assert c.get("/healthz").json()["waiting"] == 0


def test_the_line_moves_up_when_a_waiting_page_leaves():
    with TestClient(line_app(1)) as c, c.websocket_connect("/ws") as a:
        a.send_text(json.dumps({"type": "hello"}))
        until(a, "scene")
        with c.websocket_connect("/ws") as second, c.websocket_connect("/ws") as third:
            second.send_text(json.dumps({"type": "hello"}))
            assert until(second, "queue")["position"] == 1
            third.send_text(json.dumps({"type": "hello"}))
            assert until(third, "queue")["position"] == 2
            second.close()
            assert until(third, "queue")["position"] == 1
            assert len(FakeWorker.instances) == 1


def test_an_unused_robot_is_handed_on_when_someone_waits():
    with TestClient(line_app(1, reclaim_s=0.3)) as c, c.websocket_connect("/ws") as a:
        a.send_text(json.dumps({"type": "hello"}))
        until(a, "scene")
        time.sleep(0.6)                                                   # nobody waits: a keeps its robot
        a.send_text(json.dumps({"type": "ping"}))
        until(a, "pong")
        with c.websocket_connect("/ws") as late:
            late.send_text(json.dumps({"type": "hello"}))
            until(late, "queue")
            with pytest.raises(WebSocketDisconnect) as closed:
                for _ in range(200):
                    a.receive_text()
            assert (closed.value.code, closed.value.reason) == (4000, "idle")
            assert until(late, "scene", limit=200)
            assert FakeWorker.instances[0].stopped and len(FakeWorker.instances) == 2


def test_pages_over_the_page_cap_are_refused_and_bad_caps_do_not_start():
    with TestClient(line_app(1, max_clients=2)) as c, c.websocket_connect("/ws") as a, \
            c.websocket_connect("/ws") as b:
        for ws in (a, b):
            ws.send_text(json.dumps({"type": "hello"}))
        until(b, "queue")
        with pytest.raises(WebSocketDisconnect) as closed, c.websocket_connect("/ws") as third:
            third.receive_text()
        assert (closed.value.code, closed.value.reason) == (1013, "full")
    with pytest.raises(RuntimeError):
        line_app(5, max_clients=4)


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
