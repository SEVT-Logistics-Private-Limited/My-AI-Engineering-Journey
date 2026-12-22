import contextlib
import dataclasses
import importlib.util
import io
import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import anyio
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from pickplace.remote import logs
from pickplace.remote.protocol import (
    CLOSE_BAD_REQUEST, CLOSE_BAD_TOKEN, CLOSE_FORBIDDEN, CLOSE_FULL, CLOSE_RATE_LIMITED, CLOSE_RECLAIMED,
    CLOSE_REPLACED, CLOSE_TIMEOUT, CLOSE_WORKER_CRASHED, unpack_frame,
)
from pickplace.remote.server import (
    MAX_STATES_IN_FLIGHT, address_for_limits, check_exposure, create_app, is_loopback, origin_allowed,
)
from pickplace.remote.worker import WorkerHandle, put_latest

TOKEN = "test-token-0123456789"
PROJECT = Path(__file__).resolve().parents[1]


class FakeWorker:
    """Stands in for the simulation process: a frame and a state every 20 ms; records what it is sent."""

    def __init__(self, task, cfg):
        self.frames, self.states, self.events, self.cameras = queue.Queue(1), queue.Queue(1), queue.Queue(), queue.Queue(1)
        self.received = []
        self.stopped = False
        self._alive = False
        self._halt = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._alive = True
        self._thread.start()

    @property
    def alive(self):
        return self._alive

    def send(self, kind, payload=None):
        self.received.append((kind, payload))

    def stop(self, timeout=3.0):
        self._halt.set()
        self._thread.join(timeout)
        self._alive, self.stopped = False, True

    def crash(self):
        self.events.put(("error", "RuntimeError: boom"))
        self._halt.set()
        self._alive = False

    def kinds(self):
        return [k for k, _ in self.received]

    def inputs(self):
        return [p for k, p in self.received if k == "input"]

    def _run(self):
        self.events.put(("ready", {"task": "fake"}))
        seq = 0
        while not self._halt.wait(0.02):
            seq += 1
            last = max((p.seq for p in self.inputs()), default=0)
            put_latest(self.frames, (seq, last, b"\xff\xd8fake\xff\xd9"))
            put_latest(self.states, {"gripper": "open", "step": seq})
            put_latest(self.cameras, (seq, {"size": [320, 240], "box": None}, b"\xff\xd8cam\xff\xd9"))


@pytest.fixture
def workers():
    made = []

    def factory(task, cfg):
        made.append(FakeWorker(task, cfg))
        return made[-1]

    factory.made = made
    return factory


def remote(cfg, **changes):
    return dataclasses.replace(cfg, remote=dataclasses.replace(cfg.remote, **changes))


# For tests on the real simulation, which can take over 15 s on a slow machine: they don't ping every 2 s as the page
# does, so the server would close them as a dead connection (that rule has its own test, with the fake worker).
PATIENT = {"silence_s": 300.0}


@contextlib.contextmanager
def serve(cfg, worker_factory, **kwargs):
    kwargs.setdefault("housekeeping_s", 0.02)
    with TestClient(create_app(cfg, worker_factory=worker_factory, **kwargs)) as client:
        client.opened = []                      # WebSockets a test opened without "with" and closes itself
        try:
            yield client
        except BaseException:                   # it failed before that: TestClient would wait for them forever
            for ws in reversed(client.opened):
                with contextlib.suppress(Exception):
                    ws.__exit__(None, None, None)
            raise


# ------------------------------------------------------------------ helpers
def recv(ws, timeout):
    """The next server message, or TimeoutError: TestClient's own receive waits forever."""
    async def get():
        with anyio.fail_after(timeout):
            return await ws._send_rx.receive()
    return ws.portal.call(get)


def _until(ws, want, timeout):
    deadline = time.monotonic() + timeout
    while True:
        message = recv(ws, max(0.01, deadline - time.monotonic()))
        found = want(message)
        if found is not None:
            return found
        if message["type"] == "websocket.close":
            raise WebSocketDisconnect(message.get("code", 1000), message.get("reason") or "")


def next_json(ws, type_, timeout=10.0, **match):
    """Skip frames and other messages until a JSON message of ``type_`` with the ``match`` fields."""
    def want(m):
        if m.get("text") is None:
            return None
        msg = json.loads(m["text"])
        return msg if msg["type"] == type_ and all(msg.get(k) == v for k, v in match.items()) else None
    return _until(ws, want, timeout)


