"""The web page's server: every page gets its own robot in its own process, and a waiting line when all are in use.

    uvicorn --factory house_fetch.web.server:serve --port 8000        # then open http://localhost:8000

Settings (environment):
    HOUSE_TOKEN       access token, 16 or more characters. Pages from other computers must send it: the link is
                      https://<address>/#token=<token>
    HOUSE_PUBLIC      1: anyone who can reach the server may use it. With neither, only this computer can.
    PLANNER_URL       a Plan Spec v3 planner. Without it the robot's own rule planner reads the sentences
    HOUSE_STAGE       which surfaces blocks may be on: 1, 2 or 3 [see DEFAULT_STAGE]
    HOUSE_MAX_ROBOTS  robots at once [4]
    HOUSE_MAX_PAGES   pages at once, with a robot or waiting [20]
    HOUSE_IDLE_S      a page that sent no command for this long is closed and offers Resume [600]

Messages are described in ``protocol.py``. The design (one process per page, waiting line, limits, headers) follows
``projects/pickplace-abcd/src/pickplace_abcd/web/server.py`` at a2a03a3.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import ipaddress
import json
import logging
import os
import queue
import re
import threading
import time
from collections import Counter, deque
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response

from ..house import PROJECT
from ..planning.client import PlannerClient
from . import protocol
from .worker import Worker

log = logging.getLogger("house_fetch.web")

WEB = PROJECT / "web"
DEFAULT_STAGE = 3
COMMAND_GAP_S = 0.4                     # between typed commands or resets of one page, which waits a little longer itself
CONTROL_RATE = 50.0                     # control messages a second from one page; it sends about 10, more when keys change
SILENT_S = 60.0                         # a page pings every 20 s
RECLAIM_S = 120.0                       # someone is waiting: an unused robot is handed on after this long
PER_ADDRESS = 12                        # pages from one address: an office shares one
MAX_WAITING_MESSAGES = 500              # for a page that does not read
PLANNER_CHECK_S = 30.0
CLOSE_FULL, CLOSE_IDLE = 1013, 4000

HEADERS = {
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-cache",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Resource-Policy": "same-origin",
}
MEDIA = {".glb": "model/gltf-binary", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}


@dataclass(frozen=True)
class Settings:
    token: str | None = None
    public: bool = False
    planner_url: str | None = None
    stage: int = DEFAULT_STAGE
    max_robots: int = 4
    max_pages: int = 20
    idle_s: float = 600.0

    def __post_init__(self) -> None:
        if self.token is not None and not re.fullmatch(r"[A-Za-z0-9._~-]{16,}", self.token):
            raise ValueError("HOUSE_TOKEN: 16 or more letters, digits and . _ ~ -")
        if self.stage not in (1, 2, 3):
            raise ValueError("HOUSE_STAGE is 1, 2 or 3")
        if not 1 <= self.max_robots <= self.max_pages:
            raise ValueError("HOUSE_MAX_ROBOTS is 1 to HOUSE_MAX_PAGES")
        if not self.idle_s > 0:
            raise ValueError("HOUSE_IDLE_S is a positive number of seconds")

    @classmethod
    def from_environment(cls) -> Settings:
        e = os.environ.get
        return cls(e("HOUSE_TOKEN") or None, e("HOUSE_PUBLIC") == "1", e("PLANNER_URL") or None,
                   int(e("HOUSE_STAGE") or DEFAULT_STAGE), int(e("HOUSE_MAX_ROBOTS") or 4), int(e("HOUSE_MAX_PAGES") or 20),
                   float(e("HOUSE_IDLE_S") or 600))


class Page:
    """One browser page: its connection, what waits to be sent, and its robot once it has one."""

    def __init__(self, ws: WebSocket, address: str):
        self.ws, self.address = ws, address
        self.robot: Robot | None = None
        self.outgoing: deque[str] = deque()
        self.pose: str | None = None
        self.wake = asyncio.Event()
        self.closing = False
        self.heard = self.used = time.monotonic()           # any message; a command or a held key
        self.last_command = 0.0
        self.tokens, self.tokens_at = CONTROL_RATE, self.heard

    def push(self, kind: str, body: dict) -> None:
        if self.closing:
            return
        text = json.dumps({"type": kind, **body}, separators=(",", ":"))
        if kind == "state":
            self.pose = text                                # a slow page gets only the newest
        elif len(self.outgoing) < MAX_WAITING_MESSAGES:
            self.outgoing.append(text)
        else:
            self.closing = True
        self.wake.set()

    def error(self, code: str, message: str) -> None:
        self.push("error", {"code": code, "message": message})

    def may_control(self, now: float) -> bool:
        self.tokens = min(CONTROL_RATE, self.tokens + (now - self.tokens_at) * CONTROL_RATE)
        self.tokens_at = now
        if self.tokens < 1:
            return False
        self.tokens -= 1
        return True

    async def send_all(self) -> None:
        while not self.closing:
            await self.wake.wait()
            self.wake.clear()
            while self.outgoing:
                await self.ws.send_text(self.outgoing.popleft())
            if self.pose is not None:
                text, self.pose = self.pose, None
                await self.ws.send_text(text)


class Robot:
    """A page's robot: its process, and the thread that brings its messages to the event loop."""

    def __init__(self, hub: Hub, page: Page):
        self.hub, self.page = hub, page
        self.busy, self.ready, self.ended = "", False, False
        self.crashes = 0
        self.worker: Worker | None = None
        self.start()

    def start(self) -> None:
        if self.ended:
            return
        self.ready, self.busy = False, ""
        self.worker = self.hub.make_worker(self.hub.settings.planner_url, self.hub.settings.stage)
        threading.Thread(target=self._listen, args=(self.worker,), name="house-listen", daemon=True).start()

    def _listen(self, worker: Worker) -> None:
        loop = self.hub.loop
        while not self.ended:
            try:
                kind, body = worker.get(timeout=0.5)
            except queue.Empty:
                if worker.alive():
                    continue
                kind, body = "crash", {"error": "the process ended"}
            except (EOFError, OSError):
                kind, body = "crash", {"error": "the process's queue closed"}
            with contextlib.suppress(RuntimeError):         # the event loop closed: the server is stopping
                loop.call_soon_threadsafe(self._heard, kind, body)
            if kind == "crash":
                return

    def _heard(self, kind: str, body: dict) -> None:
        if self.ended:
            return
        if kind == "crash":
            return self._crashed(body["error"])
        if kind == "log":
            return note("program_error", error=body["error"])
        if kind == "ready":
            self.ready = True
            self.page.push("ready", {"planner": self.hub.planner})
            return
        if kind == "status":
            self.busy = body["busy"]
        elif kind == "result":
            self.hub.counts["commands"] += 1
            self.hub.counts[f"commands_{body['kind']}"] += 1
            note("result", **{k: body[k] for k in ("kind", "message", "label", "code", "seconds", "planner")})
        elif kind == "manual" and not body["on"]:
            self.hub.counts["drives"] += 1
            note("drive_end", **{k: body[k] for k in ("ok", "reason", "label", "reset")})
        self.page.push(kind, body)

    def _crashed(self, why: str) -> None:
        note("robot_crash", error=why)
        self.crashes += 1
        self.hub.counts["crashes"] += 1
        self.page.push("restarting", {"message": "The simulation stopped and is starting again"})
        self.ready, self.busy = False, ""
        self.hub.loop.call_later(min(30, 2 ** min(self.crashes, 5)), self.start)

    async def stop(self) -> None:
        self.ended = True
        with contextlib.suppress(Exception):
            await asyncio.to_thread(self.worker.stop)


