"""Check a running remote-control server end to end: connect, take control, see frames, act.

    python scripts/remote_smoke.py --url ws://127.0.0.1:8000/ws                   # local server
    python scripts/remote_smoke.py --url ws://127.0.0.1:8000/ws --view 3d         # what the 3D view gets
    python scripts/remote_smoke.py --url ws://127.0.0.1:8000/ws --view 3d --ai    # and the AI, with its camera
    python scripts/remote_smoke.py --url ws://127.0.0.1:8000/ws --instruct "place the block in the green zone"
    TELEOP_TOKEN=<token> python scripts/remote_smoke.py --url wss://<app>.azurecontainerapps.io/ws --hold 330

Passes (exit 0) when the server hands this client control, streams a JPEG frame
(``--view 3d``: the scene, then a pose for every robot link in each state, and
no frames) and a state message, and a gripper toggle shows up in the state. If
the AI is driving ("Watch the AI": a new simulation starts with it), the check
takes the wheel first. With ``--ai`` it must be driving, and before taking over
the check asks for the AI's camera and waits for a frame with its overlay. It
reports the time to the first frame, which after a scale to zero includes the
cold start.
With ``--instruct "<text>"`` it then gives that instruction, as the page's box does, and passes only
if a plan arrives, every step reports running then done, and the block ends in the zone (the episode's
own success rule): the planner, the checks and the learned skills, end to end, on a live deployment.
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


async def ack_camera(ws: websockets.ClientConnection, message: bytes) -> dict | None:
    """Acknowledge a frame of the AI's camera; its overlay if it is one: tag, header, overlay, JPEG."""
    if message[:1] != b"\x02" or len(message) < 7:
        return None
    n = int.from_bytes(message[5:7], "big")
    if message[7 + n:9 + n] != b"\xff\xd8":
        raise RuntimeError("a robot-camera message without a JPEG")
    await ws.send(json.dumps({"type": "ack", "seq": int.from_bytes(message[1:5], "big"), "of": "camera"}))
    return {**json.loads(message[7:7 + n]), "jpeg_bytes": len(message) - 7 - n}


async def ack_state(ws: websockets.ClientConnection, msg: dict, count: int) -> None:
    """3D view: acknowledge every second state, cumulatively, like the page."""
    if count % 2 == 0:
        await ws.send(json.dumps({"type": "ack", "seq": msg["seq"], "of": "state"}))


async def hold(ws: websockets.ClientConnection, seconds: float, view: str) -> str:
    """Stay connected for ``seconds``, pinging like the page does; fail if the connection drops."""
    start = last_ping = time.monotonic()
    frames = states = 0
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
            elif isinstance(message, bytes):
                await ack_camera(ws, message)
            elif view == "3d" and isinstance(message, str) and (msg := json.loads(message))["type"] == "state":
                states += 1
                await ack_state(ws, msg, states)
    except websockets.exceptions.ConnectionClosed as exc:
        raise RuntimeError(f"the connection closed after {time.monotonic() - start:.0f} s of holding "
                           f"(code {exc.code}): the page would reconnect by itself") from None
    rate = f"{states / seconds:.1f} states/s" if view == "3d" else f"{frames / seconds:.1f} fps"
    return f"held {seconds:g} s without a drop at {rate}"


async def follow_plan(ws: websockets.ClientConnection, text: str, view: str, timeout_s: float) -> str:
    """Give an instruction and watch it run: the plan, then each step running and done, then the end.

    Acknowledges frames and states like the page, so the server's flow control keeps sending.
    """
    await ws.send(json.dumps({"type": "instruct", "text": text}))
    started = time.monotonic()
    plan, steps, waking, states = None, [], False, 0
    deadline = started + timeout_s
    while (left := deadline - time.monotonic()) > 0:
        message = await asyncio.wait_for(ws.recv(), timeout=left)
        if isinstance(message, bytes):
            if not await ack(ws, message):
                await ack_camera(ws, message)
            continue
        msg = json.loads(message)
        kind = msg["type"]
        if kind == "state" and view == "3d":
            states += 1
            await ack_state(ws, msg, states)
        elif kind == "plan_wait":
            waking = True
        elif kind == "plan":
            plan = {**msg, "_t": time.monotonic() - started}
        elif kind == "step":
            steps.append((msg["index"], msg["status"]))
        elif kind == "plan_error":
            raise RuntimeError(f"the instruction failed: {msg['message']}")
        elif kind == "plan_done":
            if plan is None:
                raise RuntimeError("the plan ended without a plan message")
            expected = [(i, s) for i in range(len(plan["steps"])) for s in ("running", "done")]
            # A step that fails its check gets one retry, announced as a second "running" (detail "trying
            # again"); the plan is still clean if every step then ends "done".
            folded = [e for k, e in enumerate(steps) if not (k and e == steps[k - 1] and e[1] == "running")]
            retries = len(steps) - len(folded)
            if not msg["success"] or folded != expected:
                raise RuntimeError(f"the plan did not run cleanly: success={msg['success']}, steps={steps}")
            names = " ".join(s["action"] for s in plan["steps"])
            return (f"instruction ok: {names} -> {plan['zone']} by the {plan['source']}"
                    f"{f' ({retries} step retried)' if retries == 1 else f' ({retries} steps retried)' if retries else ''}"
                    f"{' (after a cold-start notice)' if waking else ''}, plan after "
                    f"{plan.get('_t', 0):.1f} s, finished in {msg['seconds']:g} s of robot time "
                    f"({time.monotonic() - started:.1f} s on the clock)")
    raise TimeoutError(f"the instruction did not finish within {timeout_s:g} s (plan={plan is not None}, steps={steps})")


