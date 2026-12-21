"""The ABCD web demo's server: one shared simulation, watched and commanded from any number of pages.

    ABCD_PUBLIC=1 uvicorn --factory pickplace_abcd.web.server:serve --port 8000   # local: no token
    ABCD_TOKEN=<16+ chars> uvicorn --factory pickplace_abcd.web.server:serve ...   # the link carries #token=...

Settings (environment):
    ABCD_TOKEN      the access token (16+ characters); pages send it in their first message
    ABCD_PUBLIC     1: no token (the server refuses to start with neither)
    PLANNER_URL     a Plan Spec v2.1 planner service; it reads the sentences (else the robot's rule reading)
    PLANNER_DIR     the planner side's ``spec_v2`` folder: run it inside this container on 127.0.0.1 (sets PLANNER_URL)
    ABCD_MAX_CLIENTS  pages at once [20]; 4 per address
    ABCD_IDLE_S     close a page after this many seconds with no command from it [600], so a forgotten tab does not
                    keep the app running (and billed); the page offers Resume

Browser -> server (JSON text, at most 4 KiB):
    {"type":"hello","token":"..."}                      first
    {"type":"instruct","text":"move the block to C"}    at most 200 characters, one every 3 s per page
    {"type":"new_block","station":"STATION_B"|null}     a fresh world (idle only)
    {"type":"drive","on":true|false}                    take the controls (idle, nobody driving) / hand back
    {"type":"controls","held":["forward","up",...]}     the driver's held controls, resent every 100 ms
    {"type":"event","name":"toggle_gripper"|"speed","value":0..2}
    {"type":"go","station":"STATION_C"}                 the driver: carry the held block there, or turn there
    {"type":"ping"}
Server -> browser: ``scene`` (first), ``status``, ``state`` (24 Hz while the arm moves, 1 Hz idle), ``command``,
``plan``, ``step``, ``result``, ``block``, ``manual`` (manual control's status, to every page), ``drive``
({"you": true|false}: to the page that asked), ``error`` ({"code","message"}). A page that joins mid-command is sent
the command's messages so far. The protocol carries instructions, control names and station names only: no path to
files or code.

Manual control: one driver at a time, and never during a command (typed commands wait until the driver hands back).
Only the driver's control messages are accepted, at most ``CONTROL_RATE`` a second. The driver is handed back by
force (the gripper opens where it is) after ``DRIVE_IDLE_S`` without input, after ``DRIVE_MAX_S`` in all, or when
its page leaves.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import math
import os
import queue
import re
import subprocess
import sys
import threading
import time
from collections import Counter, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response

from ..controls import EVENTS, HELD, SPEED
from .worker import WorkerHandle

log = logging.getLogger("pickplace_abcd.web")

WEB_DIR = Path(__file__).resolve().parents[3] / "web"          # projects/pickplace-abcd/web
MAX_TEXT = 200
MAX_MESSAGE = 4096
INSTRUCT_GAP_S = 3.0
MAX_EVENTS = 256               # queued event messages per page before it counts as too slow
PER_ADDRESS = 4
SILENCE_S = 90.0               # a page pings every 20 s
IDLE_S = 600.0                 # no command from a page for this long: it is closed ("idle"); pings do not count
PLANNER_PORT = 8100
PLANNER_CHECK_S = 30.0
DRIVE_IDLE_S = 60.0            # the driver touches nothing for this long: handed back
DRIVE_MAX_S = 300.0            # one drive at most this long, so others get a turn
DRIVE_GAP_S = 2.0              # take / hand back at most this often per page
CONTROL_RATE = 40.0            # control messages per second per driver (the page sends ~10 plus key changes)
SPEEDS = 3                     # teleop.speeds
MAX_VIEW_RAD = 4 * math.pi     # a controls message's camera heading (the page sends it wrapped to +-pi)
STATIONS = ("STATION_A", "STATION_B", "STATION_C", "STATION_D")
# The page's own files, and the live project's viewer files it uses (served read-only from the live checkout, never
# copied or edited). Requests only look up these fixed tables, built at start: no request text becomes a path.
PAGE_FILES = ("app.js", "camera.js", "drive.js", "style.css", "favicon.svg")
LIVE_FILES = ("viewer3d.js", "models/panda.glb")
LIVE_DIRS = ("vendor/three",)                     # its .js files
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def live_web_dir() -> Path:
    from pickplace.config import PROJECT_ROOT

    return Path(os.environ.get("LIVE_WEB_DIR") or PROJECT_ROOT / "web")


def served_files(live_web: Path) -> tuple[dict[str, Path], dict[str, Path]]:
    """URL path -> file, for the page's files and the live viewer's: fixed at start, missing files left out."""
    page = {name: WEB_DIR / name for name in PAGE_FILES if (WEB_DIR / name).is_file()}
    live = {rel: live_web / rel for rel in LIVE_FILES if (live_web / rel).is_file()}
    for d in LIVE_DIRS:
        for f in sorted((live_web / d).glob("*.js")):
            live[f"{d}/{f.name}"] = f
    return page, live


def security_headers(request: Request) -> dict[str, str]:
    host = request.headers.get("host", "")
    ws_hosts = f" ws://{host} wss://{host}" if re.fullmatch(r"[A-Za-z0-9.\-:\[\]]{1,255}", host) else ""
    headers = {
        "Content-Security-Policy": ("default-src 'self'; script-src 'self'; style-src 'self'; "
                                    f"img-src 'self' data: blob:; connect-src 'self'{ws_hosts}; "
                                    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-cache",
        "Permissions-Policy": PERMISSIONS_POLICY,
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Resource-Policy": "same-origin",
    }
    if request.url.scheme == "https":
        headers["Strict-Transport-Security"] = "max-age=31536000"
    return headers


def clean_text(text: Any) -> str | None:
    if not isinstance(text, str):
        return None
    text = CONTROL_CHARS.sub(" ", text).strip()
    return text if 0 < len(text) <= MAX_TEXT else None


class Client:
    def __init__(self, ws: WebSocket, address: str):
        self.ws, self.address = ws, address
        self.events: deque[str] = deque()
        self.state: str | None = None
        self.wake = asyncio.Event()
        self.last_instruct = 0.0
        self.last_rx = time.monotonic()
        self.last_active = self.last_rx        # joined, or last instruct / new_block / control input
        self.last_drive = 0.0
        self.last_input = 0.0                  # the driver's last non-empty control
        self.bucket, self.bucket_t = CONTROL_RATE, self.last_rx
        self.closing = False

    def allow_control(self, now: float) -> bool:
        """Token bucket: at most ``CONTROL_RATE`` control messages a second (bursts up to one second's worth)."""
        self.bucket = min(CONTROL_RATE, self.bucket + (now - self.bucket_t) * CONTROL_RATE)
        self.bucket_t = now
        if self.bucket < 1.0:
            return False
        self.bucket -= 1.0
        return True

    def push(self, text: str, is_state: bool = False) -> None:
        if self.closing:
            return
        if is_state:
            self.state = text                  # only the newest pose matters to a slow page
        elif len(self.events) >= MAX_EVENTS:
            self.closing = True
        else:
            self.events.append(text)
        self.wake.set()

    async def sender(self) -> None:
        while not self.closing:
            await self.wake.wait()
            self.wake.clear()
            while self.events:
                await self.ws.send_text(self.events.popleft())
            if self.state is not None:
                text, self.state = self.state, None
                await self.ws.send_text(text)


class Hub:
    """The shared simulation and every page watching it."""

    def __init__(self, token: str | None, planner_url: str | None, planner_dir: str | None, max_clients: int,
                 worker_factory=WorkerHandle):
        self.token, self.planner_url, self.planner_dir = token, planner_url, planner_dir
        self.max_clients, self.worker_factory = max_clients, worker_factory
        self.idle_s = IDLE_S
        self.clients: set[Client] = set()
        self.worker = None
        self.scene: dict | None = None
        self.block_at: str | None = None
        self.busy = False
        self.ready = False
        self.current: list[str] = []          # this command's messages so far (for pages that join mid-command)
        self.last_state: str | None = None
        self.next_id = 0
        self.driver: Client | None = None     # the page that asked for (or has) the controls
        self.driving = False                  # manual control is on in the worker
        self.drive_started = 0.0
        self.drive_ending = False             # a hand-back was sent; waiting for the worker
        self.last_manual: str | None = None   # the drive's latest status (for pages that join mid-drive)
        self.planner_proc: subprocess.Popen | None = None
        self.planner_info: dict[str, Any] = {"mode": "service" if planner_url or planner_dir else "rules"}
        self.counts: Counter = Counter()
        self.loop: asyncio.AbstractEventLoop | None = None
        self._stop = threading.Event()
        self._pump: threading.Thread | None = None

    # ------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        if self.planner_dir:
            self.planner_url = f"http://127.0.0.1:{PLANNER_PORT}"
            self._start_planner()
        self._start_worker()

    async def stop(self) -> None:
        self._stop.set()
        if self.worker is not None:
            await asyncio.to_thread(self.worker.stop)
        if self.planner_proc is not None and self.planner_proc.poll() is None:
            self.planner_proc.terminate()
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.planner_proc.wait(5)

    def _start_planner(self) -> None:
        cmd = [sys.executable, "-m", "uvicorn", "--app-dir", str(self.planner_dir), "api_v2:app",
               "--host", "127.0.0.1", "--port", str(PLANNER_PORT), "--no-access-log", "--log-level", "warning"]
        self.planner_proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL)
        log.info(json.dumps({"event": "planner_start", "pid": self.planner_proc.pid}))

    def _start_worker(self) -> None:
        self.ready = False
        self.worker = self.worker_factory(self.planner_url, None)
        self._pump = threading.Thread(target=self._pump_loop, args=(self.worker,), name="abcd-pump", daemon=True)
        self._pump.start()

    def _pump_loop(self, worker) -> None:
        """Worker messages onto the event loop; a dead worker is replaced."""
        while not self._stop.is_set():
            try:
                kind, payload = worker.get(timeout=0.5)
            except queue.Empty:
                if not worker.alive():
                    self.loop.call_soon_threadsafe(self._worker_died, "the simulation process exited")
                    return
                continue
            except (EOFError, OSError):
                self.loop.call_soon_threadsafe(self._worker_died, "the simulation process's queue closed")
                return
            self.loop.call_soon_threadsafe(self.dispatch, kind, payload)
            if kind == "crash":
                return

    def _worker_died(self, why: str) -> None:
        if self._stop.is_set():
            return
        log.error(json.dumps({"event": "worker_died", "why": why}))
        self.counts["worker_restarts"] += 1
        if self.busy:
            self._broadcast({"type": "result", "outcome": "stopped", "stage": "error", "refused": False,
                             "reason": "the simulation restarted", "block_at": None})
        if self.driver is not None or self.driving:
            self._broadcast({"type": "manual", "on": False, "stopped": "error", "reason": "the simulation restarted"})
        self.busy = False
        self.current = []
        self._end_drive()
        self._status()
        with contextlib.suppress(Exception):
            self.worker.stop(1.0)
        delay = min(30.0, 2.0 ** min(self.counts["worker_restarts"], 5))
        self.loop.call_later(delay, self._start_worker)

    # ------------------------------------------------------------ worker -> pages
    def dispatch(self, kind: str, payload: dict) -> None:
        if kind == "ready":
            self.scene, self.block_at, self.ready = payload["scene"], payload["block_at"], True
            self._broadcast({"type": "scene", **self.scene})
            self._status()
            log.info(json.dumps({"event": "worker_ready", "block_at": self.block_at}))
            return
        if kind == "crash":
            log.error(json.dumps({"event": "worker_crash", "trace": payload}))
            self._worker_died("the simulation failed")
            return
        if kind == "log_error":
            log.error(json.dumps({"event": "command_error", "trace": payload}))
            return
        if kind == "idle":
            self.busy, self.current = False, []
            self._end_drive()
            self.block_at = payload.get("block_at", self.block_at)
            self._status()
            return
        if kind == "state":
            text = json.dumps({"type": "state", **payload}, separators=(",", ":"))
            self.last_state = text
            for c in self.clients:
                c.push(text, is_state=True)
            return
        if kind == "block":
            self.block_at = payload["station"]
        if kind == "manual":
            if payload.get("on"):
                if not self.driving:
                    self.driving, self.drive_started = True, time.monotonic()
                    self.counts["drives"] += 1
                    self._status()
            else:
                self.driving = False
                self.counts[f"drive_end_{payload.get('stopped') or ('reset' if payload.get('reset') else 'ok')}"] += 1
                log.info(json.dumps({"event": "drive_end", **{k: payload.get(k) for k in (
                    "reason", "stopped", "forced", "reset", "block_at", "stats")}}, default=str))
        if kind == "result":
            self.counts["commands"] += 1
            self.counts[f"outcome_{payload.get('stage') or 'success'}"] += 1
            log.info(json.dumps({"event": "result", **{k: payload.get(k) for k in (
                "outcome", "stage", "refused", "reason", "found_at", "destination", "answer_source", "answer_detail",
                "error_code", "seconds", "robot_seconds")}}))
        text = self._broadcast({"type": kind, **payload})
        if kind == "manual":
            self.last_manual = text if payload.get("on") else None
        if self.busy and kind in ("command", "plan", "step"):
            self.current.append(text)

    def _broadcast(self, msg: dict) -> str:
        text = json.dumps(msg, separators=(",", ":"), default=str)
        for c in self.clients:
            c.push(text)
        return text

    def _end_drive(self) -> None:
        if self.driver is not None:
            self.driver.push(json.dumps({"type": "drive", "you": False}))
        self.driver, self.driving, self.drive_ending, self.last_manual = None, False, False, None

    def end_drive(self, reason: str, force: bool = True) -> None:
        """Ask the worker to hand back (forced: the gripper opens where it is). Once per drive when forced."""
        if self.driver is None or (force and self.drive_ending):
            return
        self.drive_ending = self.drive_ending or force
        self.worker.send("drive_stop", force, reason)

    def status(self) -> dict:
        return {"type": "status", "ready": self.ready, "busy": self.busy, "block_at": self.block_at,
                "viewers": len(self.clients), "planner": self.planner_info,
                "driving": self.driver is not None}

    def _status(self) -> None:
        self._broadcast(self.status())

    # ------------------------------------------------------------ pages -> worker
    def handle(self, client: Client, msg: dict) -> None:
        kind = msg.get("type")
        if kind == "ping":
            client.push(json.dumps({"type": "pong"}))
            return
        if kind in ("instruct", "new_block"):
            client.last_active = time.monotonic()
        if kind == "instruct":
            text = clean_text(msg.get("text"))
            now = time.monotonic()
            if text is None:
                return self._error(client, "bad_text", f"Type an instruction of 1-{MAX_TEXT} characters.")
            if not self.ready:
                return self._error(client, "starting", "The robot is starting; try again in a few seconds.")
            if self.driver is client:
                return self._error(client, "driving", "Hand back the controls first (Done), then type a command.")
            if self.driver is not None:
                return self._error(client, "busy", "Someone is driving the arm; type when they hand back.")
            if self.busy:
                return self._error(client, "busy", "The robot is busy with another command; watch it finish.")
            if now - client.last_instruct < INSTRUCT_GAP_S:
                return self._error(client, "rate", "One instruction every 3 seconds, please.")
            client.last_instruct = now
            self.next_id += 1
            self.busy, self.current = True, []
            self._status()
            self.worker.send("run", text, self.next_id)
            return
        if kind == "new_block":
            station = msg.get("station")
            if station is not None and station not in STATIONS:
                return self._error(client, "bad_station", "Pick station A, B, C or D.")
            if not self.ready or self.busy:
                return self._error(client, "busy", "Wait for the current command to finish.")
            self.busy, self.current = True, []
            self._status()
            self.worker.send("new", station)
            return
        if kind == "drive":
            return self._drive(client, msg.get("on"))
        if kind in ("controls", "event", "go"):
            return self._control(client, kind, msg)
        self._error(client, "bad_message", "Unknown message.")

    def _drive(self, client: Client, on: Any) -> None:
        now = time.monotonic()
        if not isinstance(on, bool):
            return self._error(client, "bad_message", "drive: on must be true or false.")
        if now - client.last_drive < DRIVE_GAP_S:
            return self._error(client, "rate", "One moment, please.")
        client.last_drive = client.last_active = now
        if not on:
            if self.driver is not client:
                return self._error(client, "not_driver", "You do not have the controls.")
            return self.end_drive("handed back", force=False)
        if not self.ready:
            return self._error(client, "starting", "The robot is starting; try again in a few seconds.")
        if self.driver is client:
            return
        if self.driver is not None:
            return self._error(client, "busy", "Someone else is driving the arm; wait for them to hand back.")
        if self.busy:
            return self._error(client, "busy", "The robot is busy with a command; take the controls when it is done.")
        self.driver, self.busy, self.current, self.drive_ending = client, True, [], False
        client.last_input = now
        client.push(json.dumps({"type": "drive", "you": True}))
        self._status()
        self.worker.send("drive_start")

    def _control(self, client: Client, kind: str, msg: dict) -> None:
        if self.driver is not client or self.drive_ending:
            if kind == "controls":
                return                                 # resends in flight as a drive ends: nothing to say
            return self._error(client, "not_driver", "You do not have the controls.")
        now = time.monotonic()
        if not client.allow_control(now):
            return                                     # over the rate: dropped (the next resend catches up)
        if kind == "controls":
            held = msg.get("held")
            if (not isinstance(held, list) or len(held) > len(HELD)
                    or not all(isinstance(h, str) and h in HELD for h in held)):
                return self._error(client, "bad_message", "controls: held must list known control names.")
            view = msg.get("view")
            if view is not None:
                if (isinstance(view, bool) or not isinstance(view, (int, float)) or not math.isfinite(view)
                        or abs(view) > MAX_VIEW_RAD):
                    return self._error(client, "bad_message", "controls: view must be an angle in radians.")
                view = math.remainder(float(view), math.tau)
            if held:
                client.last_input = client.last_active = now
            return self.worker.send("controls", sorted(set(held)), view)
        client.last_input = client.last_active = now
        if kind == "event":
            name, value = msg.get("name"), msg.get("value")
            if name not in EVENTS:
                return self._error(client, "bad_message", "event: toggle_gripper or speed.")
            if name == SPEED:
                if not (isinstance(value, int) and not isinstance(value, bool) and 0 <= value < SPEEDS):
                    return self._error(client, "bad_message", f"speed: 0-{SPEEDS - 1}.")
            else:
                value = None
            return self.worker.send("event", name, value)
        station = msg.get("station")
        if station not in STATIONS:
            return self._error(client, "bad_station", "Pick station A, B, C or D.")
        self.worker.send("go", station)

    def _error(self, client: Client, code: str, message: str) -> None:
        client.push(json.dumps({"type": "error", "code": code, "message": message}))

    async def check_planner(self) -> None:
        """The planner service's health, for the page's label (the client falls back to the rules on its own)."""
        if not self.planner_url:
            return
        try:
            async with httpx.AsyncClient(timeout=3.0) as http:
                r = await http.get(f"{self.planner_url}/healthz")
            body = r.json() if r.status_code == 200 else {}
            ok = body.get("status") == "ok" and str(body.get("spec_version")) == "2"
            self.planner_info = {"mode": "service", "healthy": ok, "version": body.get("planner_version")}
        except (httpx.HTTPError, ValueError):
            self.planner_info = {"mode": "service", "healthy": False, "version": None}
        if self.planner_proc is not None and self.planner_proc.poll() is not None and not self._stop.is_set():
            log.error(json.dumps({"event": "planner_exited", "code": self.planner_proc.returncode}))
            self._start_planner()