class Hub:
    """Who has a robot, who waits, and what the planner is doing."""

    def __init__(self, settings: Settings, make_worker: Callable[[str | None, int], Worker] = Worker):
        self.settings, self.make_worker = settings, make_worker
        self.pages: set[Page] = set()
        self.waiting: deque[Page] = deque()
        self.stopping: set[asyncio.Task] = set()
        self.counts: Counter = Counter()
        self.planner: dict = {"mode": "service" if settings.planner_url else "rules", "healthy": None}
        self.loop: asyncio.AbstractEventLoop | None = None
        self.open = False

    @property
    def robots(self) -> list[Robot]:
        return [p.robot for p in self.pages if p.robot]

    def full(self, address: str) -> bool:
        return len(self.pages) >= self.settings.max_pages or sum(p.address == address for p in self.pages) >= PER_ADDRESS

    def join(self, page: Page) -> None:
        self.pages.add(page)
        self.waiting.append(page)
        self._hand_out()

    def leave(self, page: Page) -> None:
        """The page is gone: its robot stops, the next in line gets one. Safe to call twice."""
        self.pages.discard(page)
        with contextlib.suppress(ValueError):
            self.waiting.remove(page)
        if robot := page.robot:
            page.robot = None
            task = asyncio.ensure_future(robot.stop())
            self.stopping.add(task)
            task.add_done_callback(self.stopping.discard)
        self._hand_out()

    def _hand_out(self) -> None:
        while self.open and self.waiting and len(self.robots) < self.settings.max_robots:
            page = self.waiting.popleft()
            if not page.closing:
                page.used = time.monotonic()
                page.robot = Robot(self, page)
                note("robot_start", robots=len(self.robots), waiting=len(self.waiting))
        for i, page in enumerate(self.waiting):
            page.push("queue", {"position": i + 1, "robots": self.settings.max_robots})

    def heard(self, page: Page, msg: object) -> None:
        now = time.monotonic()
        page.heard = now
        if isinstance(msg, dict) and msg.get("type") == "ping":
            return page.push("pong", {})
        try:
            order = protocol.read(msg)
        except protocol.Bad as e:
            return page.error("bad_message", str(e))
        robot = page.robot
        if robot is None or not robot.ready:
            if order[0] != "controls":
                page.error("not_ready", "The robot is starting" if robot else "All robots are in use: you are in line")
            return
        if order[0] in ("controls", "event"):
            if not page.may_control(now):
                return                                      # the next message, 100 ms later, says it again
            if order[0] == "event" or order[1]:
                page.used = now
        else:
            if order[0] != "drive" and now - page.last_command < COMMAND_GAP_S:
                return page.error("too_fast", "One moment, please")
            page.last_command = page.used = now
        robot.worker.send(order)

    # -- upkeep ------------------------------------------------------------------------------------------------------------

    async def start(self) -> None:
        self.loop, self.open = asyncio.get_running_loop(), True

    async def stop(self) -> None:
        self.open = False
        await asyncio.gather(*(r.stop() for r in self.robots), *self.stopping, return_exceptions=True)

    async def keep_house(self) -> None:
        """Close pages that are gone or unused; ask the planner how it is."""
        s, planner, checked = self.settings, PlannerClient(self.settings.planner_url), -PLANNER_CHECK_S
        while True:
            now = time.monotonic()
            limit = min(s.idle_s, RECLAIM_S) if self.waiting else s.idle_s
            for page in list(self.pages):
                silent = now - page.heard > SILENT_S
                unused = page.robot and not page.robot.busy and now - page.used > limit
                if silent or unused:
                    page.closing = True
                    note("page_closed", why="silent" if silent else "idle")
                    await _close(page.ws, 1001 if silent else CLOSE_IDLE, "silent" if silent else "idle")
                    self.leave(page)
            if s.planner_url and now - checked >= PLANNER_CHECK_S:
                checked = now
                health = await asyncio.to_thread(planner.health)
                info = {"mode": "service", "healthy": bool(health), "version": (health or {}).get("planner_version")}
                if info != self.planner:
                    self.planner = info
                    for page in self.pages:
                        page.push("planner", info)
            await asyncio.sleep(min(5.0, limit / 4))