def next_frame(ws, timeout=10.0, min_input_seq=0):
    """The next frame (skipping older buffered ones that don't include input ``min_input_seq`` yet)."""
    def want(m):
        if m.get("bytes") is None:
            return None
        frame = unpack_frame(m["bytes"])
        return frame if frame[1] >= min_input_seq else None
    return _until(ws, want, timeout)


def closed_with(ws, timeout=10.0):
    """Read until the server closes: (close code, the error code it sent before closing)."""
    error = [None]

    def want(m):
        if m["type"] == "websocket.close":
            return m.get("code"), error[0]
        if m.get("text") is not None and json.loads(m["text"])["type"] == "error":
            error[0] = json.loads(m["text"])["code"]
        return None
    return _until(ws, want, timeout)


def send(ws, obj):
    ws.send_text(json.dumps(obj))


def hello(ws, token=None, v=1, **extra):
    send(ws, {"v": v, "type": "hello", "token": token, "client": "pytest", **extra})


def sync(ws, t=12345.0):
    """Every message sent before this has been handled once the pong arrives (one task reads them in order)."""
    send(ws, {"type": "ping", "t": t})
    next_json(ws, "pong", t=t)


def wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("condition not reached")
        time.sleep(0.02)


# -------------------------------------------------------------------- tests
def test_health_page_and_security_headers(cfg, workers):
    with serve(cfg, workers) as client:
        r = client.get("/healthz")
        assert r.status_code == 200 and r.json() == {"ok": True, "sessions": 0, "clients": 0}
        page = client.get("/")
        assert page.status_code == 200 and "<canvas" in page.text
        assert "default-src 'self'" in page.headers["content-security-policy"]
        assert page.headers["referrer-policy"] == "no-referrer"
        for asset in ("/app.js", "/style.css"):
            assert client.get(asset).status_code == 200
        assert client.get("/docs").status_code == 404           # no API explorer on a public server


def test_hardening_headers_and_hsts_only_over_https(cfg, workers):
    with serve(cfg, workers) as client:
        page = client.get("/")
        assert page.headers["cross-origin-opener-policy"] == "same-origin"
        assert page.headers["cross-origin-resource-policy"] == "same-origin"
        policy = page.headers["permissions-policy"]
        assert "camera=()" in policy and "microphone=()" in policy and "geolocation=()" in policy
        assert "gamepad" not in policy                          # the page reads game controllers
        assert "strict-transport-security" not in page.headers  # plain HTTP (local): browsers ignore it anyway
        secure = client.get("https://testserver/")              # what the app sees behind the HTTPS ingress
        assert secure.headers["strict-transport-security"] == "max-age=31536000"
        assert client.get("https://testserver/healthz").headers["strict-transport-security"]


def test_controller_gets_frames_and_state_and_a_second_client_watches(cfg, workers):
    with serve(cfg, workers) as client, client.websocket_connect("/ws") as a:
        hello(a)
        assert next_json(a, "role")["role"] == "controller"
        _, _, jpeg = next_frame(a)
        assert jpeg[:2] == b"\xff\xd8"
        assert next_json(a, "state")["gripper"] == "open"
        send(a, {"type": "controls", "seq": 1, "held": ["forward", "up"]})
        with client.websocket_connect("/ws") as b:
            hello(b)
            role = next_json(b, "role")
            assert role["role"] == "spectator" and role["position"] == 1
            assert next_json(a, "role", viewers=1)["role"] == "controller"
            next_frame(b)                                         # spectators see the same video
            send(b, {"type": "controls", "seq": 7, "held": ["down"]})
            send(b, {"type": "event", "seq": 8, "name": "reset"})
            sync(b)
            sync(a)
            inputs = workers.made[0].inputs()
            assert [m.held for m in inputs] == [("forward", "up")]   # nothing from the spectator
            assert client.get("/healthz").json() == {"ok": True, "sessions": 1, "clients": 2}
        assert len(workers.made) == 1                             # one simulation for the room


def test_next_spectator_takes_over_with_a_clean_input_state(cfg, workers):
    with serve(cfg, workers) as client, client.websocket_connect("/ws") as b:
        with client.websocket_connect("/ws") as a:
            hello(a)
            next_json(a, "role", role="controller")
            hello(b)
            next_json(b, "role", role="spectator")
        assert next_json(b, "role", role="controller")["viewers"] == 0
        assert workers.made[0].kinds().count("reset_input") == 1     # its seq numbers start over
        send(b, {"type": "controls", "seq": 1, "held": ["left"]})
        sync(b)
        assert workers.made[0].inputs()[-1].held == ("left",)


