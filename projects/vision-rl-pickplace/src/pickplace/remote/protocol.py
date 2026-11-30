"""Message protocol, version 1, between the browser and the server.

Browser -> server, JSON text messages:
    {"v":1,"type":"hello","token":"...","client":"web/1.0","acks":true,"resume":"<tab id>","view":"3d"}   first
    {"type":"controls","seq":412,"t":1732861234567,"held":["forward","up"]}   on change + heartbeat
    {"type":"event","seq":413,"name":"toggle_gripper"}                 reset | pause | speed (+"value":0..2)
    {"type":"ping","t":1732861234600}                                  optional: rtt_ms, delay_ms, fps
    {"type":"ack","seq":88}                                            a frame arrived (when "acks" is on)
    {"type":"ack","seq":1031,"of":"state"}                             3D view: states up to this seq arrived

Server -> browser:
    binary: [0x01][uint32 frame_seq][uint32 last_input_seq][JPEG bytes]   (big-endian; "video" view only)
    {"type":"scene", ...}                                              first: what the 3D view draws
    {"type":"role","role":"controller","viewers":2}                   or "spectator" (+ "position")
    {"type":"state","seq":1031,"tick":5120,"input_seq":412, ...telemetry}   every control tick (24 Hz)
    {"type":"episode_end","outcome":"SUCCESS","seconds":17.4}
    {"type":"pong","t":...}
    {"type":"error","code":"bad_token"}

``view`` picks how the page shows the simulation. "video" (the default): the
server renders JPEG frames. "3d": the page draws the scene itself, at the
screen's own resolution, from the ``scene`` message and the world poses each
state then carries (``links``: one ``[x, y, z, qx, qy, qz, qw]`` per robot link
in the scene's order, ``cube_pose``); the server renders nothing for it.

``seq`` lets the receiver drop repeated and stale messages, so an event never
fires twice. With ``acks`` the server keeps at most three frames in flight per
viewer: on a slow link frames wait at the server (and are replaced by newer
ones) instead of queueing in network buffers, so the delay stays bounded. A 3D
view acknowledges states instead (cumulatively, by seq) and gets the same
guarantee. ``last_input_seq`` in each frame, and ``input_seq`` in each state,
let the browser measure the delay from a key press to seeing its effect, which
it reports back in its pings for the server's logs. The protocol carries
control names only: there is no path to files, the shell or arbitrary code.
"""

from __future__ import annotations

import json
import struct
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, field_validator, model_validator

from ..teleop import CONTROLS

PROTOCOL_VERSION = 1
FRAME_TAG = 0x01
_FRAME_HEADER = struct.Struct(">BII")
_U32 = 2**32 - 1

# WebSocket close codes (4000-4999 belong to the application). The page
# reconnects after any close except a bad request or a bad token, which a
# retry cannot fix; the error message sent before closing says exactly why.
CLOSE_BAD_REQUEST = 4400       # missing or malformed hello, bad room name, protocol version mismatch
CLOSE_BAD_TOKEN = 4401
CLOSE_FORBIDDEN = 4403         # cross-site page; refused before the handshake, so browsers see 1006
CLOSE_TIMEOUT = 4408           # no hello in time, or a connection gone silent
CLOSE_REPLACED = 4409          # the same tab connected again; this older connection is stale
CLOSE_RATE_LIMITED = 4429      # too many messages, or too slow to read its own
CLOSE_WORKER_CRASHED = 4500    # the simulation died; reconnecting starts a new one
CLOSE_FULL = 4503              # server at max_sessions, or room at max_viewers

Control = Literal["forward", "back", "left", "right", "up", "down"]
EventName = Literal["toggle_gripper", "reset", "pause", "speed"]


