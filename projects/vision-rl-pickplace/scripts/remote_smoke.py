"""Check a running remote-control server end to end: connect, take control, see frames, act.

    python scripts/remote_smoke.py --url ws://127.0.0.1:8000/ws                   # local server
    TELEOP_TOKEN=<token> python scripts/remote_smoke.py --url wss://demo.example.com/ws

Passes (exit 0) when the server hands this client control, streams a JPEG frame
and a state message, and a gripper toggle shows up in the state. CI runs it
against the Docker image; run it after a deploy too. The token, if any, is read
from TELEOP_TOKEN. Needs the ``websockets`` package (part of uvicorn[standard]).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time

import websockets


async def check(url: str, token: str | None, timeout_s: float) -> str:
    async with websockets.connect(url, max_size=2**22, open_timeout=timeout_s) as ws:
        await ws.send(json.dumps({"v": 1, "type": "hello", "token": token, "client": "smoke/1.0", "acks": True}))
        role, frame_bytes, toggled = None, 0, False
        deadline = time.monotonic() + timeout_s
        while (left := deadline - time.monotonic()) > 0:
            message = await asyncio.wait_for(ws.recv(), timeout=left)
            if isinstance(message, bytes):
                if message[:1] == b"\x01" and message[9:11] == b"\xff\xd8":      # tag, header, JPEG
                    frame_bytes = len(message) - 9
                    await ws.send(json.dumps({"type": "ack", "seq": int.from_bytes(message[1:5], "big")}))
                continue
            msg = json.loads(message)
            if msg["type"] == "error":
                raise RuntimeError(f"server refused: {msg.get('code')} {msg.get('detail', '')}".strip())
            if msg["type"] == "role":
                role = msg["role"]
                if role != "controller":
                    raise RuntimeError("someone else is in control; try again when the room is free")
            elif msg["type"] == "state":
                if role == "controller" and frame_bytes and not toggled:
                    await ws.send(json.dumps({"type": "event", "seq": 1, "name": "toggle_gripper"}))
                    toggled = True
                elif toggled and msg.get("gripper") == "closed":
                    return f"in control, {frame_bytes / 1024:.1f} KB JPEG frames, the gripper responds"
        raise TimeoutError(f"no complete round trip within {timeout_s:g} s (role={role}, frame={bool(frame_bytes)})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="ws://127.0.0.1:8000/ws")
    parser.add_argument("--timeout", type=float, default=60.0, help="seconds, including the simulation's start")
    args = parser.parse_args()
    try:
        result = asyncio.run(check(args.url, os.environ.get("TELEOP_TOKEN") or None, args.timeout))
    except (OSError, RuntimeError, TimeoutError, websockets.exceptions.WebSocketException) as exc:
        sys.exit(f"FAIL {args.url}: {exc}")
    print(f"OK {args.url}: {result}")


if __name__ == "__main__":
    main()
