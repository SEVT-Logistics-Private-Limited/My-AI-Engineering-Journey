"""Check a running remote-control server end to end: connect, take control, see frames, act.

    python scripts/remote_smoke.py --url ws://127.0.0.1:8000/ws                   # local server
    TELEOP_TOKEN=<token> python scripts/remote_smoke.py --url wss://<app>.azurecontainerapps.io/ws --hold 330

Passes (exit 0) when the server hands this client control, streams a JPEG frame
and a state message, and a gripper toggle shows up in the state. It reports the
time to the first frame, which after a scale to zero includes the cold start.
``--hold`` then keeps the session open (a platform with a request timeout would
cut it) and reports the frame rate it got. CI runs it against the Docker image;
run it after a deploy too. The token, if any, is read from TELEOP_TOKEN. Needs
the ``websockets`` package (part of uvicorn[standard]).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time

import websockets


async def ack(ws: websockets.ClientConnection, message: bytes) -> bool:
    """Acknowledge a frame (flow control); True if it is one: tag, header, JPEG."""
    if message[:1] != b"\x01" or message[9:11] != b"\xff\xd8":
        return False
    await ws.send(json.dumps({"type": "ack", "seq": int.from_bytes(message[1:5], "big")}))
    return True


async def hold(ws: websockets.ClientConnection, seconds: float) -> str:
    """Stay connected for ``seconds``, pinging like the page does; fail if the connection drops."""
    start = last_ping = time.monotonic()
    frames = 0
    try:
        while (left := start + seconds - time.monotonic()) > 0:
            if time.monotonic() - last_ping >= 2:
                await ws.send(json.dumps({"type": "ping", "t": time.monotonic() * 1000}))
                last_ping = time.monotonic()
            try:
                message = await asyncio.wait_for(ws.recv(), timeout=min(left, 2.0))
            except asyncio.TimeoutError:
                continue
            if isinstance(message, bytes) and await ack(ws, message):
                frames += 1
    except websockets.exceptions.ConnectionClosed as exc:
        raise RuntimeError(f"the connection closed after {time.monotonic() - start:.0f} s of holding "
                           f"(code {exc.code}): the page would reconnect by itself") from None
    return f"held {seconds:g} s without a drop at {frames / seconds:.1f} fps"


async def check(url: str, token: str | None, timeout_s: float, hold_s: float) -> str:
    started = time.monotonic()
    async with websockets.connect(url, max_size=2**22, open_timeout=timeout_s) as ws:
        await ws.send(json.dumps({"v": 1, "type": "hello", "token": token, "client": "smoke/1.0", "acks": True}))
        role, frame_bytes, toggled, first_frame_s = None, 0, False, None
        deadline = time.monotonic() + timeout_s
        while (left := deadline - time.monotonic()) > 0:
            message = await asyncio.wait_for(ws.recv(), timeout=left)
            if isinstance(message, bytes):
                if await ack(ws, message):
                    frame_bytes = len(message) - 9
                    first_frame_s = first_frame_s or time.monotonic() - started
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
                    result = (f"in control, first frame after {first_frame_s:.1f} s, "
                              f"{frame_bytes / 1024:.1f} KB JPEG frames, the gripper responds")
                    return result + ("; " + await hold(ws, hold_s) if hold_s > 0 else "")
        raise TimeoutError(f"no complete round trip within {timeout_s:g} s (role={role}, frame={bool(frame_bytes)})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="ws://127.0.0.1:8000/ws")
    parser.add_argument("--timeout", type=float, default=120.0,
                        help="seconds to the first round trip, including a cold start and the simulation's start")
    parser.add_argument("--hold", type=float, default=0.0, help="then stay connected this many seconds")
    args = parser.parse_args()
    try:
        result = asyncio.run(check(args.url, os.environ.get("TELEOP_TOKEN") or None, args.timeout, args.hold))
    except (OSError, RuntimeError, TimeoutError, websockets.exceptions.WebSocketException) as exc:
        sys.exit(f"FAIL {args.url}: {exc}")
    print(f"OK {args.url}: {result}")


if __name__ == "__main__":
    main()
