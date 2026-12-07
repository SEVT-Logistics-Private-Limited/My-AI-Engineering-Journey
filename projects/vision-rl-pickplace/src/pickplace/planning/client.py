"""The simulation's side of the planner API: ask over HTTP, never wait for long, never fail.

``PlannerClient(url).plan(request)`` posts to ``<url>/plan`` and waits at most ``timeout_s``
(5 s). If the planner is down, slow, or answers with something that is not a valid plan,
the fake planner answers instead and the result says so (``source == "fallback"``), so the
person at the page always gets a plan and a small label that tells them whose it was.

A planner that *refuses* (HTTP 422: ``unsupported``, ``cannot_plan``, ``bad_request``) is not
an outage: its answer is the answer, and ``PlannerRejected`` is raised for the caller to show.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import httpx
from pydantic import ValidationError

from .fake_planner import FakePlanner
from .spec import PlanError, PlannerRejected, PlanRequest, PlanResponse

log = logging.getLogger("pickplace.planning")

DEFAULT_TIMEOUT_S = 5.0
DEFAULT_SLOW_AFTER_S = 1.5
WAKE_TIMEOUT_S = 180.0        # a planner scaled to zero: pulling its image and loading the model


@dataclass(frozen=True)
class PlanResult:
    response: PlanResponse
    source: Literal["planner", "fallback"]
    detail: str = ""          # for a fallback: why the planner's answer was not used


class PlannerClient:
    def __init__(self, url: str | None, timeout_s: float = DEFAULT_TIMEOUT_S, fallback: FakePlanner | None = None,
                 transport: httpx.AsyncBaseTransport | None = None, slow_after_s: float = DEFAULT_SLOW_AFTER_S):
        if timeout_s <= 0:
            raise ValueError("timeout_s must be positive")
        self.url = url.rstrip("/") if url else None
        self.timeout_s, self.slow_after_s = timeout_s, slow_after_s
        self.fallback = fallback or FakePlanner()
        self._http = httpx.AsyncClient(timeout=timeout_s, transport=transport) if self.url else None

    async def aclose(self) -> None:
        if self._http is not None:
            await self._http.aclose()

    async def plan(self, request: PlanRequest, on_slow: Callable[[], None] | None = None) -> PlanResult:
        """A plan for ``request``. ``on_slow`` is called once if the planner has not answered after
        ``slow_after_s`` ("planner waking up..." while a cold container starts)."""
        if self._http is None:
            return PlanResult(self.fallback.plan(request), "fallback", "no planner configured")
        timer = asyncio.get_running_loop().call_later(self.slow_after_s, on_slow) if on_slow else None
        try:
            return PlanResult(await asyncio.wait_for(self._ask(request), self.timeout_s), "planner")
        except PlannerRejected:
            raise
        except asyncio.TimeoutError:
            detail = f"no answer within {self.timeout_s:g} s"
        except (httpx.HTTPError, ValueError, ValidationError) as exc:
            detail = f"{type(exc).__name__}: {str(exc)[:200]}"
        finally:
            if timer is not None:
                timer.cancel()
        log.warning("planner unavailable (%s): using the fallback planner", detail)
        return PlanResult(self.fallback.plan(request), "fallback", detail)

    async def _ask(self, request: PlanRequest) -> PlanResponse:
        assert self._http is not None
        res = await self._http.post(f"{self.url}/plan", json=request.model_dump(mode="json"))
        if res.status_code == 422:
            try:
                err = PlanError.model_validate(res.json())
            except (ValueError, ValidationError):
                raise ValueError("the planner's refusal is not a valid error body") from None
            raise PlannerRejected(err.error, err.message)
        res.raise_for_status()
        return PlanResponse.model_validate(res.json())

    async def healthy(self) -> bool:
        """Whether ``GET /healthz`` says the model is loaded (False for no planner, down or loading)."""
        if self._http is None:
            return False
        with contextlib.suppress(httpx.HTTPError, ValueError):
            res = await self._http.get(f"{self.url}/healthz")
            body = res.json()
            return bool(res.status_code == 200 and body.get("ok") and body.get("loaded"))
        return False

    async def wake(self, timeout_s: float = WAKE_TIMEOUT_S) -> bool:
        """Ask ``GET /healthz`` and wait for as long as a cold start takes: the request itself makes a
        planner that scaled to zero start. Whether it answered loaded; never raises."""
        if self._http is None:
            return False
        with contextlib.suppress(httpx.HTTPError, ValueError):
            res = await self._http.get(f"{self.url}/healthz", timeout=timeout_s)
            body = res.json()
            return bool(res.status_code == 200 and body.get("ok") and body.get("loaded"))
        return False


__all__ = ["DEFAULT_SLOW_AFTER_S", "DEFAULT_TIMEOUT_S", "WAKE_TIMEOUT_S", "PlanResult", "PlannerClient"]
