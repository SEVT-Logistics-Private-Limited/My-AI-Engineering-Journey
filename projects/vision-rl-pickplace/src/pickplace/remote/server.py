"""FastAPI server: the web page, ``/healthz`` and the ``/ws`` control socket.

A room is one simulation worker process plus the people connected to it. The
first person in controls; later arrivals watch and take over in turn
(``sessions.Room``). ``/ws?room=<name>`` picks the room ("main" by default);
the page asks for a private room per browser tab, so every visitor gets their
own simulation, up to ``remote.max_sessions`` at once. When all are in use, a
new visitor gets the slot of a room nobody is in, else of one nobody has
driven or instructed for ``remote.reclaim_s`` (its page is told and stays
closed), else is refused as full and the page retries by itself.

Each connection has two tasks:
    receive: parse with pydantic -> controller input goes to the worker,
             spectator input is ignored, pings are answered
    send:    queued JSON messages first, then the newest frame and state;
             a client that acknowledges frames gets at most ``MAX_IN_FLIGHT``
             unacknowledged ones, so a slow link means fewer frames, not lag.
             A 3D view gets no frames: it draws the scene from the poses in
             each state, and acknowledges states (``MAX_STATES_IN_FLIGHT``)

Nothing blocks the event loop: one bridge thread per room reads the worker's
queues and hands items to the loop with ``call_soon_threadsafe``, and stopping
a worker (joining a process) runs in a thread. Only a connection's send task
writes to its socket.

Instructions (``instruct``, controller only): the server asks the planner service over HTTP without
blocking (``planning.client``, 5 s, then the built-in fallback planner), checks the plan (``planning.validate``,
``planning.ground``), tells the room, and hands it to the simulation worker, whose step events it relays.

Security: localhost by default and a token whenever the bind address isn't
(``check_exposure``), an Origin check against cross-site pages, a rate limit
and size cap per client, and a protocol of control names only.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import functools
import hmac
import ipaddress
import itertools
import logging
import math
import os
import queue
import re
import threading
import time
from collections import Counter, deque
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, WebSocket
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from ..config import Config, load_config
from ..planning.client import PlannerClient, PlanResult
from ..planning.ground import GroundingError, ground_plan
from ..planning.spec import PlannerRejected, PlanRequest, step_text
from ..planning.validate import PlanProblem, validate_plan
from ..teleop import SIMS, resolve_renderer, scene_description
from ..zones import Zone, zones_from_config
from .logs import log_event, setup_logging
from .protocol import (
    CLOSE_BAD_REQUEST, CLOSE_BAD_TOKEN, CLOSE_FORBIDDEN, CLOSE_FULL, CLOSE_RATE_LIMITED, CLOSE_RECLAIMED,
    CLOSE_REPLACED, CLOSE_TIMEOUT, CLOSE_WORKER_CRASHED, AckMsg, CameraMsg, ControlsMsg, EventMsg, HelloMsg,
    InstructMsg, PingMsg, ProtocolError,
    episode_end_msg, error_msg, pack_camera, pack_frame, parse_client_message, plan_error_msg, plan_msg,
    plan_wait_msg, pong_msg, raw_msg, role_msg, scene_msg, state_msg,
)
from .sessions import CONTROLLER, REPLACED, Room, RoomFull, TokenBucket
from .worker import WorkerHandle

WEB_DIR = Path(__file__).resolve().parents[3] / "web"
DEFAULT_ROOM = "main"
ROOM_NAME = re.compile(r"[a-z0-9-]{1,32}")
MIN_TOKEN_CHARS = 16
HOUSEKEEPING_S = 0.25      # turn rotation, crash and idle checks
SILENCE_S = 15.0           # the page pings every 2 s; this much silence means a dead connection
# Browser features the page never uses, switched off. The gamepad stays allowed: the page reads controllers.
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
BRIDGE_WAIT_S = 0.005      # states and events wait at most this long (a 3D-only room has no frames to wake it)
MAX_OUTBOX = 64            # queued JSON messages before a client counts as too slow
# Frames sent but not yet acknowledged, per client (with "acks"). Three covers a 250 ms round trip at
# 12 fps; measured through scripts/slow_link.py, 3 beat 2 on both a 1.6 Mbit/s, 150 ms link (300 vs
# 370 ms delay) and a 0.4 Mbit/s, 300 ms one (710 vs 760 ms). Without acks the latter's delay grew
# without bound (pings took 22 s after 45 s).
MAX_IN_FLIGHT = 3
# States sent to a 3D view but not yet acknowledged: 250 ms of them at 24 Hz. The page acknowledges
# every second state (cumulatively), so a fast link never waits; a slow one skips states, never lags.
MAX_STATES_IN_FLIGHT = 6
# Robot-camera frames ("Watch the AI" inset, a few per second) sent but not yet acknowledged.
MAX_CAMERAS_IN_FLIGHT = 2
MAX_LOGGED_BAD = 5         # bad messages logged per connection; the rest are only counted
WS_MAX_SIZE = 65_536       # uvicorn drops bigger frames before they reach the parser


class WorkerLike(Protocol):
    """What the server needs from a worker (``WorkerHandle``, or a fake in tests)."""

    frames: Any
    states: Any
    events: Any
    # Optional: ``cameras``, the AI's camera frames (``WorkerHandle`` has it; a fake may not).

    def start(self) -> None: ...
    @property
    def alive(self) -> bool: ...
    def send(self, kind: str, payload: Any = None) -> None: ...
    def stop(self, timeout: float = 3.0) -> None: ...


WorkerFactory = Callable[[str, Config], WorkerLike]


class Full(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# ------------------------------------------------------------------- exposure
def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_exposure(host: str, token: str | None, public: bool) -> None:
    """Refuse configurations that would put an open control socket on a network."""
    if token is not None and len(token) < MIN_TOKEN_CHARS:
        raise ValueError(f"the token must be at least {MIN_TOKEN_CHARS} characters; generate one with\n"
                         "  python -c \"import secrets; print(secrets.token_urlsafe(24))\"")
    if not is_loopback(host) and token is None and not public:
        raise ValueError(f"refusing to listen on {host} without a token. Set TELEOP_TOKEN (generate one with\n"
                         "  python -c \"import secrets; print(secrets.token_urlsafe(24))\")\n"
                         "or run in public mode (--public): no token, but turn limits and a waiting room")


def origin_allowed(origin: str | None, host: str | None) -> bool:
    """Browsers send Origin on every WebSocket handshake; only this site's own page may connect.

    Scripts and tests send no Origin; they still need the token when one is set.
    """
    if origin is None:
        return True
    return bool(host) and urlsplit(origin).netloc.lower() == host.lower()


PROXY_HEADERS = ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-real-ip", "cf-connecting-ip", "true-client-ip")


def proxied(headers: Any) -> bool:
    """The request came through a proxy or tunnel (Azure ingress, Cloudflare Tunnel, ngrok, Tailscale...)."""
    return any(h in headers for h in PROXY_HEADERS)


def address_for_limits(peer: str, headers: Any) -> str | None:
    """The address the per-address cap counts, or None when the real client's address is unknown.

    Behind a trusted proxy uvicorn has already put the client's public address in ``peer``. A
    private ``peer`` on a proxied request means the proxy was not trusted (FORWARDED_ALLOW_IPS
    not set for it): every visitor would share the proxy's address, so the cap is skipped rather
    than shared. A direct connection (no proxy headers) is always counted by its own address.
    """
    if not proxied(headers):
        return peer
    try:
        return peer if ipaddress.ip_address(peer).is_global else None
    except ValueError:
        return None


def _payload(message: dict[str, Any]) -> str | bytes:
    text = message.get("text")
    return text if text is not None else (message.get("bytes") or b"")


# -------------------------------------------------------------------- pieces
class Client:
    """One browser connection. Only its send task writes to the socket."""

    def __init__(self, cid: str, ws: WebSocket, peer: str, bucket: TokenBucket, acks: bool = False,
                 view: str = "video"):
        self.id, self.ws, self.peer, self.bucket, self.acks, self.view = cid, ws, peer, bucket, acks, view
        self.frames_acked = 0
        self.states_in_flight: deque[int] = deque()   # 3D view: seqs of states sent, not yet acknowledged
        self.camera_on = False                         # it asked for the AI's camera frames (the page's inset)
        self.sent_camera = self.cameras_sent = self.cameras_acked = 0
        self.states_sent = self.period_states = 0
        self.role: str | None = None
        self.outbox: deque[str] = deque()
        self.wake = asyncio.Event()
        self.close_code: int | None = None
        self.close_reason = ""
        self.connected_at = self.last_rx = time.monotonic()
        self.sent_frame = self.sent_state = 0       # room counters already sent
        self.frames_sent = self.frames_skipped = 0
        self.period_sent = self.period_skipped = 0  # since the last metrics line
        self.inputs = self.ignored = self.dropped = self.bad = 0
        self.report: dict[str, float] = {}          # the page's own measurements, from its pings
        self.last_instruct = float("-inf")          # when it last sent an instruction (monotonic)

    @property
    def closing(self) -> bool:
        return self.close_code is not None

    def push(self, text: str) -> None:
        if self.closing:
            return
        if len(self.outbox) >= MAX_OUTBOX:
            self.close(CLOSE_RATE_LIMITED, "too_slow")
            return
        self.outbox.append(text)
        self.wake.set()

    def close(self, code: int, reason: str) -> None:
        """Send an error naming ``reason``, then close. The send task does both, in order."""
        if self.closing:
            return
        self.outbox.append(error_msg(reason))
        self.close_code, self.close_reason = code, reason
        self.wake.set()


class Bridge(threading.Thread):
    """Moves a worker's queue items onto the event loop, so the loop never waits on a pipe."""

    def __init__(self, worker: WorkerLike, loop: asyncio.AbstractEventLoop, deliver: Callable[[list], None],
                 name: str):
        super().__init__(name=name, daemon=True)
        self.worker, self.loop, self.deliver = worker, loop, deliver
        self.halt = threading.Event()

    def run(self) -> None:
        w = self.worker
        while not self.halt.is_set():
            items: list[tuple[str, Any]] = []
            try:
                with contextlib.suppress(queue.Empty):
                    items.append(("frame", w.frames.get(timeout=BRIDGE_WAIT_S)))
                for kind, q in (("state", w.states), ("event", w.events), ("camera", getattr(w, "cameras", None))):
                    while q is not None:
                        try:
                            items.append((kind, q.get_nowait()))
                        except queue.Empty:
                            break
            except (OSError, ValueError, EOFError):     # queues closed under us: the worker is gone
                return
            if items:
                try:
                    self.loop.call_soon_threadsafe(self.deliver, items)
                except RuntimeError:                    # the loop has shut down
                    return