def create_app(token: str | None = None, public: bool | None = None, planner_url: str | None = None,
               planner_dir: str | None = None, max_clients: int | None = None, idle_s: float | None = None,
               worker_factory=WorkerHandle) -> FastAPI:
    token = token if token is not None else os.environ.get("ABCD_TOKEN") or None
    public = public if public is not None else os.environ.get("ABCD_PUBLIC") == "1"
    if token is None and not public:
        raise RuntimeError("set ABCD_TOKEN (16+ characters) or ABCD_PUBLIC=1")
    if token is not None and (len(token) < 16 or not re.fullmatch(r"[A-Za-z0-9._~-]+", token)):
        raise RuntimeError("ABCD_TOKEN: 16+ characters of letters, digits and . _ ~ -")
    planner_dir = planner_dir if planner_dir is not None else os.environ.get("PLANNER_DIR") or None
    if planner_dir and not (Path(planner_dir) / "api_v2.py").is_file():
        log.warning(json.dumps({"event": "no_planner", "dir": planner_dir, "using": "the robot's rule planner"}))
        planner_dir = None
    planner_url =planner_url if planner_url is not None else os.environ.get("PLANNER_URL") or None
    max_clients = max_clients or int(os.environ.get("ABCD_MAX_CLIENTS", "20"))
    idle_s = idle_s if idle_s is not None else float(os.environ.get("ABCD_IDLE_S", IDLE_S))
    if not idle_s > 0:
        raise RuntimeError("ABCD_IDLE_S must be a positive number of seconds")
    hub = Hub(None if public else token, planner_url, planner_dir, max_clients, worker_factory)
    hub.idle_s = idle_s
    live_web = live_web_dir()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await hub.start()
        task = asyncio.create_task(_housekeeping(hub))
        try:
            yield
        finally:
            task.cancel()
            await hub.stop()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.hub = hub

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(security_headers(request))
        return response

    @app.get("/healthz")
    async def healthz():
        body = {"ok": hub.ready, "busy": hub.busy, "viewers": len(hub.clients), "planner": hub.planner_info,
                "commands": hub.counts["commands"]}
        return JSONResponse(body, status_code=200 if hub.ready else 503)

    @app.get("/")
    async def index():
        return FileResponse(WEB_DIR / "index.html", media_type="text/html")

    page_files, live_files = served_files(live_web)

    @app.get("/static/{name}")
    async def static(name: str):
        file = page_files.get(name)
        return FileResponse(file) if file is not None else Response(status_code=404)

    @app.get("/live/{path:path}")
    async def live(path: str):
        file = live_files.get(path)
        if file is None:
            return Response(status_code=404)
        return FileResponse(file, media_type="model/gltf-binary" if file.suffix == ".glb" else None)

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        address = ws.client.host if ws.client else "?"
        if len(hub.clients) >= hub.max_clients or sum(c.address == address for c in hub.clients) >= PER_ADDRESS:
            await ws.close(code=1013, reason="full")
            return
        await ws.accept()
        try:
            hello = json.loads(await asyncio.wait_for(ws.receive_text(), timeout=10.0))
        except (asyncio.TimeoutError, ValueError, WebSocketDisconnect):
            await _close(ws, 1008, "hello")
            return
        if hub.token is not None and not (isinstance(hello, dict) and isinstance(hello.get("token"), str)
                                          and hmac.compare_digest(hello["token"].encode(), hub.token.encode())):
            await ws.send_text(json.dumps({"type": "error", "code": "bad_token",
                                           "message": "This link is not valid. Ask for a new one."}))
            await _close(ws, 1008, "token")
            return
        client = Client(ws, address)
        hub.clients.add(client)
        if hub.scene is not None:
            client.push(json.dumps({"type": "scene", **hub.scene}, separators=(",", ":")))
        for text in hub.current:
            client.push(text)
        if hub.driving and hub.last_manual is not None:
            client.push(hub.last_manual)
        if hub.last_state is not None:
            client.push(hub.last_state, is_state=True)
        hub._status()
        sender = asyncio.create_task(client.sender())
        try:
            while not client.closing:
                text = await ws.receive_text()
                client.last_rx = time.monotonic()
                if len(text) > MAX_MESSAGE:
                    break
                try:
                    msg = json.loads(text)
                except ValueError:
                    break
                if not isinstance(msg, dict):
                    break
                hub.handle(client, msg)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            client.closing = True
            client.wake.set()
            hub.clients.discard(client)
            if hub.driver is client:
                hub.end_drive("the driver left")
            sender.cancel()
            with contextlib.suppress(BaseException):
                await sender
            hub._status()
            await _close(ws, 1000, "bye")

    return app


