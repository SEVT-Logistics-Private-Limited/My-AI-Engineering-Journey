"""The joint tests with the planner side, J2 and J3 (docs/PLAN.md, section 9), over HTTP and with the whole robot.

``case``    one of the 100 shared cases of the spec: the planner's answer is the agreed one
``fetch``   a sentence nobody has seen, in a new world where the named block is in the named room: the plan came from the
            planner service and is the right one, and the right block ends on the drop table
``refusal`` a sentence that must be refused: the right code from the service, and nothing moves

The sentences are drawn with the planner's frozen release commit as the key (``planning/sentences.py``).
"""

from __future__ import annotations

import json
import multiprocessing as mp
import time
from functools import cache, partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

from .executor import block_words
from .gates import Bench, Condition, Result, bench, guarded, in_use, judge_fetch
from .house import FETCH_ROOMS
from .planning import sentences
from .planning.client import Answer, PlannerClient
from .planning.sentences import Sentence
from .planning.spec import SPEC, VERSION, reference

PAIRS = len(sentences.OBJECTS) * len(sentences.ROOMS)


class Listener(PlannerClient):
    """The robot's own client; it keeps the last answer for the judge."""

    last: Answer | None = None

    def ask(self, request: dict) -> Answer:
        self.last = super().ask(request)
        return self.last


@cache
def client(url: str) -> Listener:
    return Listener(url)


def shared_cases() -> list[dict]:
    return [json.loads(x) for x in (SPEC / "plan_cases_v3.jsonl").read_text(encoding="utf-8").splitlines()]


def said(answer: Answer | None) -> str:
    if answer is None:
        return "was not asked"
    if answer.plan is None:
        words = answer.code
    else:
        words = f"{answer.plan['steps'][1]['object']} from {answer.plan['steps'][0]['location']}"
    return words + ("" if answer.source == "service" else f" ({answer.source}: {answer.detail})")


@guarded
def case(seed: int, url: str, first: int) -> Result:
    c = shared_cases()[seed - first]
    answer, want = client(url).ask(c["request"]), c["expected"]
    ok = answer.source == "service" and (answer.plan["steps"] if answer.plan else answer.code) == want.get("steps", want.get("code"))
    return Result(ok, seed, "" if ok else "plan", "" if ok else f"{c['case_id']}: answered {said(answer)}, expected {json.dumps(want)}",
                  {"planner ms": 1000 * answer.seconds})


def _world(seed: int, stage: int, put: tuple[str, str] | None = None) -> tuple[Bench, np.random.Generator]:
    """A new world; from stage 2 the block may be on any surface of its room."""
    b, rng = bench(), np.random.default_rng(seed)
    use = in_use(b)
    if stage > 1:
        use = {r: str(rng.choice([s.name for s in b.kit.house.fetch_surfaces(r, stage)])) for r in FETCH_ROOMS}
    b.reset(seed, use, slip=stage == 3, put=put)
    b.commander.executor.use_stage(stage, None if stage == 3 else use)
    return b, rng


@guarded
def fetch(seed: int, url: str, first: int, stage: int, asked: list[Sentence]) -> Result:
    s, planner = asked[seed - first], client(url)
    named = s.object if s.object != "ANY_BLOCK" else sentences.OBJECTS[seed % 3]
    b, _ = _world(seed, stage, (named, s.room))
    planner.last, b.commander.planner = None, planner
    try:
        out = b.commander.say(s.instruction)
    finally:
        b.commander.planner = PlannerClient()
    answer = planner.last
    if not answer or answer.source != "service" or not answer.plan or answer.plan["steps"] != reference.steps(s.object, s.room):
        return Result(False, seed, "plan", f"{s.instruction!r}: answered {said(answer)}, expected {s.object} from {s.room}")
    label, why, off = judge_fetch(b, out, named, next(p.surface for p in b.kit.world.placements if p.block == named))
    return Result(not label, seed, label, f"{s.instruction!r} ({block_words(named)}): {why}" if why else "",
                  {"planner ms": 1000 * answer.seconds, "slot mm": off, "s": out.seconds, **b.referee.estimate()})


@guarded
def refusal(seed: int, url: str, first: int, stage: int, asked: list[Sentence]) -> Result:
    s, planner = asked[seed - first], client(url)
    b, _ = _world(seed, stage)
    before = b.kit.world.data.qpos.copy()
    planner.last, b.commander.planner = None, planner
    try:
        out = b.commander.say(s.instruction)
    finally:
        b.commander.planner = PlannerClient()
    answer = planner.last
    if not answer or answer.source != "service" or answer.plan or answer.code != s.code or out.kind != "refused":
        return Result(False, seed, "plan", f"{s.instruction!r}: answered {said(answer)}, expected {s.code} ({s.kind})")
    moved = b.kit.robot.time > 0 or not np.array_equal(before, b.kit.world.data.qpos)
    return Result(not moved, seed, "limit" if moved else "", "something moved" if moved else "", {"planner ms": 1000 * answer.seconds})


def conditions(url: str, key: str, first: int, stage: int = 1, per_pair: int = sentences.PER_PAIR, per_kind: int = sentences.PER_KIND,
               exclude: tuple[str, ...] = ()) -> list[Condition]:
    n, m, cases = PAIRS * per_pair, len(sentences.KINDS) * per_kind, len(shared_cases())
    asked = sentences.fetches(key, per_pair, exclude)
    refused = sentences.refusals(key, per_kind, exclude)
    return [Condition("shared cases over HTTP", partial(case, url=url, first=0), range(cases)),
            Condition("fetches, new sentences", partial(fetch, url=url, first=first, stage=stage, asked=asked), range(first, first + n)),
            Condition("refusals, new sentences", partial(refusal, url=url, first=first + n, stage=stage, asked=refused),
                      range(first + n, first + n + m))]


def read_sentences(path: Path) -> list[str]:
    """A file of sentences the planner side has already used: one per line, or JSON lines with an ``instruction``."""
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line) if line.lstrip().startswith("{") else {"instruction": line}
            out.append(str(row.get("instruction", row.get("request", {}).get("instruction", ""))))
    return out


def awake(url: str, seconds: float = 180.0) -> dict | None:
    """The planner's ``/healthz`` answer. A service that scaled to zero gets time to start."""
    c, end = PlannerClient(url), time.monotonic() + seconds
    while not (health := c.health()) and time.monotonic() < end:
        time.sleep(3)
    c.close()
    return health


# -- a stand-in planner, for a rehearsal without the planner side ------------------------------------------------------------------

class _Reference(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        self._send(200, {"status": "ok", "spec_version": VERSION, "planner_version": "reference", "reader": "rules"})

    def do_POST(self) -> None:
        try:
            asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        except ValueError:
            asked = None
        self._send(*reference.plan(asked))

    def log_message(self, *what: object) -> None:
        pass


def _serve(port: mp.Queue) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Reference)
    port.put(server.server_address[1])
    server.serve_forever()


def stand_in() -> tuple[str, mp.process.BaseProcess]:
    """The reference planner behind real HTTP on this computer. Returns its address and its process."""
    ctx = mp.get_context("spawn")
    port = ctx.Queue()
    p = ctx.Process(target=_serve, args=(port,), daemon=True)
    p.start()
    return f"http://127.0.0.1:{port.get(timeout=30)}", p
