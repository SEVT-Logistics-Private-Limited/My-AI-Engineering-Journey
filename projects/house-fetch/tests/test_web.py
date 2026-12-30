"""M2: the page's robot process, the message checks and the server, without a browser (that is ``browser_drive_check.cjs``)."""

import asyncio
import contextlib
import importlib.util
import json
import queue
import re
import time

import numpy as np
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from house_fetch.executor import Outcome
from house_fetch.kit import CLEARANCE_M, Kit
from house_fetch.web import protocol, server
from house_fetch.web.scene import MODEL, Poses, moving_parts, scene
from house_fetch.web.server import Settings, create_app, page_files
from house_fetch.web.worker import STEPS, Demo, Worker


class Page:
    """A ``Demo`` on the test's own robot, stepped without waiting for the clock."""

    def __init__(self, kit, **kw):
        self.heard: list[tuple[str, dict]] = []
        self.now = 0.0
        self.demo = Demo(lambda kind, body: self.heard.append((kind, json.loads(json.dumps(body)))), kit=kit,
                         clock=lambda: self.now, **kw)
        self.demo.new_world()
        self.demo.say_status()

    def step(self, n=1):
        for _ in range(n):
            self.now += 0.02
            self.demo.step()

    def last(self, kind):
        return next((b for k, b in reversed(self.heard) if k == kind), None)

    def until(self, done, seconds=300):
        for _ in range(int(seconds / 0.02)):
            if done():
                return
            if self.demo.asking:
                time.sleep(0.002)
            self.step()
        raise AssertionError(f"nothing happened in {seconds} s: {self.heard[-3:]}")

    def say(self, text):
        self.heard.clear()
        self.demo.handle(("instruct", text))
        self.until(lambda: self.last("result"))
        return self.last("result")


@pytest.fixture(scope="module")
def own_kit():
    return Kit()


@pytest.fixture
def page(own_kit):
    return Page(own_kit)


def test_a_typed_command_from_start_to_end(page):
    out = page.say("bring the block from the kitchen")
    assert out["kind"] == "success" and out["slot"] == 0 and out["message"].startswith("Done:")
    assert [k for k, _ in page.heard if k in ("command", "plan", "result")] == ["command", "plan", "result"]
    done = [b["index"] for k, b in page.heard if k == "step" and b["state"] == "done"]
    assert done == list(range(len(STEPS)))                           # the second GO_TO is step 3, not step 0 again
    assert page.last("status")["slots"][0] == out["block"] and not page.last("status")["busy"]
    states = [b for k, b in page.heard if k == "state"]
    assert len(states) == pytest.approx(out["seconds"] * 25, abs=30)
    assert np.all(np.diff([s["t"] for s in states]) >= 0)


def test_an_answer_without_driving_comes_at_once(page):
    """A room it has emptied: the page gets the answer in the same moment, and the next command can start (H57)."""
    d = page.demo
    block = page.say("bring the block from the kitchen")["block"]
    assert page.last("status")["fetched"] == {"KITCHEN": block}
    out = page.say("bring the block from the kitchen")
    assert out["kind"] == "nothing" and out["seconds"] == 0 and out["message"].startswith("You already fetched the ")
    assert [(b["index"], b["state"]) for k, b in page.heard if k == "step"] == [(1, "done"), (5, "done")]
    assert not page.last("status")["busy"] and page.last("status")["why"] == "" and not d.running


def test_a_fourth_block_needs_a_reset(page):
    d = page.demo
    d.executor.slots.update(enumerate(("RED_BLOCK", "BLUE_BLOCK", "GREEN_BLOCK")))
    d.handle(("instruct", "bring the red block from the kitchen"))
    assert page.last("error")["message"] == d.status()["why"] == "All 3 blocks are fetched. Press Reset for new blocks"
    d.handle(("reset",))
    s = page.last("status")
    assert (s["why"], s["slots"], s["fetched"]) == ("", [None] * 3, {})


def test_a_refusal_moves_nothing(page):
    before = page.demo.kit.robot.time
    out = page.say("bring the block from the bedroom")
    assert out["kind"] == "refused" and out["code"] == "INVALID_REQUEST" and out["message"].startswith("Which bedroom")
    assert page.demo.kit.robot.time == before