def frames_within(ws, seconds):
    """Binary frames that arrive within ``seconds`` (state messages keep flowing meanwhile)."""
    frames, deadline = [], time.monotonic() + seconds
    while (left := deadline - time.monotonic()) > 0:
        try:
            message = recv(ws, left)
        except TimeoutError:
            break
        if message.get("bytes") is not None:
            frames.append(unpack_frame(message["bytes"]))
    return frames


def test_flow_control_keeps_at_most_three_frames_in_flight(cfg, workers):
    with serve(cfg, workers) as client, client.websocket_connect("/ws") as ws:   # the fake worker: 50 fps
        hello(ws, acks=True)
        next_json(ws, "role")
        first = frames_within(ws, 0.5)
        assert len(first) == 3                                    # then it waits for acknowledgements
        send(ws, {"type": "ack", "seq": first[0][0]})
        newer = frames_within(ws, 0.3)
        assert len(newer) == 1 and newer[0][0] > first[-1][0] + 1  # the newest frame, not the next in line
        for frame in (*first[1:], newer[0]):                      # a client that acks keeps them coming
            send(ws, {"type": "ack", "seq": frame[0]})
        flowing, deadline = 0, time.monotonic() + 1.0
        while time.monotonic() < deadline:
            message = recv(ws, 1.0)
            if message.get("bytes") is not None:
                flowing += 1
                send(ws, {"type": "ack", "seq": unpack_frame(message["bytes"])[0]})
        assert flowing >= 10


def states_within(ws, seconds, ack_every=0):
    """(state messages, binary frames) that arrive within ``seconds``; acknowledges states like the page."""
    states, frames, deadline = [], 0, time.monotonic() + seconds
    while (left := deadline - time.monotonic()) > 0:
        try:
            message = recv(ws, left)
        except TimeoutError:
            break
        if message.get("bytes") is not None:
            frames += 1
        elif (msg := json.loads(message["text"]))["type"] == "state":
            states.append(msg)
            if ack_every and len(states) % ack_every == 0:
                send(ws, {"type": "ack", "seq": msg["seq"], "of": "state"})
    return states, frames


def test_a_3d_view_gets_the_scene_first_then_states_and_no_frames(cfg, workers):
    with serve(cfg, workers) as client, client.websocket_connect("/ws") as ws:
        hello(ws, acks=True, view="3d")
        scene = json.loads(recv(ws, 10)["text"])
        assert scene["type"] == "scene" and scene["model"] == "models/panda.glb" and scene["links"][0] == "panda_link0"
        assert next_json(ws, "role")["role"] == "controller"
        states, frames = states_within(ws, 1.0, ack_every=2)
        assert frames == 0 and len(states) >= 20                  # the fake worker: 50 states a second
        seqs = [m["seq"] for m in states]
        assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
        wait_until(lambda: ("watchers", {"video": 0, "3d": 1, "camera": 0}) in workers.made[0].received)


def test_a_3d_view_keeps_at_most_six_states_in_flight(cfg, workers):
    with serve(cfg, workers) as client, client.websocket_connect("/ws") as ws:
        hello(ws, view="3d")
        next_json(ws, "role")
        first, _ = states_within(ws, 0.5)
        assert len(first) == MAX_STATES_IN_FLIGHT                 # then it waits for acknowledgements
        send(ws, {"type": "ack", "seq": first[-1]["seq"], "of": "state"})   # cumulative: all of them
        newer, _ = states_within(ws, 0.3)
        assert newer and newer[0]["seq"] > first[-1]["seq"] + 1    # the newest state, not the next in line
        send(ws, {"type": "ack", "seq": newer[-1]["seq"], "of": "state"})
        flowing, _ = states_within(ws, 1.0, ack_every=2)          # a page that acks keeps them coming
        assert len(flowing) >= 20


def test_the_worker_hears_how_people_watch(cfg, workers):
    with serve(cfg, workers) as client, client.websocket_connect("/ws") as video:
        hello(video)
        next_json(video, "role")
        with client.websocket_connect("/ws") as view3d:
            hello(view3d, view="3d")
            next_json(view3d, "role")
            wait_until(lambda: ("watchers", {"video": 1, "3d": 1, "camera": 0}) in workers.made[0].received)
        wait_until(lambda: workers.made[0].received[-1] == ("watchers", {"video": 1, "3d": 0, "camera": 0}))