class LiveRoom:
    """A ``sessions.Room`` plus its connections, worker and newest frame and state."""

    def __init__(self, name: str, members: Room):
        self.name, self.members = name, members
        self.clients: dict[str, Client] = {}
        self.worker: WorkerLike | None = None
        self.bridge: Bridge | None = None
        self.generation = 0                    # bumped per worker; late items from an old one are dropped
        self.frame: bytes | None = None
        self.frame_no = 0                      # frames received from the worker (any generation)
        self.state_text: str | None = None
        self.state_no = 0
        self.camera: bytes | None = None       # the AI camera's newest frame, packed
        self.camera_no = 0
        self.worker_error: str | None = None
        self.worker_started = 0.0
        self.metrics_t = time.monotonic()
        self.created = time.monotonic()
        self.last_active = self.created        # a person's last move, grip or instruction (not the AI's)
        self.retired = False
        self.outcomes: dict[str, int] = {}
        self.watchers_sent: dict[str, int] | None = None  # last counts told to the worker (it renders only for video)
        self.planning = False                  # an instruction is with the planner right now
        self.plan_log: list[str] = []          # the newest plan's messages, for people who join while it runs

    def send_to_worker(self, kind: str, payload: Any = None) -> None:
        if self.worker is None:
            return
        with contextlib.suppress(ValueError, OSError):     # queue closed: the worker is being stopped
            self.worker.send(kind, payload)

    def broadcast(self, text: str) -> None:
        for c in self.clients.values():
            c.push(text)

    def announce_plan(self, text: str, final: bool = False) -> None:
        """A plan message for everyone in the room. Kept for whoever joins while the plan runs; the plan's end
        (``final``: done, failed, refused) clears the log, so nobody is shown a stale plan from before they came."""
        self.plan_log = [] if final else (self.plan_log + [text])[-64:]
        self.broadcast(text)