def test_one_thing_at_a_time_and_always_a_reason(page):
    d = page.demo
    d.handle(("instruct", "bring the block from the kitchen"))
    page.until(lambda: d.running)
    page.step(50)
    d.handle(("instruct", "bring the block from bedroom 1"))
    assert page.last("error")["message"] == "The robot is busy with a command"
    d.handle(("drive", True))
    assert d.manual is None and page.last("error")["message"] == "The robot is busy with a command"
    d.handle(("reset",))
    assert page.last("result")["message"] == "Stopped by Reset" and page.last("status")["why"] == ""
    d.handle(("drive", True))
    d.handle(("instruct", "bring the block from bedroom 1"))
    assert page.last("error")["message"] == "Press Done first, then type a command"


def test_driving_by_hand_and_handing_back(page):
    d = page.demo
    d.handle(("drive", True))
    start = d.kit.robot.pose.copy()
    first = None
    for i in range(50):
        d.handle(("controls", ("back",), 0.0))
        page.step()
        if first is None and np.linalg.norm(d.kit.robot.pose[:2] - start[:2]) > 0.001:
            first = i * 0.02
    assert first <= 0.3                                             # the plan: the first key moves it within 0.3 s
    assert page.last("manual")["on"] and page.last("manual")["mode"] == "drive"
    d.handle(("drive", False))
    page.until(lambda: not page.last("manual")["on"], 60)
    assert page.last("manual") == {"on": False, "ok": True, "reason": "handed back", "label": "", "reset": ""}
    assert page.last("status")["why"] == ""
    assert page.say("bring the block from bedroom 2")["kind"] == "success"


def test_no_messages_means_the_robot_brakes(page):
    d = page.demo
    d.handle(("drive", True))
    for _ in range(40):
        d.handle(("controls", ("back",), 0.0))
        page.step()
    assert d.kit.robot.moving()
    page.step(70)
    assert not d.kit.robot.moving()


def stop_in(page, monkeypatch, seconds):
    d = page.demo
    page.heard.clear()
    d.handle(("instruct", "bring the block from the kitchen"))
    page.until(lambda: d.running)
    monkeypatch.setattr(d.kit.robot, "deadline", d.kit.robot.time + seconds)
    page.until(lambda: page.last("result"))
    assert page.last("result")["kind"] == "stopped" and page.last("result")["label"] == "limit"


def test_after_a_safe_stop_a_person_can_take_over_or_reset(page, monkeypatch):
    d = page.demo
    stop_in(page, monkeypatch, 1.0)
    s = page.last("status")
    assert s["stopped"] and s["can_drive"] and s["why"] == "The robot stopped safely. Take the controls or press Reset"
    d.handle(("instruct", "bring the block from the kitchen"))
    assert page.last("error")["message"] == s["why"] and not d.running
    d.handle(("drive", True))
    page.step()
    assert page.last("manual")["on"] and not page.last("status")["stopped"]
    d.handle(("drive", False))
    page.until(lambda: not page.last("manual")["on"], 60)
    assert page.last("manual")["ok"] and page.last("status")["why"] == ""
    assert page.say("bring the block from the kitchen")["kind"] == "success"
    d.handle(("reset",))
    stop_in(page, monkeypatch, 1.0)
    d.handle(("reset",))
    s = page.last("status")
    assert not s["stopped"] and s["can_drive"] and s["why"] == "" and d.executor.at_home()


def test_after_a_contact_only_reset_is_possible(page, monkeypatch):
    d = page.demo
    monkeypatch.setattr(d.kit.robot, "touched", "the robot and the counter")
    d._result(Outcome("stopped", "Stopped safely: contact", label="navigation"))
    s = page.last("status")
    assert s["stopped"] and not s["can_drive"] and s["why"] == "The robot stopped safely. Press Reset"
    d.handle(("drive", True))
    assert d.manual is None
    d.handle(("reset",))
    assert page.last("status")["can_drive"]


def test_a_block_left_on_the_floor_resets_the_world(page):
    d, w = page.demo, page.demo.kit.world
    d.handle(("drive", True))
    page.step()
    p = w.placements[0]
    w.data.qpos[w.block_q[p.block]:w.block_q[p.block] + 3] = 2.2, 1.0, 0.021
    page.step(50)
    d.handle(("drive", False))
    page.until(lambda: not page.last("manual")["on"], 60)
    assert "outside the marked areas" in page.last("manual")["reset"]
    assert "outside the marked areas" in page.last("world")["why"] and page.last("status")["why"] == ""


