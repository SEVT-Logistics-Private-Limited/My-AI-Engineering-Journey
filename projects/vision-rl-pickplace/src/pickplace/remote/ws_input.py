"""Browser messages -> ``teleop.Command``, with a dead-man switch.

The browser sends its full held set on every change and again every
``heartbeat_s``. ``poll`` returns that set only while messages keep arriving;
after ``deadman_s`` of silence (a dropped connection, a frozen tab) nothing is
held, so the arm stops. The gripper is a latch in the session, not a held key,
so a held cube is never dropped by a network drop.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable

from ..teleop import Command, Event
from .protocol import ControlsMsg, EventMsg

MAX_PENDING_EVENTS = 32


class WebSocketInput:
    def __init__(self, deadman_s: float, clock: Callable[[], float] = time.monotonic):
        if deadman_s <= 0:
            raise ValueError("deadman_s must be positive")
        self.deadman_s, self._clock = deadman_s, clock
        self.reset()

    def reset(self) -> None:
        """Forget held controls and sequence numbers (a new controller starts counting from 0)."""
        self._held: frozenset[str] = frozenset()
        self._events: deque[Event] = deque(maxlen=MAX_PENDING_EVENTS)
        self._last_controls_seq = -1
        self._last_event_seq = -1
        self._last_rx = float("-inf")
        self.last_seq = 0           # newest accepted input, echoed in each frame for latency measurement

    def feed(self, msg: ControlsMsg | EventMsg) -> bool:
        """Accept a message unless it is a repeat or older than one already applied."""
        if isinstance(msg, ControlsMsg):
            if msg.seq <= self._last_controls_seq:
                return False
            self._last_controls_seq = msg.seq
            self._held = frozenset(msg.held)          # the whole held set, never a delta
        elif isinstance(msg, EventMsg):
            if msg.seq <= self._last_event_seq:
                return False
            self._last_event_seq = msg.seq
            self._events.append(Event(msg.name, msg.value))
        else:
            raise TypeError(f"not an input message: {type(msg).__name__}")
        self._last_rx = self._clock()
        self.last_seq = max(self.last_seq, msg.seq)
        return True

    @property
    def deadman_tripped(self) -> bool:
        return self._clock() - self._last_rx > self.deadman_s

    def poll(self) -> Command:
        held = frozenset() if self.deadman_tripped else self._held
        events = tuple(self._events)
        self._events.clear()
        return Command(held=held, events=events)


__all__ = ["WebSocketInput"]