def test_static_files_are_compressed_and_keep_the_csp(cfg, workers):
    with serve(cfg, workers) as client:
        js = client.get("/vendor/three/three.module.min.js", headers={"Accept-Encoding": "gzip"})
        assert js.status_code == 200 and js.headers["content-encoding"] == "gzip"
        assert "javascript" in js.headers["content-type"]
        assert "script-src 'self';" in js.headers["content-security-policy"]   # no CDN, no wasm, no eval
        glb = client.get("/models/panda.glb")
        assert glb.status_code == 200 and glb.content[:4] == b"glTF"


def test_a_dropped_driver_gets_the_seat_back_from_the_same_tab(cfg, workers):
    with serve(remote(cfg, resume_grace_s=2.0), workers) as client, client.websocket_connect("/ws") as b:
        with client.websocket_connect("/ws") as a:
            hello(a, resume="tab-a-0123456789abcdef")
            next_json(a, "role", role="controller")
            hello(b, resume="tab-b-0123456789abcdef")
            next_json(b, "role", role="spectator")
        # a dropped: b is told the driver is reconnecting, and still watches
        assert next_json(b, "role", reconnecting=True)["role"] == "spectator"
        with client.websocket_connect("/ws") as a2:
            hello(a2, resume="tab-a-0123456789abcdef")
            next_json(a2, "role", role="controller")
            assert next_json(b, "role", role="spectator").get("reconnecting") is None
            send(a2, {"type": "controls", "seq": 1, "held": ["up"]})   # seq starts over after a reload
            sync(a2)
            assert workers.made[0].inputs()[-1].held == ("up",)
        assert len(workers.made) == 1                                   # the same simulation throughout


def test_the_next_in_line_takes_over_when_the_grace_runs_out(cfg, workers):
    with serve(remote(cfg, resume_grace_s=0.3), workers) as client, client.websocket_connect("/ws") as b:
        with client.websocket_connect("/ws") as a:
            hello(a, resume="tab-a-0123456789abcdef")
            next_json(a, "role", role="controller")
            hello(b)
            next_json(b, "role", role="spectator")
        next_json(b, "role", role="controller", timeout=5)


def test_a_reconnect_from_the_same_tab_replaces_the_stale_connection(cfg, workers):
    with serve(remote(cfg, resume_grace_s=2.0), workers) as client, client.websocket_connect("/ws") as a:
        hello(a, resume="tab-a-0123456789abcdef")
        next_json(a, "role", role="controller")
        with client.websocket_connect("/ws") as a2:                     # e.g. after a Wi-Fi to mobile switch
            hello(a2, resume="tab-a-0123456789abcdef")
            next_json(a2, "role", role="controller")
            assert closed_with(a) == (CLOSE_REPLACED, "replaced")


def test_bad_or_missing_token_is_rejected(cfg, workers):
    with serve(cfg, workers, token=TOKEN) as client:
        for bad in (None, "wrong-token-0123456789", TOKEN + "x"):
            with client.websocket_connect("/ws") as ws:
                hello(ws, token=bad)
                assert closed_with(ws) == (CLOSE_BAD_TOKEN, "bad_token")
        assert workers.made == []                                 # no simulation for a refused client
        with client.websocket_connect("/ws") as ws:
            hello(ws, token=TOKEN)
            assert next_json(ws, "role")["role"] == "controller"


@pytest.mark.parametrize("first,error", [
    ({"type": "ping", "t": 1}, "hello_required"),
    ({"v": 2, "type": "hello"}, "version_mismatch"),
    ("{not json", "invalid_message"),
])
def test_first_message_must_be_a_valid_hello(cfg, workers, first, error):
    with serve(cfg, workers) as client, client.websocket_connect("/ws") as ws:
        ws.send_text(first if isinstance(first, str) else json.dumps(first))
        assert closed_with(ws) == (CLOSE_BAD_REQUEST, error)


def test_hello_timeout_and_bad_room_name(cfg, workers):
    with serve(remote(cfg, hello_timeout_s=0.2), workers) as client:
        with client.websocket_connect("/ws") as ws:
            assert closed_with(ws) == (CLOSE_TIMEOUT, "hello_timeout")
        with client.websocket_connect("/ws?room=Main%20Room") as ws:
            assert closed_with(ws) == (CLOSE_BAD_REQUEST, "bad_room")