def test_in_stage_3_the_page_shows_where_the_robot_thinks_it_is(kit):
    page = Page(kit, stage=3)
    d = page.demo
    assert len(scene(kit, 40, 3)["markers"]) == len(kit.house.markers)
    d.handle(("drive", True))
    for _ in range(100):
        d.handle(("controls", ("back",), 0.0))
        page.step()
    s = page.last("state")
    x, y, _, unsure = s["thinks"]
    assert 0 < unsure < 0.1 and np.hypot(x - s["base"][0], y - s["base"][1]) <= unsure
    d.handle(("reset",))
    kit.robot.where = None
    kit.check.keep(CLEARANCE_M)


def test_a_program_error_never_leaves_the_page_waiting(page, monkeypatch):
    d = page.demo
    d.handle(("instruct", "bring the block from the kitchen"))
    page.until(lambda: d.running)
    monkeypatch.setattr(d.running, "step", lambda: 1 / 0)
    d._safely(d.step)
    assert page.last("result")["label"] == "crash" and "ZeroDivisionError" in page.last("log")["error"]
    assert page.last("status")["why"] == "" and page.last("world")["why"]


def test_the_page_can_draw_what_the_simulation_has(kit):
    s = json.loads(json.dumps(scene(kit, 40, 1)))
    raw = (server.WEB / MODEL).read_bytes()
    n = int.from_bytes(raw[12:16], "little")
    nodes = {x["name"] for x in json.loads(raw[20:20 + n])["nodes"]}
    assert set(s["parts"]) <= nodes and s["wrist"]["part"] in s["parts"]     # else: scripts/export_robot_model.py
    poses = Poses(kit)()
    assert len(poses["parts"]) == len(moving_parts(kit.world.model)) == len(s["parts"]) and len(poses["blocks"]) == 3


@pytest.mark.parametrize("msg", [
    None, 3, [], {}, {"type": "fly"}, {"type": "instruct"}, {"type": "instruct", "text": " \n "}, {"type": "instruct", "text": "x" * 201},
    {"type": "drive", "on": 1}, {"type": "controls", "held": ["forward", "fly"]}, {"type": "controls", "held": "forward"},
    {"type": "controls", "held": ["forward"] * 20}, {"type": "controls", "held": [["forward"]]},
    {"type": "controls", "held": [], "view": "x"},
    {"type": "controls", "held": [], "view": float("nan")}, {"type": "controls", "held": [], "view": True},
    {"type": "event", "name": "fly"}, {"type": "event", "name": "go", "value": "ROOF"}, {"type": "event", "name": "go"},
    {"type": "event", "name": "speed", "value": 3}, {"type": "event", "name": "speed", "value": True},
    {"type": "event", "name": "speed", "value": [1]}, {"type": "event", "name": "gripper", "value": 5}, {"type": "event", "name": ["go"]}])
def test_messages_that_make_no_sense_are_refused(msg):
    with pytest.raises(protocol.Bad):
        protocol.read(msg)


def test_messages_that_make_sense():
    assert protocol.read({"type": "instruct", "text": " bring\tit "}) == ("instruct", "bring it")
    kind, held, view = protocol.read({"type": "controls", "held": ["up", "forward", "up"], "view": 7})
    assert (kind, held) == ("controls", ("forward", "up")) and view == pytest.approx(7 - 2 * np.pi)
    assert protocol.read({"type": "event", "name": "go", "value": "HALL"}) == ("event", "go", "HALL")
    assert protocol.read({"type": "event", "name": "speed", "value": 2}) == ("event", "speed", 2)


# -- the server ------------------------------------------------------------------------------------------------------------

class FakeWorker:
    """Answers like the robot's process, at once."""

    made: list = []

    def __init__(self, planner_url, stage):
        self.sent, self.box, self.dead = [], queue.Queue(), False
        for m in (("scene", {"stage": stage}), ("status", {"busy": "", "why": ""}), ("ready", {})):
            self.box.put(m)
        FakeWorker.made.append(self)

    def send(self, msg):
        self.sent.append(msg)

    def get(self, timeout):
        return self.box.get(timeout=min(timeout, 0.05))

    def alive(self):
        return not self.dead

    def stop(self, timeout=0):
        self.dead = True


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(FakeWorker, "made", [])
    return FakeWorker