def note(event: str, **what) -> None:
    """One line of JSON per event: what happened, never who."""
    log.info(json.dumps({"event": event, **what}, default=str))


def is_this_computer(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return address == "testclient"


def headers_for(request: Request) -> dict[str, str]:
    host = request.headers.get("host", "")
    sockets = f" ws://{host} wss://{host}" if re.fullmatch(r"[A-Za-z0-9.\-:\[\]]{1,255}", host) else ""
    policy = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
              f"connect-src 'self'{sockets}; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
    extra = {"Strict-Transport-Security": "max-age=31536000"} if request.url.scheme == "https" else {}
    return HEADERS | {"Content-Security-Policy": policy} | extra


def page_files(folder: Path = WEB) -> dict[str, Path]:
    """Every file of the page by its address, fixed at start: nothing in a request ever becomes a path."""
    return {f.relative_to(folder).as_posix(): f for f in folder.rglob("*") if f.is_file() and f.suffix in MEDIA}


def create_app(settings: Settings | None = None, make_worker: Callable[[str | None, int], Worker] = Worker) -> FastAPI:
    s = settings or Settings()
    hub, files = Hub(s, make_worker), page_files()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await hub.start()
        upkeep = asyncio.create_task(hub.keep_house())
        try:
            yield
        finally:
            upkeep.cancel()
            await hub.stop()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.hub = hub

    @app.middleware("http")
    async def add_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(headers_for(request))
        return response

    @app.get("/healthz")
    async def healthz() -> JSONResponse:
        return JSONResponse({"status": "ok" if hub.open else "stopping", "robots": len(hub.robots), "max_robots": s.max_robots,
                             "pages": len(hub.pages), "waiting": len(hub.waiting), "stage": s.stage, "planner": hub.planner,
                             "counts": dict(hub.counts)}, 200 if hub.open else 503)

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(WEB / "index.html", media_type="text/html")

    @app.get("/static/{name:path}")
    async def static(name: str) -> Response:
        file = files.get(name)
        return FileResponse(file, media_type=MEDIA[file.suffix]) if file else Response(status_code=404)

    @app.websocket("/ws")
    async def socket(ws: WebSocket) -> None:
        address = ws.client.host if ws.client else "?"
        if not _same_origin(ws):
            return await _close(ws, 1008, "origin")
        await ws.accept()                                   # also when full: only an accepted page can be told why
        if hub.full(address):
            return await _close(ws, CLOSE_FULL, "full")
        try:
            hello = json.loads(await asyncio.wait_for(ws.receive_text(), timeout=10))
        except (TimeoutError, ValueError, WebSocketDisconnect):
            return await _close(ws, 1008, "hello")
        if not _allowed(s, address, hello):
            return await _close(ws, 1008, "token")
        if hub.full(address):
            return await _close(ws, CLOSE_FULL, "full")
        page = Page(ws, address)
        sender = asyncio.create_task(page.send_all())
        hub.join(page)
        try:
            while not page.closing:
                text = await ws.receive_text()
                if len(text) > protocol.MAX_MESSAGE:
                    break
                hub.heard(page, json.loads(text))
        except (WebSocketDisconnect, RuntimeError, ValueError):
            pass
        finally:
            page.closing = True
            hub.leave(page)
            sender.cancel()
            with contextlib.suppress(BaseException):
                await sender
            await _close(ws, 1000, "bye")

    return app


def _allowed(s: Settings, address: str, hello: object) -> bool:
    if s.public:
        return True
    if s.token is None:
        return is_this_computer(address)
    given = hello.get("token") if isinstance(hello, dict) else None
    return isinstance(given, str) and hmac.compare_digest(given.encode(), s.token.encode())


def _same_origin(ws: WebSocket) -> bool:
    """Another site's page must not reach a robot on this computer through the visitor's browser."""
    origin = ws.headers.get("origin")
    return origin is None or re.sub(r"^https?://", "", origin) == ws.headers.get("host")


async def _close(ws: WebSocket, code: int, reason: str) -> None:
    with contextlib.suppress(Exception):
        await ws.close(code=code, reason=reason)


def serve() -> FastAPI:
    """For ``uvicorn --factory``: settings from the environment."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return create_app(Settings.from_environment())