def _halt(worker: WorkerLike, bridge: Bridge | None) -> None:
    """Blocking: stop the bridge first (it reads the worker's queues), then the worker."""
    if bridge is not None:
        bridge.halt.set()
        bridge.join(timeout=1.0)
    worker.stop()


# -------------------------------------------------------------------- server
class RemoteServer:
    def __init__(self, cfg: Config, task: str, token: str | None, public: bool, worker_factory: WorkerFactory,
                 housekeeping_s: float = HOUSEKEEPING_S, silence_s: float = SILENCE_S,
                 planner: PlannerClient | None = None):
        if task not in SIMS:
            raise ValueError(f"unknown task {task!r}; use one of {sorted(SIMS)}")
        if token is not None and len(token) < MIN_TOKEN_CHARS:
            raise ValueError(f"the token must be at least {MIN_TOKEN_CHARS} characters")
        self.cfg, self.rcfg, self.task, self.public = cfg, cfg.remote, task, public
        self._token = token.encode() if token else None
        self._worker_factory = worker_factory
        self._housekeeping_s, self._silence_s = housekeeping_s, silence_s
        self.rooms: dict[str, LiveRoom] = {}
        self.scene_text = scene_msg(scene_description(cfg, task))   # static: sent first to every connection
        self._ids = itertools.count(1)
        self._conns_by_peer: Counter[str] = Counter()     # open connections per address
        self._warned_untrusted_proxy = False
        self._stopping: set[asyncio.Task] = set()
        self._housekeeper: asyncio.Task | None = None
        # Instructions: the planner is another service (its URL is in the environment, never in the config).
        pc = cfg.planning
        self.planner = planner or PlannerClient(os.environ.get(pc.url_env) or None, timeout_s=pc.timeout_s,
                                                slow_after_s=pc.slow_after_s)
        self.zones: dict[str, Zone] = zones_from_config(cfg) if task == "place" else {}
        self._plans: set[asyncio.Task] = set()
        self._waking: asyncio.Task | None = None              # a planner wake-up in flight
        self._woke_at = -math.inf

    # ------------------------------------------------------------- lifecycle
    async def startup(self) -> None:
        # Settle teleop.renderer "auto" now, in a thread: the EGL probe takes a second (then it is cached).
        renderer = await asyncio.to_thread(resolve_renderer, self.cfg.teleop.renderer)
        self.cfg = self.cfg.replace(teleop=dataclasses.replace(self.cfg.teleop, renderer=renderer))
        self._housekeeper = asyncio.create_task(self._housekeeping())
        log_event("server_start", task=self.task, public=self.public, token=self._token is not None,
                  max_sessions=self.rcfg.max_sessions, renderer=renderer,
                  planner="configured" if self.planner.url else "none (fallback planner)")

    async def shutdown(self) -> None:
        if self._housekeeper is not None:
            self._housekeeper.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._housekeeper
        for room in list(self.rooms.values()):
            for c in room.clients.values():
                c.close(1001, "server_shutdown")
            self._retire(room, "shutdown")
        for task in list(self._plans):
            task.cancel()
        if self._waking is not None:
            self._waking.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._waking
        if self._stopping or self._plans:
            await asyncio.gather(*list(self._stopping), *list(self._plans), return_exceptions=True)
        await self.planner.aclose()
        log_event("server_stop")

    def health(self) -> dict[str, Any]:
        ok = self._housekeeper is not None and not self._housekeeper.done()
        return {"ok": ok, "sessions": sum(r.worker is not None for r in self.rooms.values()),
                "clients": sum(len(r.clients) for r in self.rooms.values())}

    # ------------------------------------------------------------ connection
    async def handle(self, ws: WebSocket) -> None:
        origin, host = ws.headers.get("origin"), ws.headers.get("host")
        peer = ws.client.host if ws.client else "?"
        if not origin_allowed(origin, host):
            log_event("refused", level=logging.WARNING, reason="origin", origin=origin, host=host, peer=peer)
            await ws.close(code=CLOSE_FORBIDDEN)          # before accepting: the browser gets a plain 403
            return
        await ws.accept()
        # One address cannot hold every slot (the waiting line, viewers, a session) by opening many pages.
        # Counted before the handshake, so connections that never say hello count too.
        key = address_for_limits(peer, ws.headers)
        if key is None and not self._warned_untrusted_proxy:
            self._warned_untrusted_proxy = True
            log_event("proxy_untrusted", level=logging.WARNING, peer=peer,
                      detail="proxied connections arrive from a private address: set FORWARDED_ALLOW_IPS to the "
                             "proxy's addresses; until then the per-address cap is off")
        if key is not None and self._conns_by_peer[key] >= self.rcfg.max_conns_per_ip:
            await self._refuse(ws, peer, CLOSE_FULL, "too_many_connections",
                               f"at most {self.rcfg.max_conns_per_ip} open pages from one address")
            return
        if key is not None:
            self._conns_by_peer[key] += 1
        try:
            await self._serve(ws, peer)
        finally:
            if key is not None:
                self._conns_by_peer[key] -= 1
                if self._conns_by_peer[key] <= 0:
                    del self._conns_by_peer[key]

    async def _serve(self, ws: WebSocket, peer: str) -> None:
        if self._token is None and not self.public and proxied(ws.headers):
            # Bound to localhost without a token, but a tunnel is making it public: refuse, don't expose.
            await self._refuse(ws, peer, CLOSE_BAD_TOKEN, "token_required",
                               "reached through a proxy or tunnel: start the server with TELEOP_TOKEN set")
            return
        room_name = ws.query_params.get("room", DEFAULT_ROOM)
        if not ROOM_NAME.fullmatch(room_name):
            await self._refuse(ws, peer, CLOSE_BAD_REQUEST, "bad_room", "room names are 1-32 of a-z, 0-9 and -")
            return
        hello = await self._handshake(ws, peer)
        if hello is None:
            return
        client = Client(f"c{next(self._ids)}", ws, peer, TokenBucket(self.rcfg.max_msgs_per_s), acks=hello.acks,
                        view=hello.view)
        client.push(self.scene_text)                       # before the role: a 3D view starts loading at once
        try:
            room = self._join(room_name, client, hello.resume)
        except Full as exc:
            await self._refuse(ws, peer, CLOSE_FULL, exc.code)
            return
        for text in room.plan_log:                         # a plan already running (or just finished): catch up
            client.push(text)
        log_event("connect", room=room.name, client=client.id, peer=peer, ua=hello.client, role=client.role,
                  view=client.view)
        sender = asyncio.create_task(self._send_loop(room, client))
        reason = "error"
        try:
            reason = await self._receive_loop(room, client)
        except Exception:                                  # one bad connection must not take others down
            log_event("connection_error", level=logging.ERROR, exc_info=True, room=room.name, client=client.id)
        finally:                                           # no awaits here: this may run while cancelled
            sender.cancel()
            self._leave(room, client)
            log_event("disconnect", room=room.name, client=client.id, reason=client.close_reason or reason,
                      seconds=round(time.monotonic() - client.connected_at, 1), frames_sent=client.frames_sent,
                      frames_skipped=client.frames_skipped, states_sent=client.states_sent,
                      cameras_sent=client.cameras_sent, inputs=client.inputs,
                      ignored=client.ignored, dropped=client.dropped, bad_messages=client.bad)

    async def _refuse(self, ws: WebSocket, peer: str, close_code: int, error: str, detail: str = "") -> None:
        log_event("refused", level=logging.WARNING, reason=error, peer=peer)
        with contextlib.suppress(Exception):               # the peer may already be gone
            await ws.send_text(error_msg(error, detail))
            await ws.close(code=close_code)

    async def _handshake(self, ws: WebSocket, peer: str) -> HelloMsg | None:
        try:
            message = await asyncio.wait_for(ws.receive(), timeout=self.rcfg.hello_timeout_s)
        except asyncio.TimeoutError:
            await self._refuse(ws, peer, CLOSE_TIMEOUT, "hello_timeout")
            return None
        if message["type"] == "websocket.disconnect":
            return None
        try:
            msg = parse_client_message(_payload(message), self.rcfg.max_msg_bytes)
        except ProtocolError as exc:
            await self._refuse(ws, peer, CLOSE_BAD_REQUEST, exc.code, exc.detail)
            return None
        if not isinstance(msg, HelloMsg):
            await self._refuse(ws, peer, CLOSE_BAD_REQUEST, "hello_required", "the first message must be a hello")
            return None
        if self._token is not None and not hmac.compare_digest((msg.token or "").encode(), self._token):
            await self._refuse(ws, peer, CLOSE_BAD_TOKEN, "bad_token")
            return None
        return msg

    async def _receive_loop(self, room: LiveRoom, client: Client) -> str:
        ws, r = client.ws, self.rcfg
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                return f"closed_by_client:{message.get('code', 1000)}"
            client.last_rx = time.monotonic()
            if client.closing:
                continue
            if not client.bucket.take():
                client.dropped += 1
                if client.dropped >= r.max_msgs_per_s:     # a whole second's worth over the limit
                    client.close(CLOSE_RATE_LIMITED, "rate_limited")
                continue
            try:
                msg = parse_client_message(_payload(message), r.max_msg_bytes)
            except ProtocolError as exc:                   # rejected and logged; the connection survives
                client.bad += 1
                if client.bad <= MAX_LOGGED_BAD:
                    log_event("bad_message", level=logging.WARNING, room=room.name, client=client.id,
                              code=exc.code, detail=exc.detail[:200])
                client.push(error_msg(exc.code, exc.detail))
                continue
            if client.role == CONTROLLER and (isinstance(msg, (InstructMsg, EventMsg))
                                              or (isinstance(msg, ControlsMsg) and msg.held)):
                room.last_active = time.monotonic()
            if isinstance(msg, InstructMsg):
                self._instruct(room, client, msg.text)
            elif isinstance(msg, CameraMsg):
                if msg.on != client.camera_on:
                    client.camera_on = msg.on
                    self._update_watchers(room)
                    client.wake.set()                      # the newest camera frame, at once
            elif isinstance(msg, AckMsg):
                if msg.of == "camera":
                    if client.cameras_acked < client.cameras_sent:
                        client.cameras_acked += 1
                        client.wake.set()
                elif msg.of == "state":                    # cumulative: every state up to seq arrived
                    acked = False
                    while client.states_in_flight and client.states_in_flight[0] <= msg.seq:
                        client.states_in_flight.popleft()
                        acked = True
                    if acked:
                        client.wake.set()                  # room for the newest state
                elif client.frames_acked < client.frames_sent:
                    client.frames_acked += 1
                    client.wake.set()                      # room for the newest frame
            elif isinstance(msg, PingMsg):
                client.push(pong_msg(msg.t))
                for key in ("rtt_ms", "delay_ms", "fps"):
                    value = getattr(msg, key)
                    if value is not None:
                        client.report[key] = round(value, 1)
            elif isinstance(msg, HelloMsg):
                client.push(error_msg("unexpected_hello"))
            elif client.role == CONTROLLER:
                room.send_to_worker("input", msg)
                client.inputs += 1
            else:
                client.ignored += 1                        # spectators watch; their controls do nothing

    async def _send_loop(self, room: LiveRoom, client: Client) -> None:
        ws = client.ws
        try:
            while True:
                await client.wake.wait()
                client.wake.clear()
                while client.outbox:
                    await ws.send_text(client.outbox.popleft())
                if client.closing:
                    await ws.close(code=client.close_code)
                    return
                frame, frame_no = room.frame, room.frame_no
                window_open = not client.acks or client.frames_sent - client.frames_acked < MAX_IN_FLIGHT
                if client.view == "video" and frame is not None and frame_no != client.sent_frame and window_open:
                    skipped = max(0, frame_no - client.sent_frame - 1) if client.sent_frame else 0
                    client.frames_skipped += skipped       # newest only: a slow client skips, never lags
                    client.period_skipped += skipped
                    client.sent_frame = frame_no
                    client.frames_sent += 1                # counted before the await: its ack may come first
                    client.period_sent += 1
                    await ws.send_bytes(frame)
                camera, camera_no = room.camera, room.camera_no
                if (client.camera_on and camera is not None and camera_no != client.sent_camera
                        and (not client.acks or client.cameras_sent - client.cameras_acked < MAX_CAMERAS_IN_FLIGHT)):
                    client.sent_camera = camera_no
                    client.cameras_sent += 1
                    await ws.send_bytes(camera)
                state, state_no = room.state_text, room.state_no
                if state is not None and state_no != client.sent_state:
                    if client.view == "3d":                # flow-controlled: newest only, a few in flight
                        if len(client.states_in_flight) >= MAX_STATES_IN_FLIGHT:
                            continue                       # an ack, or the next state, wakes us
                        client.states_in_flight.append(state_no)
                    client.sent_state = state_no
                    client.states_sent += 1
                    client.period_states += 1
                    await ws.send_text(state)
        except asyncio.CancelledError:
            raise
        except Exception:                                  # the socket is gone; the receive task sees it
            return

    # ----------------------------------------------------------------- rooms
    def _join(self, name: str, client: Client, resume: str | None = None) -> LiveRoom:
        room = self.rooms.get(name)
        if room is None:
            if (len(self.rooms) >= self.rcfg.max_sessions and not self._evict_idle()
                    and not self._reclaim_unused()):
                raise Full("server_full")
            room = LiveRoom(name, Room(self.public, self.rcfg.session_limit_s, self.rcfg.max_viewers,
                                       self.rcfg.resume_grace_s))
            self.rooms[name] = room
            log_event("session_start", room=name, task=self.task)
        try:
            changes = room.members.join(client.id, resume)
        except RoomFull:
            raise Full("room_full") from None
        room.clients[client.id] = client
        self._apply_roles(room, changes)
        self._keep_planner_warm()
        return room

    def _leave(self, room: LiveRoom, client: Client) -> None:
        if room.clients.pop(client.id, None) is None:
            return
        self._apply_roles(room, room.members.leave(client.id))

    def _apply_roles(self, room: LiveRoom, changes: list[tuple[str, str]]) -> None:
        """Record role changes, give a new controller a worker (or a clean input state), tell everyone."""
        new_controller = None
        for cid, role in changes:
            if role == REPLACED:                           # its tab reconnected: this connection is stale
                if cid in room.clients:
                    room.clients[cid].close(CLOSE_REPLACED, "replaced")
                continue
            if cid in room.clients:
                room.clients[cid].role = role
            if role == CONTROLLER:
                new_controller = room.clients.get(cid)
        if new_controller is not None:
            log_event("controller", room=room.name, client=new_controller.id)
            if room.worker is not None:
                room.send_to_worker("reset_input")         # the new controller's seq numbers start over
            elif not room.retired and not new_controller.closing:
                self._start_worker(room)
        self._announce(room)
        self._update_watchers(room)

    def _update_watchers(self, room: LiveRoom) -> None:
        """Tell the worker who watches, and how: it renders video and encodes camera frames only when asked."""
        clients = room.clients.values()
        watchers = {"video": sum(c.view == "video" for c in clients), "3d": sum(c.view == "3d" for c in clients),
                    "camera": sum(c.camera_on for c in clients)}
        if room.worker is not None and watchers != room.watchers_sent:
            room.send_to_worker("watchers", watchers)
            room.watchers_sent = watchers

    def _announce(self, room: LiveRoom) -> None:
        viewers, left = len(room.members.spectators), room.members.turn_remaining()
        for c in room.clients.values():
            if c.closing:
                continue
            extra: dict[str, Any] = {"viewers": viewers}
            if room.members.seat_held:
                extra["reconnecting"] = True               # the driver dropped; their seat is held briefly
            position = room.members.position(c.id)
            if position is not None:
                extra["position"] = position
            if left is not None:
                extra["turn_left_s"] = round(left, 1)
            c.push(role_msg(c.role or "spectator", **extra))

    def _evict_idle(self) -> bool:
        """At max_sessions: free the slot of a room nobody is in (its worker is only warm)."""
        for room in list(self.rooms.values()):
            if len(room.members) == 0:
                self._retire(room, "evicted")
                return True
        return False

    def _reclaim_unused(self) -> bool:
        """At max_sessions with every room occupied: free the room nobody has driven or instructed for longest,
        if that is ``reclaim_s`` or more. Its pages are closed with a code the page does not retry on."""
        now = time.monotonic()
        unused = [r for r in self.rooms.values() if now - r.last_active >= self.rcfg.reclaim_s]
        if not unused:
            return False
        room = min(unused, key=lambda r: r.last_active)
        for c in list(room.clients.values()):
            c.close(CLOSE_RECLAIMED, "reclaimed")
        self._retire(room, "reclaimed")
        return True

    def _retire(self, room: LiveRoom, reason: str) -> None:
        room.retired = True
        if self.rooms.get(room.name) is room:
            del self.rooms[room.name]
        self._stop_worker(room)
        log_event("session_end", room=room.name, reason=reason, seconds=round(time.monotonic() - room.created, 1),
                  outcomes=room.outcomes)

    # ----------------------------------------------------------- instructions
    def _keep_planner_warm(self) -> None:
        """Someone has the page open: wake the planner now (at most every ``keep_warm_s``), so one that
        scales to zero is up by the first instruction instead of the fallback answering it."""
        pc = self.cfg.planning
        if not (self.planner.url and self.zones and pc.keep_warm_s > 0):
            return
        if self._waking is not None and not self._waking.done():
            return
        now = time.monotonic()
        if now - self._woke_at < pc.keep_warm_s:
            return
        self._woke_at = now
        self._waking = asyncio.get_running_loop().create_task(self._wake_planner())

    async def _wake_planner(self) -> None:
        t0 = time.monotonic()
        ready = await self.planner.wake()
        log_event("planner_wake", ready=ready, ms=round(1000 * (time.monotonic() - t0)))

    def _refuse_instruction(self, client: Client, message: str) -> None:
        """Said to the one who asked (a spectator, too fast, empty, too long): nothing else changes."""
        client.push(plan_error_msg(message))

    def _instruct(self, room: LiveRoom, client: Client, text: str) -> None:
        """An ``instruct`` message: refuse politely, or start planning it in the background."""
        pc = self.cfg.planning
        text = text.strip()
        now = time.monotonic()
        if self.task != "place" or not self.zones:
            self._refuse_instruction(client, "This simulation does not take instructions.")
        elif client.role != CONTROLLER:
            self._refuse_instruction(client, "Only the person driving can give instructions.")
        elif now - client.last_instruct < pc.min_interval_s:
            self._refuse_instruction(client, "One instruction at a time: wait a few seconds.")
        elif not text:
            self._refuse_instruction(client, "Type an instruction first.")
        elif len(text) > pc.max_instruction_chars:
            self._refuse_instruction(client, f"Instructions can be at most {pc.max_instruction_chars} characters "
                                             f"(this one has {len(text)}).")
        elif room.planning:
            self._refuse_instruction(client, "I'm still working out your last instruction.")
        elif room.worker is None:
            self._refuse_instruction(client, "The simulation is not running yet.")
        else:
            client.last_instruct = now
            room.planning = True
            task = asyncio.get_running_loop().create_task(self._plan(room, client, text))
            self._plans.add(task)
            task.add_done_callback(self._plans.discard)
            return

    def _check_plan(self, steps: list[Any]) -> Zone:
        """Everything that can be checked before the arm moves: names, order, the zone and that it is reachable."""
        validate_plan(steps, self.cfg.scene.objects, list(self.zones))
        return ground_plan(steps, self.zones, self.cfg)

    async def _plan(self, room: LiveRoom, client: Client, text: str) -> None:
        t0 = time.monotonic()
        log_event("instruct", room=room.name, client=client.id, chars=len(text))
        try:
            request = PlanRequest(instruction=text, objects=list(self.cfg.scene.objects), locations=list(self.zones))
            room.plan_log = []                                   # a new plan: forget the old one
            try:
                result = await self.planner.plan(request, on_slow=lambda: room.broadcast(plan_wait_msg()))
            except PlannerRejected as exc:                       # the planner understood and said no
                log_event("plan_rejected", room=room.name, code=exc.code, ms=round(1000 * (time.monotonic() - t0)))
                room.announce_plan(plan_error_msg(exc.message), final=True)
                return
            try:
                zone = self._check_plan(result.response.steps)
            except (PlanProblem, GroundingError) as exc:
                result, zone = self._second_opinion(request, result, exc)
                if zone is None:
                    log_event("plan_invalid", level=logging.WARNING, room=room.name, source=result.source,
                              error=str(exc)[:200])
                    room.announce_plan(plan_error_msg(exc.message), final=True)
                    return
            if room.retired or room.worker is None or room.members.controller != client.id:
                room.announce_plan(plan_error_msg("The controls changed hands, so I dropped the instruction."), final=True)
                return
            steps = result.response.steps
            log_event("plan", room=room.name, source=result.source, model=result.response.model,
                      planner_ms=result.response.latency_ms, total_ms=round(1000 * (time.monotonic() - t0)),
                      steps=[step_text(s) for s in steps], detail=result.detail[:200])
            room.announce_plan(plan_msg([s.model_dump() for s in steps], result.source, zone=zone.name,
                                        model=result.response.model, detail=result.detail,
                                        confidence=result.response.confidence))
            room.send_to_worker("plan", {"steps": [s.model_dump() for s in steps], "zone": zone.name})
        except asyncio.CancelledError:
            raise
        except Exception:                                        # never leave the page waiting for an answer
            log_event("plan_failed", level=logging.ERROR, exc_info=True, room=room.name)
            room.announce_plan(plan_error_msg("Something went wrong while planning. Please try again."), final=True)
        finally:
            room.planning = False

    def _second_opinion(self, request: PlanRequest, result: PlanResult, problem: Exception) -> tuple[PlanResult, Zone | None]:
        """The planner's plan did not pass the checks (a model's output is never trusted blindly): if the
        built-in rules can plan the same instruction, use their plan and say so; else the problem stands."""
        if result.source != "planner":
            return result, None
        try:
            fallback = self.planner.fallback.plan(request)
            zone = self._check_plan(fallback.steps)
        except (PlannerRejected, PlanProblem, GroundingError):
            return result, None
        return PlanResult(fallback, "fallback", f"the planner's plan could not run: {problem}"[:300]), zone

    # --------------------------------------------------------------- workers
    def _start_worker(self, room: LiveRoom) -> None:
        room.generation += 1
        try:
            worker = self._worker_factory(self.task, self.cfg)
            worker.start()
        except Exception:
            log_event("worker_start_failed", level=logging.ERROR, exc_info=True, room=room.name)
            for c in room.clients.values():
                c.close(CLOSE_WORKER_CRASHED, "worker_crashed")
            return
        bridge = Bridge(worker, asyncio.get_running_loop(),
                        functools.partial(self._deliver, room, room.generation), name=f"bridge-{room.name}")
        bridge.start()
        room.worker, room.bridge, room.worker_error = worker, bridge, None
        room.watchers_sent = None
        room.frame, room.state_text, room.camera = None, None, None
        room.worker_started = room.metrics_t = time.monotonic()
        log_event("worker_start", room=room.name, task=self.task, generation=room.generation)

    def _stop_worker(self, room: LiveRoom) -> None:
        worker, bridge = room.worker, room.bridge
        room.worker = room.bridge = None
        room.generation += 1                               # items still in flight from it are dropped
        if worker is None:
            return
        task = asyncio.get_running_loop().create_task(asyncio.to_thread(_halt, worker, bridge))
        self._stopping.add(task)
        task.add_done_callback(self._stopping.discard)

    def _deliver(self, room: LiveRoom, generation: int, items: list[tuple[str, Any]]) -> None:
        """Runs on the event loop, called by the room's bridge thread."""
        if generation != room.generation:
            return
        fresh = False
        for kind, item in items:
            if kind == "frame":
                frame_seq, last_input_seq, jpeg = item
                room.frame = pack_frame(frame_seq, last_input_seq, jpeg)
                room.frame_no += 1
                fresh = True
            elif kind == "state":
                room.state_no += 1
                room.state_text = state_msg({**item, "seq": room.state_no})
                fresh = True
            elif kind == "camera":
                camera_seq, overlay, jpeg = item
                room.camera = pack_camera(camera_seq, overlay, jpeg)
                room.camera_no += 1
                fresh = True
            else:
                self._on_worker_event(room, *item)
        if fresh:
            for c in room.clients.values():
                c.wake.set()

    def _on_worker_event(self, room: LiveRoom, kind: str, payload: Any) -> None:
        if kind == "episode_end":
            room.broadcast(episode_end_msg(payload))
            outcome = str(payload.get("outcome", "?"))
            room.outcomes[outcome] = room.outcomes.get(outcome, 0) + 1
            log_event("episode_end", room=room.name, controller=room.members.controller, **payload)
        elif kind == "plan_event":                          # a step began, finished or failed; the plan ended
            room.announce_plan(raw_msg(payload), final=payload.get("type") in ("plan_done", "plan_error"))
            if payload.get("type") in ("plan_done", "plan_error"):
                log_event("plan_end", room=room.name, **{k: v for k, v in payload.items() if k != "type"})
        elif kind == "metrics":
            self._log_metrics(room, payload)
        elif kind == "ready":
            log_event("worker_ready", room=room.name, startup_s=round(time.monotonic() - room.worker_started, 2),
                      **payload)
        elif kind == "frame_size":                          # rendering was over budget: smaller frames
            log_event("frame_size", level=logging.WARNING, room=room.name, **payload)
        elif kind == "autopilot_unavailable":               # its policies didn't load: people drive, as before
            log_event("autopilot_unavailable", level=logging.WARNING, room=room.name, error=str(payload)[:500])
        elif kind == "error":
            room.worker_error = str(payload)[-2000:]
            log_event("worker_error", level=logging.ERROR, room=room.name, error=room.worker_error)

    def _log_metrics(self, room: LiveRoom, worker_metrics: dict[str, Any]) -> None:
        """Every 10 s per session: the worker's timings plus what reached the controller (remote phase 9)."""
        now = time.monotonic()
        seconds, room.metrics_t = max(1e-6, now - room.metrics_t), now
        fields: dict[str, Any] = {"room": room.name, "clients": len(room.clients), **worker_metrics}
        controller = room.clients.get(room.members.controller or "")
        if controller is not None:
            fields.update(view=controller.view, sent_fps=round(controller.period_sent / seconds, 1),
                          frames_skipped=controller.period_skipped,
                          sent_states_per_s=round(controller.period_states / seconds, 1),
                          **{f"client_{k}": v for k, v in controller.report.items()})
            controller.period_sent = controller.period_skipped = controller.period_states = 0
        log_event("metrics", **fields)

    # ---------------------------------------------------------- housekeeping
    async def _housekeeping(self) -> None:
        while True:
            await asyncio.sleep(self._housekeeping_s)
            try:
                self._sweep()
            except Exception:
                log_event("housekeeping_error", level=logging.ERROR, exc_info=True)

    def _sweep(self) -> None:
        now = time.monotonic()
        if any(room.clients for room in self.rooms.values()):
            self._keep_planner_warm()      # people are on the page: keep a scaled-to-zero planner up
        for room in list(self.rooms.values()):
            if room.worker is not None and not room.worker.alive:
                exitcode = getattr(getattr(room.worker, "process", None), "exitcode", None)
                log_event("worker_crashed", level=logging.ERROR, room=room.name, exitcode=exitcode,
                          error=room.worker_error)
                for c in room.clients.values():
                    c.close(CLOSE_WORKER_CRASHED, "worker_crashed")     # the page reconnects: a new worker
                self._stop_worker(room)
            changes = room.members.tick()
            if changes:
                log_event("turn_over", room=room.name, controller=room.members.controller)
                self._apply_roles(room, changes)
                room.send_to_worker("new_episode")         # a new turn is a fresh attempt
            for c in room.clients.values():
                if not c.closing and now - c.last_rx > self._silence_s:
                    c.close(CLOSE_TIMEOUT, "silent")
            if len(room.members) == 0 and room.members.idle_for() >= self.rcfg.idle_timeout_s:
                self._retire(room, "idle")