@contextlib.contextmanager
def serving(settings=None, worker=FakeWorker):
    """A running server. Its pages are closed at the end, also when a test fails: the server waits for them."""
    with TestClient(create_app(settings or Settings(), worker)) as c, contextlib.ExitStack() as c.joined:
        yield c


def join(client, hello=None, **kw):
    ws = client.joined.enter_context(client.websocket_connect("/ws", **kw))
    ws.send_json(hello or {"type": "hello"})
    return ws


def until(ws, kind):
    for _ in range(20):
        m = ws.receive_json()
        if m["type"] == kind:
            return m
    raise AssertionError(kind)


def soon(check):
    for _ in range(100):
        if check():
            return True
        time.sleep(0.02)
    return False


def test_one_robot_per_page_and_a_line(fake):
    with serving(Settings(max_robots=1)) as c:
        a = join(c)
        until(a, "ready")
        b = join(c)
        assert until(b, "queue") == {"type": "queue", "position": 1, "robots": 1}
        b.send_json({"type": "instruct", "text": "hello"})
        assert "in line" in until(b, "error")["message"]
        assert c.get("/healthz").json()["waiting"] == 1
        a.close()
        until(b, "ready")
        assert len(fake.made) == 2 and soon(lambda: fake.made[0].dead)


def test_orders_reach_the_robot_and_floods_do_not(fake, monkeypatch):
    monkeypatch.setattr(server, "COMMAND_GAP_S", 30)
    with serving() as c:
        ws = join(c)
        until(ws, "ready")
        ws.send_json({"type": "drive", "on": True})
        for _ in range(400):
            ws.send_json({"type": "controls", "held": ["forward"], "view": 0})
        ws.send_json({"type": "event", "name": "fly"})
        assert until(ws, "error")["code"] == "bad_message"
        sent = fake.made[0].sent
        assert sent[0] == ("drive", True) and sent[1] == ("controls", ("forward",), 0.0) and len(sent) < 120
        ws.send_json({"type": "reset"})
        assert until(ws, "error")["code"] == "too_fast"


def test_a_dead_robot_is_replaced(fake, monkeypatch):
    with serving() as c:
        ws = join(c)
        until(ws, "ready")
        fake.made[0].box.put(("crash", {"error": "boom"}))
        until(ws, "restarting")
        until(ws, "ready")
        assert len(fake.made) == 2


def test_unused_pages_are_closed(fake):
    with serving(Settings(idle_s=0.4)) as c:
        ws = join(c)
        with pytest.raises(WebSocketDisconnect) as e:
            while True:
                ws.receive_json()
        assert e.value.code == server.CLOSE_IDLE
        assert soon(lambda: fake.made[0].dead)


@pytest.mark.parametrize("settings,hello,address,ok", [
    (Settings(), {}, "testclient", True), (Settings(), {}, "10.0.0.7", False), (Settings(public=True), {}, "10.0.0.7", True),
    (Settings(token="0123456789abcdef"), {"token": "0123456789abcdef"}, "10.0.0.7", True),
    (Settings(token="0123456789abcdef"), {"token": "wrong"}, "testclient", False),
    (Settings(token="0123456789abcdef"), {"token": ["x"]}, "testclient", False)])
def test_who_may_come_in(settings, hello, address, ok):
    assert server._allowed(settings, address, hello) is ok
    assert server.is_this_computer("127.0.0.1") and server.is_this_computer("::1") and not server.is_this_computer("192.168.1.4")


def test_another_sites_page_is_refused(fake):
    with serving() as c:
        with pytest.raises(WebSocketDisconnect):
            join(c, headers={"origin": "https://evil.example"}).receive_json()
        ws = join(c, headers={"origin": "http://testserver"})
        until(ws, "ready")


def test_a_page_too_many_is_told_so(fake):
    with serving(Settings(max_robots=1, max_pages=1)) as c:
        until(join(c), "ready")
        with pytest.raises(WebSocketDisconnect) as e:
            join(c).receive_json()
        assert (e.value.code, e.value.reason) == (server.CLOSE_FULL, "full")


def test_settings_that_make_no_sense():
    for bad in ({"token": "short"}, {"stage": 4}, {"max_robots": 0}, {"max_robots": 30}, {"idle_s": 0}):
        with pytest.raises(ValueError):
            Settings(**bad)