def test_bad_messages_are_rejected_and_the_connection_survives(cfg, workers):
    with serve(cfg, workers) as client, client.websocket_connect("/ws") as ws:
        hello(ws)
        next_json(ws, "role")
        ws.send_text("{not json")
        assert next_json(ws, "error")["code"] == "invalid_message"
        ws.send_text(json.dumps({"type": "ping", "t": 1, "pad": "x" * 5000}))
        assert next_json(ws, "error")["code"] == "too_large"
        ws.send_bytes(b"\x00\x01")
        assert next_json(ws, "error")["code"] == "binary_not_allowed"
        send(ws, {"type": "controls", "seq": 1, "held": ["jump"]})
        assert next_json(ws, "error")["code"] == "invalid_message"
        sync(ws, t=7.0)                                           # still connected
        assert workers.made[0].inputs() == []


def test_a_flooding_client_is_cut_off(cfg, workers):
    with serve(cfg, workers) as client, client.websocket_connect("/ws") as ws:
        hello(ws)
        next_json(ws, "role")
        for i in range(400):                                      # far over 50 messages per second
            send(ws, {"type": "ping", "t": i})
        assert closed_with(ws) == (CLOSE_RATE_LIMITED, "rate_limited")


def test_a_silent_connection_is_closed(cfg, workers):
    with serve(cfg, workers, silence_s=0.3) as client, client.websocket_connect("/ws") as ws:
        hello(ws)
        assert closed_with(ws) == (CLOSE_TIMEOUT, "silent")


def test_a_server_without_a_token_refuses_tunnelled_connections(cfg, workers):
    tunnel = {"x-forwarded-for": "8.8.4.4"}                    # what cloudflared, ngrok or Caddy add
    with serve(cfg, workers) as client, client.websocket_connect("/ws", headers=tunnel) as ws:
        assert closed_with(ws) == (CLOSE_BAD_TOKEN, "token_required")
    with serve(cfg, workers, token=TOKEN) as client, client.websocket_connect("/ws", headers=tunnel) as ws:
        hello(ws, token=TOKEN)
        assert next_json(ws, "role")["role"] == "controller"
    with serve(cfg, workers, public=True) as client, client.websocket_connect("/ws", headers=tunnel) as ws:
        hello(ws)
        assert next_json(ws, "role")["role"] == "controller"


def test_cross_site_pages_cannot_connect(cfg, workers):
    with serve(cfg, workers) as client:
        with pytest.raises(WebSocketDisconnect) as exc, \
                client.websocket_connect("/ws", headers={"origin": "https://evil.example"}):
            pass
        assert exc.value.code == CLOSE_FORBIDDEN
        with client.websocket_connect("/ws", headers={"origin": "http://testserver"}) as ws:
            hello(ws)
            assert next_json(ws, "role")["role"] == "controller"


def test_public_mode_passes_control_on_after_the_turn_limit(cfg, workers):
    with serve(remote(cfg, session_limit_s=0.3), workers, public=True) as client, \
            client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        hello(a)
        assert "turn_left_s" in next_json(a, "role", role="controller")
        hello(b)
        next_json(b, "role", role="spectator")
        next_json(b, "role", role="controller", timeout=5)
        assert next_json(a, "role", role="spectator")["position"] == 1
        kinds = workers.made[0].kinds()
        assert kinds.index("reset_input") < kinds.index("new_episode")   # a new turn is a fresh attempt


def test_idle_simulation_stops_and_starts_again_on_demand(cfg, workers):
    with serve(remote(cfg, idle_timeout_s=0.2), workers) as client:
        with client.websocket_connect("/ws") as ws:
            hello(ws)
            next_frame(ws)
        wait_until(lambda: client.get("/healthz").json()["sessions"] == 0)
        wait_until(lambda: workers.made[0].stopped)
        with client.websocket_connect("/ws") as ws:
            hello(ws)
            next_frame(ws)
        assert len(workers.made) == 2


def test_worker_crash_is_reported_and_reconnecting_starts_a_new_one(cfg, workers):
    with serve(cfg, workers) as client:
        with client.websocket_connect("/ws") as ws:
            hello(ws)
            next_frame(ws)
            workers.made[0].crash()
            assert closed_with(ws) == (CLOSE_WORKER_CRASHED, "worker_crashed")
        with client.websocket_connect("/ws") as ws:
            hello(ws)
            next_json(ws, "role", role="controller")
            next_frame(ws)
        assert len(workers.made) == 2


