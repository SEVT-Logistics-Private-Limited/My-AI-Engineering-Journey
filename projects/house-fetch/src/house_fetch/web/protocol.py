"""Every message between the page and the robot, in one place. All are JSON objects with a ``type``.

Page to server:
    hello     token                         first message
    instruct  text                          a typed command
    reset                                   new blocks in new places, robot at home; stops whatever is going on
    drive     on                            take the controls / hand back
    controls  held, view                    the keys held now (sent every 100 ms) and the camera's heading, radians
    event     name, value                   a button: see ``manual.EVENTS``
    ping

Server to page:
    queue     position, robots              waiting for a free robot
    scene     (``scene.scene``)             once, when the page gets a robot
    ready     planner                       the robot takes commands from now on
    restarting  message                     its process ended and starts again: a new scene follows
    planner   mode, healthy, version        who reads the sentences changed
    state     t, parts, blocks, base, held  poses, 25 times a second while something moves
    status    busy, why, driving, ...       what the page may offer now
    command   text                          a command was accepted
    plan      steps, source, ms             the planner's answer
    step      index, state, text            progress of one step
    result    kind, message, ...            how the command ended
    manual    on, ...                       (``manual.Status``) or how a turn at the controls ended
    world     why                           the world was reset
    error     code, message                 a request was not done, and why
    pong
"""

from __future__ import annotations

import math
import re
from typing import Any

from ..manual import EVENTS, HELD, PLACES

MAX_TEXT = 200                          # spec v3: the longest instruction
MAX_MESSAGE = 4096
CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f-\x9f]")


class Bad(ValueError):
    """The message is not one the robot understands. The text is shown on the page."""


def clean_text(text: Any) -> str:
    if isinstance(text, str):
        text = CONTROL_CHARACTERS.sub(" ", text).strip()
        if 0 < len(text) <= MAX_TEXT:
            return text
    raise Bad(f"Type a command of 1 to {MAX_TEXT} characters")


def read(msg: Any) -> tuple:
    """The message as a tuple for the robot's process, everything in it checked. Raises ``Bad``."""
    kind = msg.get("type") if isinstance(msg, dict) else None
    if kind == "instruct":
        return "instruct", clean_text(msg.get("text"))
    if kind == "reset":
        return ("reset",)
    if kind == "drive" and isinstance(msg.get("on"), bool):
        return "drive", msg["on"]
    if kind == "controls":
        held, view = msg.get("held"), msg.get("view")
        if isinstance(held, list) and len(held) <= len(HELD) and all(isinstance(h, str) and h in HELD for h in held):
            if view is None or _angle(view):
                return "controls", tuple(sorted(set(held))), None if view is None else math.remainder(float(view), math.tau)
    if kind == "event" and msg.get("name") in EVENTS:
        name, value = msg["name"], msg.get("value")
        allowed = {"speed": (None, 0, 1, 2), "mode": (None, "drive", "arm"), "go": PLACES}.get(name, (None,))
        if not isinstance(value, bool | float) and value in allowed:
            return "event", name, value
    raise Bad("The robot does not understand this message")


def _angle(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) and abs(v) <= 4 * math.pi