class ProtocolError(ValueError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


class _Msg(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class HelloMsg(_Msg):
    type: Literal["hello"]
    v: int
    token: str | None = Field(default=None, max_length=256)
    client: str = Field(default="", max_length=64)
    acks: bool = False                     # the client acknowledges every frame: flow control on
    view: Literal["video", "3d"] = "video"  # "3d": the page draws the scene from poses; no frames for it
    # A random id per browser tab, kept across reconnects: a dropped controller gets its seat back.
    resume: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{16,64}$")


class ControlsMsg(_Msg):
    type: Literal["controls"]
    seq: int = Field(ge=0, le=_U32)
    t: float | None = None
    held: tuple[Control, ...] = Field(default=(), max_length=len(CONTROLS))

    @field_validator("held")
    @classmethod
    def _unique(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(v)) != len(v):
            raise ValueError("held controls must be unique")
        return v


class EventMsg(_Msg):
    type: Literal["event"]
    seq: int = Field(ge=0, le=_U32)
    name: EventName
    value: int | None = Field(default=None, ge=0, le=2)

    @model_validator(mode="after")
    def _speed_needs_value(self) -> EventMsg:
        if self.name == "speed" and self.value is None:
            raise ValueError("a speed event needs a value (0, 1 or 2)")
        return self


class AckMsg(_Msg):
    type: Literal["ack"]
    seq: int = Field(ge=0, le=_U32)        # a frame's seq (for logs; the server counts frame acks), or a state's
    of: Literal["frame", "state"] = "frame"   # "state": every state up to ``seq`` arrived (3D view)


class PingMsg(_Msg):
    type: Literal["ping"]
    t: float
    # The page's own measurements, logged by the server (remote phase 9).
    rtt_ms: float | None = Field(default=None, ge=0, le=60_000)
    delay_ms: float | None = Field(default=None, ge=0, le=60_000)      # median key press -> frame
    fps: float | None = Field(default=None, ge=0, le=240)              # frames drawn per second


ClientMsg = Annotated[HelloMsg | ControlsMsg | EventMsg | PingMsg | AckMsg, Field(discriminator="type")]
_CLIENT_MSG = TypeAdapter(ClientMsg)


def parse_client_message(raw: str | bytes, max_bytes: int) -> HelloMsg | ControlsMsg | EventMsg | PingMsg | AckMsg:
    """Validate one browser message; raise ``ProtocolError`` with a short code otherwise."""
    if not isinstance(raw, str):
        raise ProtocolError("binary_not_allowed")
    if len(raw.encode("utf-8")) > max_bytes:
        raise ProtocolError("too_large", f"limit {max_bytes} bytes")
    try:
        msg = _CLIENT_MSG.validate_json(raw)
    except ValidationError as exc:
        raise ProtocolError("invalid_message", exc.errors(include_url=False)[0]["msg"]) from None
    if isinstance(msg, HelloMsg) and msg.v != PROTOCOL_VERSION:
        raise ProtocolError("version_mismatch", f"server speaks v{PROTOCOL_VERSION}")
    return msg


# ------------------------------------------------------------- server -> client
def pack_frame(frame_seq: int, last_input_seq: int, jpeg: bytes) -> bytes:
    return _FRAME_HEADER.pack(FRAME_TAG, frame_seq & _U32, last_input_seq & _U32) + jpeg


def unpack_frame(data: bytes) -> tuple[int, int, bytes]:
    tag, frame_seq, last_input_seq = _FRAME_HEADER.unpack_from(data)
    if tag != FRAME_TAG:
        raise ProtocolError("bad_frame_tag")
    return frame_seq, last_input_seq, data[_FRAME_HEADER.size:]


def _json(**fields: Any) -> str:
    return json.dumps(fields, separators=(",", ":"))


def scene_msg(scene: dict[str, Any]) -> str:
    return _json(type="scene", **scene)


def role_msg(role: str, **extra: Any) -> str:
    return _json(type="role", role=role, **extra)


def state_msg(state: dict[str, Any]) -> str:
    return _json(type="state", **state)


def episode_end_msg(end: dict[str, Any]) -> str:
    return _json(type="episode_end", **end)


def pong_msg(t: float) -> str:
    return _json(type="pong", t=t)


def error_msg(code: str, detail: str = "") -> str:
    return _json(type="error", code=code, detail=detail) if detail else _json(type="error", code=code)


__all__ = [
    "CLOSE_BAD_REQUEST", "CLOSE_BAD_TOKEN", "CLOSE_FORBIDDEN", "CLOSE_FULL", "CLOSE_RATE_LIMITED", "CLOSE_REPLACED",
    "CLOSE_TIMEOUT", "CLOSE_WORKER_CRASHED", "PROTOCOL_VERSION", "AckMsg", "ControlsMsg", "EventMsg", "HelloMsg",
    "PingMsg", "ProtocolError", "episode_end_msg", "error_msg", "pack_frame", "parse_client_message", "pong_msg",
    "role_msg", "scene_msg", "state_msg", "unpack_frame",
]
