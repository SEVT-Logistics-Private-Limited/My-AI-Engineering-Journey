"""Many visitors at once on the web demo: each must get its own robot, and one more than the cap must wait in line.

    python scripts/multi_user_check.py --url ws://127.0.0.1:8000/ws --pages 10 --rounds 3
    python scripts/multi_user_check.py --url wss://<app>/ws --pages 10 --extra 1      # the live app (public mode)

Every page: joins, waits for its robot ("ready"), then per round types a move to a station other than where its own
block is and requires "Done" there, then takes the controls, holds "forward" for 2 s and hands back. Its block must
only ever move by its own commands (a shared robot would move it under another page). ``--extra`` pages join once
the first ``--pages`` are working: each must be told it is in line, and must get a robot when a page leaves (the
first pages leave after their rounds). Optional ``--pid``: the server's process id, to report its CPU and memory
with its children (the robots). The token, if the app needs one, comes from ABCD_TOKEN (never the command line).

Exit code 0 only if every page passed every check. Each failure is printed with its page, round and stage
(``join`` / ``command`` / ``drive`` / ``line``).
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import sys
import time
from collections import Counter

import websockets

STATIONS = ("STATION_A", "STATION_B", "STATION_C", "STATION_D")
COMMAND_LIMIT_S = 90.0
JOIN_LIMIT_S = 60.0
PING_S = 20.0                   # as the page does: the server closes a page silent for 90 s


class Page:
    def __init__(self, name: str, url: str, token: str):
        self.name, self.url, self.token = name, url, token
        self.ws = None
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.status: dict = {}
        self.queue_positions: list[int] = []
        self.failures: list[tuple[str, str, str]] = []
        self.times: Counter = Counter()
        self.command_s: list[float] = []
        self.commands_ok = 0
        self.drives_ok = 0
        self.reader: asyncio.Task | None = None
        self.pinger: asyncio.Task | None = None

    async def open(self) -> None:
        self.ws = await websockets.connect(self.url, max_size=2**22, open_timeout=30)
        self.reader = asyncio.create_task(self._read())
        await self.ws.send(json.dumps({"type": "hello", "token": self.token, "client": "multi-user-check/1"}))
        self.pinger = asyncio.create_task(self._ping())

    async def _ping(self) -> None:
        with contextlib.suppress(websockets.ConnectionClosed):
            while True:
                await asyncio.sleep(PING_S)
                await self.ws.send('{"type":"ping"}')

    async def _read(self) -> None:
        try:
            async for text in self.ws:
                msg = json.loads(text)
                if msg.get("type") == "state":
                    continue
                if msg.get("type") == "status":
                    self.status = msg
                if msg.get("type") == "queue":
                    self.queue_positions.append(msg["position"])
                await self.inbox.put(msg)
        except websockets.ConnectionClosed:
            pass
        # A clean close ends the loop without an exception: either way, whoever waits must hear of it.
        rcvd = getattr(self.ws, "close_rcvd", None)
        await self.inbox.put({"type": "_closed", "code": rcvd.code if rcvd else None,
                              "reason": rcvd.reason if rcvd else None})

    async def until(self, pred, limit: float) -> dict | None:
        end = time.monotonic() + limit
        while (left := end - time.monotonic()) > 0:
            try:
                msg = await asyncio.wait_for(self.inbox.get(), left)
            except asyncio.TimeoutError:
                return None
            if msg.get("type") == "_closed":
                return msg
            if pred(msg):
                return msg
        return None

    def fail(self, rnd: str, stage: str, why: str) -> None:
        self.failures.append((rnd, stage, why))
        print(f"  FAIL {self.name} round {rnd} [{stage}]: {why}", flush=True)

    async def wait_ready(self, limit: float = JOIN_LIMIT_S) -> bool:
        t0 = time.monotonic()
        msg = await self.until(lambda m: m.get("type") == "status" and m.get("ready"), limit)
        if not msg or msg.get("type") == "_closed":
            self.fail("-", "join", f"no robot within {limit:.0f} s ({msg})")
            return False
        self.times["ready_s"] = round(time.monotonic() - t0, 2)
        return True

    async def command(self, rnd: str) -> bool:
        here = self.status.get("block_at")
        dest = next(s for s in STATIONS[STATIONS.index(here) + 1:] + STATIONS if s != here) if here else "STATION_C"
        t0 = time.monotonic()
        await self.ws.send(json.dumps({"type": "instruct", "text": f"move the block to station {dest[-1]}"}))
        msg = await self.until(lambda m: m.get("type") in ("result", "error"), COMMAND_LIMIT_S)
        if not msg or msg.get("type") != "result":
            self.fail(rnd, "command", f"no result: {msg}")
            return False
        if msg.get("outcome") != "success" or msg.get("block_at") != dest:
            self.fail(rnd, "command", f"to {dest}: {msg.get('outcome')} {msg.get('stage')} {msg.get('reason')}")
            return False
        self.command_s.append(time.monotonic() - t0)
        idle = await self.until(lambda m: m.get("type") == "status" and not m.get("busy"), 30)
        if not idle or idle.get("block_at") != dest:
            self.fail(rnd, "command", f"block not at {dest} after Done: {idle}")
            return False
        self.commands_ok += 1
        return True

    async def drive(self, rnd: str) -> bool:
        await asyncio.sleep(2.1)                                  # the server's take / hand-back gap
        await self.ws.send(json.dumps({"type": "drive", "on": True}))
        msg = await self.until(lambda m: m.get("type") in ("manual", "error") and (m.get("on") or m["type"] == "error"),
                               20)
        if not msg or msg.get("type") != "manual":
            self.fail(rnd, "drive", f"controls not given: {msg}")
            return False
        for _ in range(20):
            await self.ws.send(json.dumps({"type": "controls", "held": ["forward"]}))
            await asyncio.sleep(0.1)
        await self.ws.send(json.dumps({"type": "controls", "held": []}))
        await asyncio.sleep(2.1)
        await self.ws.send(json.dumps({"type": "drive", "on": False}))
        end = await self.until(lambda m: (m.get("type") == "manual" and m.get("on") is False)
                               or m.get("type") == "error", 30)
        if not end or end.get("type") != "manual" or end.get("stopped") or end.get("reset"):
            self.fail(rnd, "drive", f"hand-back: {end}")
            return False
        idle = await self.until(lambda m: m.get("type") == "status" and not m.get("busy"), 30)
        if not idle:
            self.fail(rnd, "drive", "still busy after the hand-back")
            return False
        self.drives_ok += 1
        return True

    async def close(self) -> None:
        if self.pinger is not None:
            self.pinger.cancel()
        if self.ws is not None:
            await self.ws.close()
        if self.reader is not None:
            await asyncio.gather(self.reader, return_exceptions=True)


async def sample(pid: int | None, stop: asyncio.Event, out: dict) -> None:
    if pid is None:
        return
    import psutil

    root = psutil.Process(pid)
    seen: dict[int, psutil.Process] = {}
    cpu, rss = [], []
    while not stop.is_set():
        procs = [root, *root.children(recursive=True)]
        for p in procs:
            if p.pid not in seen:
                seen[p.pid] = p
                p.cpu_percent(None)
        await asyncio.sleep(2.0)
        total_cpu = total_rss = 0.0
        for p in procs:
            try:
                total_cpu += seen[p.pid].cpu_percent(None) / 100
                total_rss += p.memory_info().rss / 2**20
            except psutil.NoSuchProcess:
                pass
        cpu.append(total_cpu)
        rss.append(total_rss)
    out.update(cpu_mean=sum(cpu[1:]) / max(1, len(cpu) - 1), cpu_max=max(cpu, default=0), rss_max=max(rss, default=0))


async def main(args) -> int:
    token = os.environ.get("ABCD_TOKEN", "")
    pages = [Page(f"p{i + 1:02d}", args.url, token) for i in range(args.pages)]
    extra = [Page(f"x{i + 1:02d}", args.url, token) for i in range(args.extra)]
    stop, usage = asyncio.Event(), {}
    sampler = asyncio.create_task(sample(args.pid, stop, usage))
    t0 = time.monotonic()
    await asyncio.gather(*(p.open() for p in pages))
    joined = await asyncio.gather(*(p.wait_ready() for p in pages))
    print(f"{sum(joined)}/{len(pages)} pages have a robot", flush=True)

    async def work(p: Page) -> None:
        for r in range(1, args.rounds + 1):
            if not await p.command(str(r)) or not await p.drive(str(r)):
                break
        await p.close()

    async def wait_in_line(p: Page) -> None:
        await p.open()
        first = await p.until(lambda m: m.get("type") in ("queue", "status"), 20)
        if not first or first.get("type") != "queue":
            p.fail("-", "line", f"expected a place in line, got {first}")
            return await p.close()
        # A robot frees when a first page finishes its rounds (about a minute a round when all are busy).
        if not await p.wait_ready(JOIN_LIMIT_S + args.rounds * 120):
            return await p.close()
        await work(p)

    if all(joined):
        await asyncio.gather(*(work(p) for p in pages), *(wait_in_line(p) for p in extra))
    stop.set()
    await sampler
    wall = time.monotonic() - t0
    everyone = pages + extra
    by_stage = Counter(stage for p in everyone for _, stage, _ in p.failures)
    secs = sorted(s for p in everyone for s in p.command_s)
    print(f"pages {len(pages)} + {len(extra)} in line, rounds {args.rounds}, {wall:.0f} s")
    print(f"commands Done {sum(p.commands_ok for p in everyone)}/{len(everyone) * args.rounds}; "
          f"drives handed back {sum(p.drives_ok for p in everyone)}/{len(everyone) * args.rounds}")
    if secs:
        print(f"command time: median {secs[len(secs) // 2]:.1f} s, slowest {secs[-1]:.1f} s")
    print(f"robot start: slowest {max((p.times['ready_s'] for p in pages), default=0):.1f} s; "
          f"in line: positions {[p.queue_positions for p in extra]}, "
          f"longest wait {max((p.times['ready_s'] for p in extra), default=0):.0f} s")
    if usage:
        print(f"server + robots: CPU mean {usage['cpu_mean']:.2f} cores, max {usage['cpu_max']:.2f}; "
              f"memory max {usage['rss_max']:.0f} MiB")
    print(f"failures: {sum(by_stage.values())} {dict(by_stage)}")
    return 0 if not by_stage and all(joined) else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="ws://127.0.0.1:8000/ws")
    ap.add_argument("--pages", type=int, default=10)
    ap.add_argument("--extra", type=int, default=1, help="pages that join over the cap and must wait in line")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--pid", type=int, default=None)
    sys.exit(asyncio.run(main(ap.parse_args())))