def test_max_sessions_caps_simulations_and_an_empty_room_gives_up_its_slot(cfg, workers):
    with serve(remote(cfg, max_sessions=1), workers) as client:
        with client.websocket_connect("/ws?room=a") as a:
            hello(a)
            next_json(a, "role", role="controller")
            with client.websocket_connect("/ws?room=b") as b:
                hello(b)
                assert closed_with(b) == (CLOSE_FULL, "server_full")
        with client.websocket_connect("/ws?room=b") as b:         # room a is empty: its slot is free
            hello(b)
            next_json(b, "role", role="controller")
        wait_until(lambda: workers.made[0].stopped)
        assert len(workers.made) == 2


def test_a_robot_nobody_has_used_is_handed_to_a_new_visitor_when_all_are_taken(cfg, workers):
    """Every tab has its own room; at the cap, the room unused for ``reclaim_s`` is closed for good (4410, the page
    does not retry) and the newcomer gets its slot. A room in use is never taken: the newcomer waits (4503)."""
    with serve(remote(cfg, max_sessions=1, reclaim_s=0.3), workers) as client:
        with client.websocket_connect("/ws?room=a") as a:
            hello(a)
            next_json(a, "role", role="controller")
            for seq in range(1, 6):                               # driving: in use
                send(a, {"type": "controls", "seq": seq, "held": ["up"]})
                time.sleep(0.1)
            with client.websocket_connect("/ws?room=b") as b:
                hello(b)
                assert closed_with(b) == (CLOSE_FULL, "server_full")
            for seq in range(6, 12):                              # heartbeats with nothing held: not use
                send(a, {"type": "controls", "seq": seq, "held": []})
                time.sleep(0.07)
            with client.websocket_connect("/ws?room=b") as b:
                hello(b)
                assert closed_with(a) == (CLOSE_RECLAIMED, "reclaimed")
                next_json(b, "role", role="controller")
        wait_until(lambda: workers.made[0].stopped)
        assert len(workers.made) == 2


def test_the_page_asks_for_a_private_room_per_tab_and_does_not_retry_once_handed_on():
    page = (PROJECT / "web" / "app.js").read_text()
    assert 'query.get("room") ?? privateRoom()' in page and "4410" in page
    assert CLOSE_RECLAIMED == 4410


def test_viewer_cap(cfg, workers):
    with serve(remote(cfg, max_viewers=1), workers) as client, client.websocket_connect("/ws") as a, \
            client.websocket_connect("/ws") as b, client.websocket_connect("/ws") as c:
        for ws in (a, b):
            hello(ws)
            next_json(ws, "role")
        hello(c)
        assert closed_with(c) == (CLOSE_FULL, "room_full")


def test_one_address_can_hold_only_a_few_connections(cfg, workers):
    with serve(remote(cfg, max_conns_per_ip=2), workers) as client:
        with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
            for ws in (a, b):
                hello(ws)
                next_json(ws, "role")
            with client.websocket_connect("/ws") as c:          # refused before its hello: retries later
                assert closed_with(c) == (CLOSE_FULL, "too_many_connections")
        server = client.app.state.server
        wait_until(lambda: not server._conns_by_peer)           # every way out gives the slot back
        with client.websocket_connect("/ws") as d:
            hello(d)
            assert next_json(d, "role")["role"] == "controller"


@pytest.mark.parametrize("peer,headers,key", [
    ("8.8.4.4", {}, "8.8.4.4"),                              # direct, public
    ("172.17.0.1", {}, "172.17.0.1"),                                # direct, private (docker run -p, a LAN)
    ("8.8.4.4", {"x-forwarded-for": "8.8.4.4"}, "8.8.4.4"),   # trusted proxy: uvicorn resolved it
    ("100.100.0.4", {"x-forwarded-for": "8.8.4.4"}, None),       # untrusted proxy: its own address, so no cap
    ("?", {"x-forwarded-for": "8.8.4.4"}, None),
])
def test_the_per_address_cap_counts_the_client_never_the_proxy(peer, headers, key):
    assert address_for_limits(peer, headers) == key


def test_an_untrusted_proxy_turns_the_cap_off_instead_of_sharing_it(cfg, workers):
    via_proxy = {"x-forwarded-for": "8.8.4.4"}                   # TestClient's peer is not an address
    with serve(remote(cfg, max_conns_per_ip=1), workers, token=TOKEN) as client, \
            client.websocket_connect("/ws", headers=via_proxy) as a, \
            client.websocket_connect("/ws", headers=via_proxy) as b:
        for ws in (a, b):
            hello(ws, token=TOKEN)
            next_json(ws, "role")
        assert client.app.state.server._warned_untrusted_proxy