def test_files_and_headers(fake):
    with serving() as c:
        r = c.get("/")
        assert r.status_code == 200 and "script-src 'self'" in r.headers["content-security-policy"]
        for name in ("app.js", "style.css", "models/tidybot.glb", "vendor/three/three.module.min.js"):
            assert c.get(f"/static/{name}").status_code == 200, name
        for name in ("../pyproject.toml", "%2e%2e/pyproject.toml", "..%2fpyproject.toml", "nothing.js"):
            assert c.get(f"/static/{name}").status_code == 404, name
        assert all(f.is_file() for f in page_files().values())


def demo_gate():
    """The script that visits the page like people do."""
    spec = importlib.util.spec_from_file_location("demo_gate", server.PROJECT / "scripts" / "demo_gate.py")
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    return gate


@pytest.mark.timeout(120)
def test_the_scripted_visitor_pings_like_the_page(monkeypatch):
    """The server closes a page it has not heard from for 60 s. The demo gate's visitors never pinged: they were cut off in the
    middle of a longer command (H52)."""
    gate = demo_gate()
    page = (server.WEB / "app.js").read_text(encoding="utf-8")
    assert gate.PING_S == int(re.search(r"PING_MS = (\d+)", page)[1]) / 1000 <= server.SILENT_S / 2

    class Mute:
        """A server that never answers."""

        said: list[str] = []

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def send(self, text):
            self.said.append(json.loads(text)["type"])

        def __aiter__(self):
            return self

        async def __anext__(self):
            await asyncio.sleep(60)

    monkeypatch.setattr(gate, "PING_S", 0.01)
    monkeypatch.setattr(gate.websockets, "connect", lambda *_, **__: Mute())
    with pytest.raises(TimeoutError):
        asyncio.run(asyncio.wait_for(gate.Gate(1, 0).visitor("ws://nowhere", None, 0), 0.5))
    assert Mute.said[0] == "hello" and Mute.said.count("ping") > 5


@pytest.mark.timeout(120)
def test_the_scripted_visitor_goes_on_after_a_quick_failure(monkeypatch):
    """The server wants a pause between commands and resets. After a command that failed at once the demo gate pressed Reset too soon,
    got no new house and gave up: one failure looked like two, and that page's other commands were never sent (H55)."""
    gate, gap = demo_gate(), 0.2
    assert gate.GAP_S > server.COMMAND_GAP_S
    monkeypatch.setattr(gate, "GAP_S", gap * gate.GAP_S / server.COMMAND_GAP_S)
    monkeypatch.setattr(gate.limits, "COMMAND_MAX_S", 0)
    house = {"rooms": {r: [0, 0, 1, 1] for r in gate.ROOMS}, "blocks": [], "slots": []}
    refused = {"kind": "refused", "code": "UNKNOWN", "label": "plan", "message": "no", "planner": "service", "seconds": 0.0}

    class Strict:
        """A server that refuses every command at once, for no reason the gate knows, and keeps to its pause."""

        def __init__(self):
            self.answers, self.last = asyncio.Queue(), 0.0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def send(self, text):
            kind, now = json.loads(text)["type"], time.monotonic()
            answers = {"hello": ("scene", "status", "ready"), "reset": ("world",), "instruct": ("result",)}.get(kind, ())
            if kind in ("reset", "instruct"):
                answers, self.last = (("error",), self.last) if now - self.last < gap else (answers, now)
            for answer in answers:
                self.answers.put_nowait({**house, **refused, "type": answer})

        def __aiter__(self):
            return self

        async def __anext__(self):
            await asyncio.sleep(0.002)
            return json.dumps({"type": "state", "blocks": []} if self.answers.empty() else self.answers.get_nowait())

    monkeypatch.setattr(gate.websockets, "connect", lambda *_, **__: Strict())
    visits = gate.Gate(7, 0)
    asyncio.run(gate.everyone(visits, "http://nowhere", None, 1))
    assert visits.done == 7 and "page ended" not in visits.results
    assert not any(r.ok for results in visits.results.values() for r in results)


def test_a_real_robot_behind_the_server():
    with serving(worker=Worker) as c:
        ws = join(c)
        for _ in range(200):
            m = ws.receive_json()
            if m["type"] == "ready":
                break
        ws.send_json({"type": "instruct", "text": "make me tea"})
        for _ in range(200):
            m = ws.receive_json()
            if m["type"] == "result":
                break
        assert m["kind"] == "refused" and m["message"].startswith("Only the red, blue and green blocks")
