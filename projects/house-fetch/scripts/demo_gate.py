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
from collections import Counter
from pathlib import Path

import websockets

from house_fetch import limits, runner
from house_fetch.planning import sentences
from house_fetch.planning.sentences import OBJECTS, ROOMS

SLOT_M, HOME_M, HOME_RAD = 0.05, 0.05, math.radians(5)
GAP_S = 2.1                             # the server allows one command or reset in 2 s


class Page:
    def __init__(self, ws):
        self.ws, self.last, self.beats = ws, {}, Counter()

    async def read(self) -> None:
        async for raw in self.ws:
            m = json.loads(raw)
            self.last[m["type"]] = m
            self.beats[m["type"]] += 1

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
    def __init__(self, commands: int, key: str):
        self.left, self.done, self.failed, self.kinds, self.seconds = commands, 0, [], Counter(), []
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

    async def visitor(self, url: str, token: str | None, number: int) -> None:
        async with websockets.connect(url, max_size=2**22, open_timeout=60) as ws:
            page = Page(ws)
            reading = asyncio.create_task(page.read())
            try:
                await page.send("hello", **({"token": token} if token else {}))
                await page.until("ready", 0, 180)
                await asyncio.sleep(GAP_S * number / 10)
                while self.left > 0:
                    await page.ask("world", 20, "reset")
                    for room in self.random.sample(ROOMS, 3):
                        delivered = False
                        while self.left > 0 and not delivered:
                            self.left -= 1
                            await asyncio.sleep(GAP_S)
                            delivered = await self.command(page, room)
            finally:
                reading.cancel()

    async def command(self, page: Page, room: str) -> bool:
        text, want = self.next(page, room)
        try:
            out = await page.ask("result", limits.COMMAND_MAX_S + 30, "instruct", text=text)
            why = page.judge(out, want)
            self.seconds.append(out["seconds"])
        except (TimeoutError, websockets.ConnectionClosed) as e:
            out, why = {"kind": "none"}, f"{type(e).__name__}: {e}"
        self.done += 1
        self.kinds[want["what"]] += 1
        if why:
            self.failed.append({"text": text, "expected": want, "why": why})
            print(f"  FAILED {text!r}: {why}", flush=True)
            await page.ask("world", 20, "reset")
        elif self.done % 25 == 0:
            print(f"  {self.done} commands", flush=True)
        return want["what"] == "fetched"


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
            gate.failed.append({"text": "", "expected": {}, "why": f"a page ended: {type(e).__name__}: {e}"})
            print(f"  FAILED {gate.failed[-1]['why']}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", help="a running server; without it this script starts one")
    ap.add_argument("--commands", type=int, default=300)
    ap.add_argument("--pages", type=int, default=10, help="visitors at the same time (a server takes 12 from one address)")
    ap.add_argument("--stage", type=int, choices=(1, 2, 3), default=3, help="for the server this script starts")
    ap.add_argument("--first", type=int, default=145000, help="the sentences are drawn with this number")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    gate, server, t0 = Gate(a.commands, f"demo gate {a.first}"), None, time.time()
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
    bad = len(gate.failed) or int(gate.done < a.commands)
    times = f", robot time {sum(gate.seconds) / len(gate.seconds):.0f} s (longest {max(gate.seconds):.0f} s)" if gate.seconds else ""
    print(f"{dict(gate.kinds)}{times}")
    print(f"{'FAILED' if bad else 'PASSED' if a.commands >= 300 else 'passed (smaller than the gate)'}: {gate.done} commands, "
          f"{len(gate.failed)} failures, {(time.time() - t0) / 60:.1f} min")
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps({"gate": "R10", "commit": runner.commit(), "command": sys.argv, "commands": gate.done, "pages": a.pages,
                                     "kinds": gate.kinds, "failures": gate.failed}, indent=1) + "\n")
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main())