def test_logs_are_json_lines_without_the_token(cfg, workers):
    stream = io.StringIO()
    saved = (list(logs.log.handlers), logs.log.level, logs.log.propagate)
    logs.setup_logging(stream=stream)
    try:
        with serve(cfg, workers, token=TOKEN) as client:
            with client.websocket_connect("/ws") as ws:
                hello(ws, token="wrong-token-0123456789")
                closed_with(ws)
            with client.websocket_connect("/ws") as ws:
                hello(ws, token=TOKEN)
                next_frame(ws)
    finally:
        logs.log.handlers[:], logs.log.level, logs.log.propagate = saved
    records = [json.loads(line) for line in stream.getvalue().splitlines()]
    events = [r["event"] for r in records]
    for event in ("server_start", "refused", "session_start", "worker_start", "connect", "disconnect", "server_stop"):
        assert event in events, event
    assert TOKEN not in stream.getvalue() and "wrong-token" not in stream.getvalue()
    assert all({"ts", "level", "event"} <= set(r) for r in records)


def test_end_to_end_with_the_real_simulation(cfg):
    """The plan's done-when, with the real worker process: role, frames, state, controls take effect.

    A new simulation starts with the AI driving ("Watch the AI"): the first move takes over."""
    with serve(remote(cfg, frame_size=[96, 72]), WorkerHandle, **PATIENT) as client, \
            client.websocket_connect("/ws") as ws:
        hello(ws)
        assert next_json(ws, "role")["role"] == "controller"
        _, _, jpeg = next_frame(ws, timeout=60)                   # the first frame waits for the process to start
        assert jpeg[:2] == b"\xff\xd8" and jpeg[-2:] == b"\xff\xd9"
        assert next_json(ws, "state")["driver"] == "ai"
        send(ws, {"type": "controls", "seq": 1, "held": ["up"]})
        next_json(ws, "state", driver="human", timeout=10)
        send(ws, {"type": "event", "seq": 2, "name": "toggle_gripper"})
        state = next_json(ws, "state", gripper="closed", timeout=10)
        assert state["driver"] == "human" and "dist_to_goal" in state
        for seq in range(3, 13):
            send(ws, {"type": "controls", "seq": seq, "held": ["up"]})
            time.sleep(0.05)
        _, last_input_seq, _ = next_frame(ws, min_input_seq=3)   # frames carry the newest input they include
        assert 3 <= last_input_seq <= 12


# ---------------------------------------------------------------- exposure
@pytest.mark.parametrize("host,token,public,ok", [
    ("127.0.0.1", None, False, True),
    ("localhost", None, False, True),
    ("::1", None, False, True),
    ("0.0.0.0", None, False, False),
    ("192.168.1.20", None, False, False),
    ("0.0.0.0", TOKEN, False, True),
    ("0.0.0.0", None, True, True),
    ("127.0.0.1", "short", False, False),
])
def test_exposure_rules(host, token, public, ok):
    if ok:
        check_exposure(host, token, public)
    else:
        with pytest.raises(ValueError):
            check_exposure(host, token, public)


def test_loopback_and_origin_rules():
    assert is_loopback("127.0.0.1") and is_loopback("localhost") and is_loopback("::1")
    assert not is_loopback("0.0.0.0") and not is_loopback("example.com")
    assert origin_allowed(None, "127.0.0.1:8000")
    assert origin_allowed("http://192.168.1.5:8000", "192.168.1.5:8000")
    assert origin_allowed("https://demo.example.com", "demo.example.com")
    assert not origin_allowed("https://evil.example", "demo.example.com")
    assert not origin_allowed("null", "demo.example.com")


def test_create_app_rejects_a_short_token_and_an_unknown_task(cfg, workers):
    with pytest.raises(ValueError):
        create_app(cfg, token="short", worker_factory=workers)
    with pytest.raises(ValueError):
        create_app(cfg, task="juggle", worker_factory=workers)


