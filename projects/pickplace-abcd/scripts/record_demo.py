"""Record a real web-demo session for the README GIF: what a page receives, with when it arrived.

    ABCD_PUBLIC=1 PLANNER_DIR=<planner>/spec_v2 uvicorn --factory pickplace_abcd.web.server:serve --port 8000
    python scripts/record_demo.py ws://127.0.0.1:8000/ws demo.json --start STATION_A \
        "move the block to station C" "make me a cup of tea" ...
    node scripts/render_demo.js http://127.0.0.1:8000/ demo.json frames/      # then ffmpeg (see that script)

It joins like a page (public mode), optionally sets the block at --start, then sends each instruction once the
robot is idle (and at least --gap seconds after the last, the server's per-page limit) and waits for its result.
The log is every message received (``in``) and sent (``out``), each with ``t``: milliseconds since the recording
began. It exits 1 if a command did not end as expected: a move must succeed and a refusal must be refused, so a
recording never shows a failure by accident.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time

import websockets

STATIONS = ("STATION_A", "STATION_B", "STATION_C", "STATION_D")


async def record(url: str, commands: list[str], refusals: set[int], start: str | None, gap: float,
                 timeout: float) -> tuple[list[dict], list[dict]]:
    t0 = time.monotonic()
    log: list[dict] = []
    results: list[dict] = []
    now = lambda: round((time.monotonic() - t0) * 1000, 1)       # noqa: E731
    async with websockets.connect(url, max_size=2**22) as ws:
        state = {"ready": False, "busy": True}
        inbox: asyncio.Queue = asyncio.Queue()

        async def reader():
            async for text in ws:
                msg = json.loads(text)
                log.append({"t": now(), "in": msg})
                if msg.get("type") == "status":
                    state.update(ready=msg["ready"], busy=msg["busy"])
                await inbox.put(msg)

        async def send(msg: dict):
            log.append({"t": now(), "out": msg})
            await ws.send(json.dumps(msg))

        async def until(pred, what: str):
            deadline = time.monotonic() + timeout
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError(f"no {what} within {timeout:.0f} s")
                msg = await asyncio.wait_for(inbox.get(), left)
                if pred(msg):
                    return msg

        task = asyncio.create_task(reader())
        await send({"type": "hello", "client": "record_demo"})
        await until(lambda m: m.get("type") == "status" and m["ready"] and not m["busy"], "ready status")
        if start:
            await send({"type": "new_block", "station": start})
            await until(lambda m: m.get("type") == "block", "new block")
            await until(lambda m: m.get("type") == "status" and not m["busy"], "idle status")
        last = -gap
        for i, text in enumerate(commands):
            await asyncio.sleep(max(0.0, last + gap - (time.monotonic() - t0)) + 0.2)
            while state["busy"]:
                await until(lambda m: m.get("type") == "status" and not m["busy"], "idle status")
            last = time.monotonic() - t0
            await send({"type": "instruct", "text": text})
            result = await until(lambda m: m.get("type") == "result", "result")
            results.append({"text": text, "expect": "refused" if i in refusals else "success", **result})
            await until(lambda m: m.get("type") == "status" and not m["busy"], "idle status")
        await asyncio.sleep(gap)                                          # the result line, held on screen
        task.cancel()
    return log, results


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("out")
    ap.add_argument("commands", nargs="+")
    ap.add_argument("--refuse", default="", help="comma-separated 1-based numbers of the commands to be refused")
    ap.add_argument("--start", choices=STATIONS)
    ap.add_argument("--gap", type=float, default=3.5)
    ap.add_argument("--timeout", type=float, default=120.0)
    a = ap.parse_args()
    refusals = {int(n) - 1 for n in a.refuse.split(",") if n.strip()}
    log, results = asyncio.run(record(a.url, a.commands, refusals, a.start, a.gap, a.timeout))
    bad = 0
    for r in results:
        ok = (r["outcome"] == "success") if r["expect"] == "success" else (r["refused"] and r["block_at"] == r["found_at"])
        bad += not ok
        print(f"{'ok ' if ok else 'BAD'} {r['text']!r}: {r['outcome']}, {r.get('found_at')} -> {r.get('destination')}, "
              f"answer from {r.get('answer_source')}, {r.get('robot_seconds')} s")
    with open(a.out, "w") as f:
        json.dump({"log": log, "results": results}, f, separators=(",", ":"))
    print(f"{len(log)} messages, {log[-1]['t'] / 1000:.1f} s -> {a.out}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