async def _close(ws: WebSocket, code: int, reason: str) -> None:
    with contextlib.suppress(Exception):
        await ws.close(code=code, reason=reason)


async def _housekeeping(hub: Hub) -> None:
    last_check = 0.0
    every = min(5.0, hub.idle_s / 4)
    while True:
        await asyncio.sleep(every)
        now = time.monotonic()
        for c in list(hub.clients):
            if now - c.last_rx > SILENCE_S:
                c.closing = True
                await _close(c.ws, 1001, "silent")
            elif now - c.last_active > hub.idle_s and not hub.busy:
                c.closing = True
                log.info(json.dumps({"event": "idle_close", "after_s": round(now - c.last_active)}))
                await _close(c.ws, 4000, "idle")
        d = hub.driver
        if d is not None and hub.driving and not hub.drive_ending:
            if now - d.last_input > DRIVE_IDLE_S:
                hub.end_drive(f"no input for {DRIVE_IDLE_S:.0f} s")
            elif now - hub.drive_started > DRIVE_MAX_S:
                hub.end_drive(f"time is up ({DRIVE_MAX_S / 60:.0f} minutes a turn)")
        if now - last_check >= PLANNER_CHECK_S or (hub.planner_url and hub.planner_info.get("healthy") is None):
            last_check = now
            await hub.check_planner()
            hub._status()


def serve() -> FastAPI:
    """uvicorn's factory (``--factory pickplace_abcd.web.server:serve``): settings from the environment."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)       # one line per planner health check otherwise
    return create_app()