def test_container_entry_point_builds_the_app_from_the_environment(monkeypatch):
    import pickplace.remote.server as server

    monkeypatch.setenv("TELEOP_TOKEN", TOKEN)
    monkeypatch.setenv("TELEOP_TASK", "lift")
    saved = (list(logs.log.handlers), logs.log.level, logs.log.propagate)   # app_from_env sets up JSON logs
    server._env_app.cache_clear()
    try:
        app = server.app                                          # what `uvicorn ...server:app` loads
        assert app is server.app and app.state.server.task == "lift"
    finally:
        server._env_app.cache_clear()
        logs.log.handlers[:], logs.log.level, logs.log.propagate = saved
    monkeypatch.delenv("TELEOP_TOKEN")
    with pytest.raises(ValueError, match="without a token"):     # in a container: a token or public mode
        server.app_from_env()
    with pytest.raises(AttributeError):
        server.no_such_thing  # noqa: B018


def test_serve_script_knows_when_it_runs_in_wsl(tmp_path):
    spec = importlib.util.spec_from_file_location("serve_remote", PROJECT / "scripts" / "serve_remote.py")
    serve_remote = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(serve_remote)
    wsl, linux = tmp_path / "wsl", tmp_path / "linux"
    wsl.write_text("Linux version 5.15.167.4-microsoft-standard-WSL2 (root@1234) (gcc 11.2.0) #1 SMP")
    linux.write_text("Linux version 6.8.0-45-generic (buildd@lcy02-amd64-075) (gcc 13.2.0) #45-Ubuntu SMP")
    assert serve_remote.running_in_wsl(str(wsl))                  # its 172.x address is private: hint at a tunnel
    assert not serve_remote.running_in_wsl(str(linux))
    assert not serve_remote.running_in_wsl(str(tmp_path / "missing"))


def test_serve_script_refuses_a_network_bind_without_a_token():
    env = {k: v for k, v in os.environ.items() if k != "TELEOP_TOKEN"}
    out = subprocess.run([sys.executable, str(PROJECT / "scripts" / "serve_remote.py"), "--host", "0.0.0.0"],
                         capture_output=True, text=True, env=env, timeout=60)
    assert out.returncode != 0 and "without a token" in out.stderr


# ------------------------------------------------------------ "Watch the AI"
def next_camera(ws, timeout=5.0):
    from pickplace.remote.protocol import unpack_camera

    def want(m):
        data = m.get("bytes")
        return unpack_camera(data) if data is not None and data[0] == 0x02 else None
    return _until(ws, want, timeout)


def test_robot_camera_frames_go_only_to_pages_that_ask(cfg, workers):
    with serve(cfg, workers) as client, client.websocket_connect("/ws") as asks, \
            client.websocket_connect("/ws") as other:
        hello(asks, acks=True, view="3d")
        hello(other, acks=True, view="3d")
        next_json(other, "role")
        send(asks, {"type": "camera", "on": True})
        wait_until(lambda: ("watchers", {"video": 0, "3d": 2, "camera": 1}) in workers.made[0].received)
        seqs = []
        for _ in range(5):
            seq, overlay, jpeg = next_camera(asks)
            assert overlay == {"size": [320, 240], "box": None} and jpeg == b"\xff\xd8cam\xff\xd9"
            send(asks, {"type": "ack", "seq": seq, "of": "camera"})
            seqs.append(seq)
        assert seqs == sorted(set(seqs))                                  # newest only, never repeated
        deadline = time.monotonic() + 0.5
        while time.monotonic() < deadline:                                # the other page: states, never camera frames
            message = recv(other, 1.0)
            assert message.get("bytes") is None
            if message.get("text") and json.loads(message["text"])["type"] == "state":
                send(other, {"type": "ack", "seq": json.loads(message["text"])["seq"], "of": "state"})
        send(asks, {"type": "camera", "on": False})
        wait_until(lambda: workers.made[0].received[-1] == ("watchers", {"video": 0, "3d": 2, "camera": 0}))


def test_robot_camera_frames_wait_for_acks(cfg, workers):
    with serve(cfg, workers) as client, client.websocket_connect("/ws") as ws:
        hello(ws, acks=True, view="3d")
        send(ws, {"type": "camera", "on": True})
        got, deadline = 0, time.monotonic() + 1.0                         # never acknowledged: two, then nothing
        while time.monotonic() < deadline:
            message = recv(ws, 1.0)
            if message.get("bytes") is not None and message["bytes"][0] == 0x02:
                got += 1
            elif message.get("text") and json.loads(message["text"])["type"] == "state":
                send(ws, {"type": "ack", "seq": json.loads(message["text"])["seq"], "of": "state"})
        assert got == 2
