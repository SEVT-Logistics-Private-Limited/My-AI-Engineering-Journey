"""Who controls the arm, and the limits that keep a shared server fair.

Pure logic with an injectable clock (no sockets), so every rule is unit-tested:
    * the first person in a room controls; later arrivals watch, in arrival order
    * when the controller leaves, the longest-waiting spectator takes over
    * public mode: a controller's turn ends after ``turn_limit_s`` if someone is
      waiting, and they go to the back of the line
    * a room holds at most ``max_viewers`` spectators
    * ``idle_for`` is how long a room has been empty (the server stops its
      simulation after ``remote.idle_timeout_s``)
    * ``TokenBucket`` rate-limits each client's messages

Room methods return the role changes to announce as ``[(client_id, role), ...]``.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

CONTROLLER, SPECTATOR = "controller", "spectator"


class RoomFull(Exception):
    """The room already has ``max_viewers`` spectators."""


@dataclass
class Member:
    id: str
    role: str = SPECTATOR
    turn_started: float | None = None


class Room:
    def __init__(self, public: bool = False, turn_limit_s: float = 180.0, max_viewers: int = 20,
                 clock: Callable[[], float] = time.monotonic):
        if turn_limit_s <= 0 or max_viewers < 0:
            raise ValueError("turn_limit_s must be positive and max_viewers non-negative")
        self.public, self.turn_limit_s, self.max_viewers, self._clock = public, turn_limit_s, max_viewers, clock
        self._members: dict[str, Member] = {}
        self._line: list[str] = []            # spectators, longest-waiting first
        self.controller: str | None = None
        self._empty_since: float | None = clock()

    # ---------------------------------------------------------------- queries
    def __len__(self) -> int:
        return len(self._members)

    def role(self, client_id: str) -> str | None:
        m = self._members.get(client_id)
        return m.role if m else None

    def position(self, client_id: str) -> int | None:
        """1-based place in the line for a spectator, None otherwise."""
        return self._line.index(client_id) + 1 if client_id in self._line else None

    @property
    def spectators(self) -> list[str]:
        return list(self._line)

    def turn_remaining(self) -> float | None:
        """Seconds left in the controller's turn (public mode only)."""
        if not (self.public and self.controller):
            return None
        started = self._members[self.controller].turn_started
        return max(0.0, self.turn_limit_s - (self._clock() - started))

    def idle_for(self) -> float:
        """Seconds since the last member left (0 while anyone is here)."""
        return 0.0 if self._empty_since is None else self._clock() - self._empty_since

    # ---------------------------------------------------------------- changes
    def join(self, client_id: str) -> list[tuple[str, str]]:
        if client_id in self._members:
            raise ValueError(f"{client_id} already joined")
        if self.controller is not None and len(self._line) >= self.max_viewers:
            raise RoomFull(f"the room has {self.max_viewers} spectators")
        self._members[client_id] = Member(client_id)
        self._empty_since = None
        if self.controller is None:
            return self._promote(client_id)
        self._line.append(client_id)
        return [(client_id, SPECTATOR)]

    def leave(self, client_id: str) -> list[tuple[str, str]]:
        if self._members.pop(client_id, None) is None:
            return []
        if not self._members:
            self._empty_since = self._clock()
        if client_id in self._line:
            self._line.remove(client_id)
            return []
        self.controller = None
        return self._promote(self._line.pop(0)) if self._line else []

    def tick(self) -> list[tuple[str, str]]:
        """Public mode: pass control on when the turn is over and someone is waiting."""
        if not (self.public and self.controller and self._line) or self.turn_remaining() > 0:
            return []
        old = self._members[self.controller]
        old.role, old.turn_started = SPECTATOR, None
        self._line.append(old.id)                   # back of the line
        self.controller = None
        return [(old.id, SPECTATOR)] + self._promote(self._line.pop(0))

    def _promote(self, client_id: str) -> list[tuple[str, str]]:
        m = self._members[client_id]
        m.role, m.turn_started = CONTROLLER, self._clock()
        self.controller = client_id
        return [(client_id, CONTROLLER)]


class TokenBucket:
    """Allow ``rate`` messages per second on average, in bursts of up to ``burst``."""

    def __init__(self, rate: float, burst: float | None = None, clock: Callable[[], float] = time.monotonic):
        if rate <= 0:
            raise ValueError("rate must be positive")
        self.rate = float(rate)
        self.burst = float(rate if burst is None else burst)
        self._clock = clock
        self._tokens, self._t = self.burst, clock()

    def take(self) -> bool:
        now = self._clock()
        self._tokens = min(self.burst, self._tokens + (now - self._t) * self.rate)
        self._t = now
        if self._tokens >= 1.0:
            self._tokens -= 1.0
            return True
        return False


__all__ = ["CONTROLLER", "SPECTATOR", "Room", "RoomFull", "TokenBucket"]
