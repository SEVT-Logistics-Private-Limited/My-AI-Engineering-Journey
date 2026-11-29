"""Who controls the arm, and the limits that keep a shared server fair.

Pure logic with an injectable clock (no sockets), so every rule is unit-tested:
    * the first person in a room controls; later arrivals watch, in arrival order
    * when the controller leaves, the longest-waiting spectator takes over
    * public mode: a controller's turn ends after ``turn_limit_s`` if someone is
      waiting, and they go to the back of the line
    * a controller who drops keeps the seat for ``resume_grace_s``: the same
      browser tab (its ``resume`` id) reconnecting gets control back, same turn
    * a new connection from a member's own tab replaces the old one, in its role
      and place (after a network switch the server may not know yet that the
      old one is dead)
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
REPLACED = "replaced"          # a stale connection whose tab reconnected: the server closes it


class RoomFull(Exception):
    """The room already has ``max_viewers`` spectators."""


@dataclass
class Member:
    id: str
    role: str = SPECTATOR
    turn_started: float | None = None
    resume: str | None = None                  # the browser tab, across reconnects


@dataclass
class _Seat:
    """The controller's seat, kept for a dropped connection's tab."""

    resume: str
    until: float
    turn_started: float


class Room:
    def __init__(self, public: bool = False, turn_limit_s: float = 180.0, max_viewers: int = 20,
                 resume_grace_s: float = 0.0, clock: Callable[[], float] = time.monotonic):
        if turn_limit_s <= 0 or max_viewers < 0 or resume_grace_s < 0:
            raise ValueError("turn_limit_s must be positive, max_viewers and resume_grace_s non-negative")
        self.public, self.turn_limit_s, self.max_viewers = public, turn_limit_s, max_viewers
        self.resume_grace_s, self._clock = resume_grace_s, clock
        self._members: dict[str, Member] = {}
        self._line: list[str] = []            # spectators, longest-waiting first
        self.controller: str | None = None
        self._seat: _Seat | None = None       # held for a dropped controller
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

    @property
    def seat_held(self) -> bool:
        """The controller dropped and may still come back within ``resume_grace_s``."""
        return self._seat is not None

    def idle_for(self) -> float:
        """Seconds since the last member left (0 while anyone is here)."""
        return 0.0 if self._empty_since is None else self._clock() - self._empty_since

    # ---------------------------------------------------------------- changes
    def join(self, client_id: str, resume: str | None = None) -> list[tuple[str, str]]:
        if client_id in self._members:
            raise ValueError(f"{client_id} already joined")
        current = self._members.get(self.controller) if self.controller else None
        if resume and current is not None and current.resume == resume:
            # The controller's own tab again: its old connection is stale. Same turn, new connection.
            del self._members[current.id]
            self._members[client_id] = Member(client_id, resume=resume)
            return [(current.id, REPLACED)] + self._promote(client_id, current.turn_started)
        stale = next((m for m in self._members.values() if resume and m.resume == resume), None)
        if stale is not None and stale.role == SPECTATOR:
            # A spectator's tab again: the new connection takes its place in line.
            del self._members[stale.id]
            self._members[client_id] = Member(client_id, resume=resume)
            self._line[self._line.index(stale.id)] = client_id
            return [(stale.id, REPLACED), (client_id, SPECTATOR)]
        seat = self._seat
        if resume and seat is not None and seat.resume == resume and self._clock() < seat.until:
            self._seat = None
            self._members[client_id] = Member(client_id, resume=resume)
            self._empty_since = None
            return self._promote(client_id, seat.turn_started)
        driven = self.controller is not None or seat is not None
        if driven and len(self._line) >= self.max_viewers:
            raise RoomFull(f"the room has {self.max_viewers} spectators")
        self._members[client_id] = Member(client_id, resume=resume)
        self._empty_since = None
        if not driven:
            return self._promote(client_id)
        self._line.append(client_id)
        return [(client_id, SPECTATOR)]

    def leave(self, client_id: str) -> list[tuple[str, str]]:
        member = self._members.pop(client_id, None)
        if member is None:
            return []
        if not self._members:
            self._empty_since = self._clock()
        if client_id in self._line:
            self._line.remove(client_id)
            return []
        self.controller = None
        if member.resume and self.resume_grace_s > 0:
            self._seat = _Seat(member.resume, self._clock() + self.resume_grace_s, member.turn_started)
            return []                               # the next in line waits for the grace to run out
        return self._promote(self._line.pop(0)) if self._line else []

    def tick(self) -> list[tuple[str, str]]:
        """Free a seat whose grace ran out; public mode: pass control on when a turn is over."""
        changes: list[tuple[str, str]] = []
        if self._seat is not None and self._clock() >= self._seat.until:
            self._seat = None
            if self._line:
                changes += self._promote(self._line.pop(0))
        if not (self.public and self.controller and self._line) or self.turn_remaining() > 0:
            return changes
        old = self._members[self.controller]
        old.role, old.turn_started = SPECTATOR, None
        self._line.append(old.id)                   # back of the line
        self.controller = None
        return changes + [(old.id, SPECTATOR)] + self._promote(self._line.pop(0))

    def _promote(self, client_id: str, turn_started: float | None = None) -> list[tuple[str, str]]:
        m = self._members[client_id]
        m.role = CONTROLLER
        m.turn_started = self._clock() if turn_started is None else turn_started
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


__all__ = ["CONTROLLER", "REPLACED", "SPECTATOR", "Room", "RoomFull", "TokenBucket"]