async def check(url: str, token: str | None, timeout_s: float, hold_s: float, view: str = "video",
                ai: bool = False, instruct: str | None = None) -> str:
    started = time.monotonic()
    async with websockets.connect(url, max_size=2**22, open_timeout=timeout_s) as ws:
        await ws.send(json.dumps({"v": 1, "type": "hello", "token": token, "client": "smoke/1.0", "acks": True,
                                  "view": view}))
        role, frame_bytes, toggled, first_frame_s, scene, states = None, 0, None, None, None, 0
        ai_seen, camera, asked_camera, handed_back, seq = None, None, False, False, 0
        deadline = time.monotonic() + timeout_s
        while (left := deadline - time.monotonic()) > 0:
            message = await asyncio.wait_for(ws.recv(), timeout=left)
            if isinstance(message, bytes):
                overlay = await ack_camera(ws, message)
                if overlay is not None:
                    if overlay.get("size") != [320, 240] or "estimate_px" not in overlay:
                        raise RuntimeError(f"a robot-camera frame with an unexpected overlay: {overlay}")
                    camera = camera or overlay
                    continue
                if view == "3d":
                    raise RuntimeError("a 3D view was sent a video frame")
                if await ack(ws, message):
                    frame_bytes = len(message) - 9
                    first_frame_s = first_frame_s or time.monotonic() - started
                continue
            msg = json.loads(message)
            if msg["type"] == "error":
                raise RuntimeError(f"server refused: {msg.get('code')} {msg.get('detail', '')}".strip())
            if msg["type"] == "scene":
                scene = msg
            elif view == "3d" and msg["type"] == "state":
                if scene is None:
                    raise RuntimeError("a 3D view got a state before the scene")
                states += 1
                await ack_state(ws, msg, states)
                if "links" in msg:                         # the first states may predate the server's word
                    if len(msg["links"]) != len(scene["links"]) or len(msg.get("cube_pose", ())) != 7:
                        raise RuntimeError(f"a state's poses don't match the scene ({len(msg['links'])} links)")
                    frame_bytes = frame_bytes or len(message)
                    first_frame_s = first_frame_s or time.monotonic() - started
            if msg["type"] == "role":
                role = msg["role"]
                if role != "controller":
                    raise RuntimeError("someone else is in control; try again when the room is free")
            elif msg["type"] == "state":
                if not (role == "controller" and frame_bytes):
                    continue
                if msg.get("driver") == "ai":                  # "Watch the AI": see it work, then take the wheel
                    ai_seen = ai_seen or msg.get("ai")
                    if ai and camera is None:
                        if not asked_camera:
                            await ws.send(json.dumps({"type": "camera", "on": True}))
                            asked_camera = True
                    elif not handed_back:
                        seq += 1
                        await ws.send(json.dumps({"type": "event", "seq": seq, "name": "autopilot"}))
                        handed_back = True
                    continue
                if ai and ai_seen is None:
                    raise RuntimeError("--ai: the AI was not driving (autopilot.on_start off, or its policies missing?)")
                if toggled is None:
                    seq += 1
                    await ws.send(json.dumps({"type": "event", "seq": seq, "name": "toggle_gripper"}))
                    toggled = msg.get("gripper")               # open or closed: whatever it was, it must flip
                elif msg.get("gripper") != toggled:
                    if view == "3d":
                        result = (f"in control, first poses after {first_frame_s:.1f} s, {len(scene['links'])} links "
                                  f"per state ({frame_bytes / 1024:.1f} KB), no frames, the gripper responds")
                    else:
                        result = (f"in control, first frame after {first_frame_s:.1f} s, "
                                  f"{frame_bytes / 1024:.1f} KB JPEG frames, the gripper responds")
                    if ai_seen is not None:
                        result += f"; the AI was driving ({ai_seen['time_scale']}x speed), handed back"
                    if camera is not None:
                        result += (f", its camera {camera['size'][0]}x{camera['size'][1]} "
                                   f"({camera['jpeg_bytes'] / 1024:.1f} KB, cube {camera['cube']})")
                    if instruct:
                        result += "; " + await follow_plan(ws, instruct, view, timeout_s)
                    return result + ("; " + await hold(ws, hold_s, view) if hold_s > 0 else "")
        raise TimeoutError(f"no complete round trip within {timeout_s:g} s (role={role}, frame={bool(frame_bytes)}, "
                           f"ai={ai_seen is not None}, camera={camera is not None})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="ws://127.0.0.1:8000/ws")
    parser.add_argument("--timeout", type=float, default=120.0,
                        help="seconds to the first round trip, including a cold start and the simulation's start")
    parser.add_argument("--hold", type=float, default=0.0, help="then stay connected this many seconds")
    parser.add_argument("--view", choices=("video", "3d"), default="video",
                        help="video: JPEG frames; 3d: the scene and poses the browser's 3D view draws")
    parser.add_argument("--ai", action="store_true",
                        help="the AI must be driving, and its camera's frames must arrive before taking over")
    parser.add_argument("--instruct", metavar="TEXT",
                        help="then give this instruction and require it to run to success (needs the place task)")
    args = parser.parse_args()
    try:
        result = asyncio.run(check(args.url, os.environ.get("TELEOP_TOKEN") or None, args.timeout, args.hold,
                                   args.view, args.ai, args.instruct))
    except (OSError, RuntimeError, TimeoutError, websockets.exceptions.WebSocketException) as exc:
        sys.exit(f"FAIL {args.url}: {exc or f'no reply within {args.timeout:g} s'}")
    print(f"OK {args.url}: {result}")


if __name__ == "__main__":
    main()
