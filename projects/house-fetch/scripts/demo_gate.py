"""Gate R10: typed commands through the demo's own path, as visitors send them. Exit code 1 if anything failed.

    python scripts/demo_gate.py --commands 300 --pages 10                              a server of its own on this computer
    HOUSE_TOKEN=... python scripts/demo_gate.py --url https://<address> --pages 2      a server that is already running

Every page opens a WebSocket like the browser does and gets its own robot in its own process. It presses Reset, asks for the
three blocks one after another with sentences nobody has tuned on, then presses Reset again. One command in ten names a
colour that is not there, one in ten must be refused. What happened is judged from the poses the page receives.

The robots move in real time: about 50 s for a command, so ten pages need about half an hour for 300.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import random
import socket
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import websockets

from house_fetch import limits, runner
from house_fetch.gates import Condition, Result
from house_fetch.planning import sentences
from house_fetch.planning.sentences import OBJECTS, ROOMS

SLOT_M, HOME_M, HOME_RAD = 0.05, 0.05, math.radians(5)
GAP_S = 0.5                             # the server allows one command or reset in 0.4 s
PING_S = 20.0                           # as the page does (web/app.js): one not heard from for 60 s is closed (H52)


class Page:
    def __init__(self, ws):
        self.ws, self.last, self.beats = ws, {}, Counter()

    async def read(self) -> None:
        async for raw in self.ws:
            m = json.loads(raw)
            self.last[m["type"]] = m
            self.beats[m["type"]] += 1

    async def ping(self) -> None:
        while True:
            await asyncio.sleep(PING_S)
            await self.send("ping")

    async def until(self, kind: str, after: int, seconds: float) -> dict:
        end = time.monotonic() + seconds
        while self.beats[kind] <= after:
            if time.monotonic() > end:
                raise TimeoutError(f"no {kind!r} within {seconds:.0f} s")
            await asyncio.sleep(0.02)
        return self.last[kind]

    async def send(self, kind: str, **more) -> None:
        await self.ws.send(json.dumps({"type": kind, **more}))

    async def ask(self, answer: str, seconds: float, kind: str, **more) -> dict:
        """Send, then wait for the answer and for the poses after it."""
        n = self.beats[answer]
        await self.send(kind, **more)
        got = await self.until(answer, n, seconds)
        await self.until("state", self.beats["state"], 5)
        return got

    async def reset(self) -> None:
        """A new house. Never right after a command: the server would only say "one moment", also when that command failed at once (H55)."""
        await asyncio.sleep(GAP_S)
        await self.ask("world", 20, "reset")

    def in_room(self, room: str) -> str | None:
        """The block that is really in a room."""
        x0, y0, x1, y1 = self.last["scene"]["rooms"][room]
        for b, p in zip(self.last["scene"]["blocks"], self.last["state"]["blocks"], strict=True):
            if x0 < p[0] < x1 and y0 < p[1] < y1:
                return b["name"]
        return None

    def judge(self, out: dict, want: dict) -> str:
        """Why the command did not do what it should, or ''."""
        scene, s = self.last["scene"], self.last["state"]
        if out["kind"] not in want["kinds"] or (want.get("code") and out["code"] != want["code"]):
            return f"{out['kind']} {out['code'] or out['label']}: {out['message']}"
        if out["planner"] == "fallback":
            return "the planner service did not answer"
        x, y, turn = s["base"]
        hx, hy, ht = scene["home"]
        if math.hypot(x - hx, y - hy) > HOME_M or abs(math.remainder(turn - ht, math.tau)) > HOME_RAD or s["held"]:
            return "not at home with an empty hand"
        if block := want.get("block"):
            names = [b["name"] for b in scene["blocks"]]
            bx, by, bz = s["blocks"][names.index(block)][:3]
            sx, sy = scene["slots"][out["slot"]]
            if out["block"] != block:
                return f"brought {out['block']}, not {block}"
            if math.hypot(bx - sx, by - sy) > SLOT_M or abs(bz - scene["slot_height"] - scene["block_size"] / 2) > 0.004:
                return f"the block is {1000 * math.hypot(bx - sx, by - sy):.0f} mm from slot {out['slot'] + 1}"
            if out["seconds"] > limits.COMMAND_MAX_S:
                return f"took {out['seconds']} s"
        return ""


class Gate:
    def __init__(self, commands: int, first: int):
        self.left, self.first, self.results = commands, first, defaultdict(list)
        key = f"demo gate {first}"
        self.random = random.Random(key)
        per = commands // 12 + 3
        self.fetches = {}
        for s in sentences.fetches(key, per):
            self.fetches.setdefault((s.object, s.room), []).append(s.instruction)
        self.refusals = sentences.refusals(key, commands // 6 + 1)
        self.random.shuffle(self.refusals)

    def next(self, page: Page, room: str) -> tuple[str, dict]:
        """A sentence, and what must happen."""
        block, dice = page.in_room(room), self.random.random()
        if dice < 0.1 and self.refusals:
            s = self.refusals.pop()
            return s.instruction, {"what": "refused", "kinds": ("refused",), "code": s.code}
        others = [b for b in OBJECTS[:3] if b not in (block, *(x for x in page.last["status"]["slots"] if x))]
        if dice < 0.2 and others:
            return self.fetches[self.random.choice(others), room].pop(), {"what": "another colour", "kinds": ("nothing",)}
        named = block if self.random.random() < 0.75 else "ANY_BLOCK"
        return self.fetches[named, room].pop(), {"what": "fetched", "kinds": ("success", "recovered"), "block": block}

    @property
    def done(self) -> int:
        return sum(len(r) for r in self.results.values())

    async def visitor(self, url: str, token: str | None, number: int) -> None:
        async with websockets.connect(url, max_size=2**22, open_timeout=60) as ws:
            page = Page(ws)
            beside = [asyncio.create_task(page.read()), asyncio.create_task(page.ping())]
            try:
                await page.send("hello", **({"token": token} if token else {}))
                await page.until("ready", 0, 180)
                await asyncio.sleep(GAP_S * number / 10)
                while self.left > 0:
                    await page.reset()
                    for room in self.random.sample(ROOMS, 3):
                        delivered = False
                        while self.left > 0 and not delivered:
                            self.left -= 1
                            await asyncio.sleep(GAP_S)
                            delivered = await self.command(page, room)
            finally:
                for task in beside:
                    task.cancel()

    async def command(self, page: Page, room: str) -> bool:
        text, want = self.next(page, room)
        try:
            out = await page.ask("result", limits.COMMAND_MAX_S + 30, "instruct", text=text)
            why, numbers = page.judge(out, want), {"s": out["seconds"]}
        except (TimeoutError, websockets.ConnectionClosed) as e:
            out, why, numbers = {"label": "connection"}, f"{type(e).__name__}: {e}", {}
        self.note(want["what"], out["label"] if why else "", f"{text!r}: {why}" if why else "", numbers)
        if why:
            await page.reset()
        elif self.done % 25 == 0:
            print(f"  {self.done} commands", flush=True)
        return want["what"] == "fetched"

    def note(self, what: str, label: str, why: str, numbers: dict[str, float]) -> None:
        self.results[what].append(Result(not why, self.first, label, why, numbers))
        if why:
            print(f"  FAILED {what}: {label}: {why}", flush=True)


def own_server(stage: int, pages: int) -> tuple[str, subprocess.Popen]:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "HOUSE_STAGE": str(stage), "HOUSE_MAX_ROBOTS": str(pages), "OMP_NUM_THREADS": "1", "LP_NUM_THREADS": "1"}
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "--factory", "house_fetch.web.server:serve", "--port", str(port),
                          "--log-level", "warning", "--no-access-log"], env=env)
    for _ in range(100):
        time.sleep(0.2)
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return f"http://127.0.0.1:{port}", p
    p.kill()
    raise SystemExit("the server did not start")


async def everyone(gate: Gate, url: str, token: str | None, pages: int) -> None:
    ws = url.rstrip("/").replace("http", "ws", 1) + "/ws"
    results = await asyncio.gather(*(gate.visitor(ws, token, i) for i in range(pages)), return_exceptions=True)
    for e in results:
        if isinstance(e, BaseException):
            gate.note("page ended", "connection", f"{type(e).__name__}: {e}", {})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", help="a running server; without it this script starts one")
    ap.add_argument("--commands", type=int, default=300)
    ap.add_argument("--pages", type=int, default=10, help="visitors at the same time (a server takes 12 from one address)")
    ap.add_argument("--stage", type=int, choices=(1, 2, 3), default=3, help="for the server this script starts")
    ap.add_argument("--first", type=int, default=145000, help="the sentences are drawn with this number")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    gate, server, t0 = Gate(a.commands, a.first), None, time.time()
    url = a.url
    if not url:
        url, server = own_server(a.stage, a.pages)
    print(f"gate R10, commit {runner.commit()}, {a.pages} pages at once, stage {'as the server is set' if a.url else a.stage}\n"
          f"$ python {' '.join(sys.argv)}", flush=True)
    try:
        asyncio.run(everyone(gate, url, os.environ.get("HOUSE_TOKEN"), a.pages))
    finally:
        if server:
            server.terminate()
            server.wait(20)
    failed = sum(not r.ok for rs in gate.results.values() for r in rs)
    for what, rs in gate.results.items():
        print(runner.report(Condition(what, gate.command, range(a.first, a.first + 1)), rs))
    bad, whole = failed or gate.done < a.commands, a.commands >= 300 and a.pages >= 10
    print(f"{'FAILED' if bad else 'PASSED' if whole else 'passed (smaller than the gate)'}: {gate.done} commands, "
          f"{failed} failures, {(time.time() - t0) / 60:.1f} min")
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        conditions = [{"name": what, "seeds": [a.first, a.first], "of": len(rs), "runs": len(rs),
                       "failures": [vars(r) for r in rs if not r.ok], "numbers": runner.summary(rs)} for what, rs in gate.results.items()]
        a.out.write_text(json.dumps({"gate": "R10", "commit": runner.commit(), "command": sys.argv, "whole": whole,
                                     "conditions": conditions}, indent=1) + "\n")
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main())