# ------------------------------------------------------------------------ app
def _security_headers(request: Request) -> dict[str, str]:
    host = request.headers.get("host", "")
    ws_hosts = f" ws://{host} wss://{host}" if re.fullmatch(r"[A-Za-z0-9.\-:\[\]]{1,255}", host) else ""
    headers = {
        "Content-Security-Policy": ("default-src 'self'; script-src 'self'; style-src 'self'; "
                                    f"img-src 'self' data: blob:; connect-src 'self'{ws_hosts}; "
                                    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",          # a ?token= in the page URL never leaves in a Referer
        "Cache-Control": "no-cache",               # tiny files: always revalidate, so a deploy shows at once
        "Permissions-Policy": PERMISSIONS_POLICY,
        "Cross-Origin-Opener-Policy": "same-origin",       # no other site's window can script this one
        "Cross-Origin-Resource-Policy": "same-origin",     # no other site can embed these files
    }
    if request.url.scheme == "https":              # behind the ingress (proxy headers); plain HTTP locally
        headers["Strict-Transport-Security"] = "max-age=31536000"
    return headers


def create_app(cfg: Config | None = None, task: str = "place", token: str | None = None,
               public: bool | None = None, worker_factory: WorkerFactory = WorkerHandle,
               web_dir: Path | str | None = None, housekeeping_s: float = HOUSEKEEPING_S,
               silence_s: float = SILENCE_S, planner: PlannerClient | None = None) -> FastAPI:
    cfg = cfg or load_config()
    server = RemoteServer(cfg, task, token or None, cfg.remote.public if public is None else public,
                          worker_factory, housekeeping_s, silence_s, planner)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await server.startup()
        try:
            yield
        finally:
            await server.shutdown()

    app = FastAPI(title="pickplace remote", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.server = server
    # The 3D view's three.js (690 KB) and robot model (1.4 MB) shrink by about 75% and 30%. HTTP only:
    # the WebSocket passes through untouched.
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # noqa: ANN001, ANN202
        response = await call_next(request)
        for key, value in _security_headers(request).items():
            response.headers.setdefault(key, value)
        return response

    @app.get("/healthz")
    async def healthz() -> JSONResponse:
        body = server.health()
        return JSONResponse(body, status_code=200 if body["ok"] else 503)

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        await server.handle(ws)

    app.mount("/", StaticFiles(directory=Path(web_dir or WEB_DIR), html=True), name="web")
    return app


def _env_flag(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    return default if value is None else value.strip().lower() in ("1", "true", "yes", "on")


def app_from_env() -> FastAPI:
    """The app for containers: ``uvicorn pickplace.remote.server:app`` (or ``:app_from_env --factory``).

    Reads PICKPLACE_CONFIG (optional path), TELEOP_TASK (place), TELEOP_PUBLIC
    and the token variable named by ``remote.token_env``. Inside a container the
    server listens on every interface, so a token or public mode is required.
    """
    cfg = load_config(os.environ.get("PICKPLACE_CONFIG") or None)
    token = os.environ.get(cfg.remote.token_env) or None
    public = _env_flag("TELEOP_PUBLIC", cfg.remote.public)
    check_exposure("0.0.0.0", token, public)
    setup_logging(os.environ.get("TELEOP_LOG_LEVEL", "INFO"))
    return create_app(cfg, task=os.environ.get("TELEOP_TASK", "place"), token=token, public=public)


@functools.lru_cache(maxsize=1)
def _env_app() -> FastAPI:
    return app_from_env()


def __getattr__(name: str) -> Any:
    """``uvicorn pickplace.remote.server:app`` builds the app from the environment on first use.

    A lazy module attribute: importing this module (tests, scripts) has no side effects.
    """
    if name == "app":
        return _env_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["DEFAULT_ROOM", "RemoteServer", "WS_MAX_SIZE", "app_from_env", "check_exposure", "create_app",
           "is_loopback", "origin_allowed", "proxied"]
