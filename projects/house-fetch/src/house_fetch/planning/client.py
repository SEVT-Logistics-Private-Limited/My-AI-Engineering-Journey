"""Asking the planner: ``POST /plan``, at most 5 seconds in all, then the robot's own rule planner.

Adapted from ``projects/pickplace-abcd/src/pickplace_abcd/planning/client.py`` at a2a03a3 (Plan Spec v2) for v3.

An answer is a checked plan or a refusal with one of the four codes. A connection that breaks before an answer is tried
once more. Anything else (no planner, too slow, an answer outside the contract, a plan the scene does not allow) is
answered by the reference planner and recorded as ``fallback`` with the reason.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from .spec import VERSION, Rejected, check_error, check_plan, reference

log = logging.getLogger("house_fetch.planning")

TIMEOUT_S = 5.0
MAX_REPLY_BYTES = 65_536
KEEPALIVE_S = 2.0                       # spec section 7: before the planner closes idle connections (30 s)
RETRY = (httpx.ConnectError, httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError)


@dataclass(frozen=True)
class Answer:
    body: dict
    source: Literal["service", "fallback", "rules"]     # rules: no planner address was given
    seconds: float
    detail: str = ""

    @property
    def plan(self) -> dict | None:
        return None if "error" in self.body else self.body

    @property
    def code(self) -> str:
        return "" if self.plan else self.body["error"]["code"]

    @property
    def message(self) -> str:
        return "" if self.plan else self.body["error"]["message"]


class _Unusable(Exception):
    pass


class PlannerClient:
    def __init__(self, url: str | None = None, timeout_s: float = TIMEOUT_S, http: httpx.Client | None = None):
        """``http`` replaces the network in tests (for example Starlette's ``TestClient``)."""
        self.url, self.timeout_s = url.rstrip("/") if url else None, timeout_s
        # httpx limits each phase, not the sum; _read_json checks the total while the body arrives
        self._http = http or (httpx.Client(timeout=timeout_s / 3, limits=httpx.Limits(keepalive_expiry=KEEPALIVE_S))
                              if self.url else None)

    def close(self) -> None:
        if self._http is not None:
            self._http.close()

    def ask(self, request: dict) -> Answer:
        t0 = time.perf_counter()
        if self._http is None:
            return Answer(reference.plan(request)[1], "rules", time.perf_counter() - t0)
        deadline, retried = t0 + self.timeout_s, ""
        try:
            try:
                body = self._post(request, deadline)
            except RETRY as e:
                if time.perf_counter() >= deadline:
                    raise
                retried = f"asked again after {type(e).__name__}"
                body = self._post(request, deadline)
            return Answer(body, "service", time.perf_counter() - t0, retried)
        except _Unusable as e:
            detail = str(e)
        except httpx.TimeoutException:
            detail = f"no answer within {self.timeout_s:g} s"
        except httpx.HTTPError as e:
            detail = f"{type(e).__name__}: {str(e)[:200]}"
        log.warning("planner answer not used (%s): the rule planner answers", detail)
        return Answer(reference.plan(request)[1], "fallback", time.perf_counter() - t0, detail)

    def _post(self, request: dict, deadline: float) -> dict:
        with self._http.stream("POST", f"{self.url or ''}/plan", json=request) as res:
            body, status = _read_json(res, deadline), res.status_code
        try:
            if status == 200:
                check_plan(body, request)
                return body
            if status == 422:
                check_error(body)
                return body
        except Rejected as e:
            raise _Unusable(f"HTTP {status}: {e}") from None
        raise _Unusable(f"HTTP {status} is not a v3 answer")

    def health(self) -> dict | None:
        """The body of ``GET /healthz`` when it is a healthy v3 planner, else None. Never raises."""
        if self._http is None:
            return None
        try:
            with self._http.stream("GET", f"{self.url or ''}/healthz") as res:
                body = _read_json(res, time.perf_counter() + self.timeout_s)
            good = res.status_code == 200 and body.get("status") == "ok" and body.get("spec_version") == VERSION
            return body if good else None
        except (httpx.HTTPError, _Unusable, AttributeError):
            return None


def _read_json(res: httpx.Response, deadline: float) -> Any:
    body = bytearray()
    for chunk in res.iter_bytes():
        body += chunk
        if len(body) > MAX_REPLY_BYTES:
            raise _Unusable(f"the reply is more than {MAX_REPLY_BYTES} bytes")
        if time.perf_counter() > deadline:
            raise httpx.ReadTimeout("the reply took longer than the timeout")
    try:
        return json.loads(body)
    except ValueError:
        raise _Unusable(f"HTTP {res.status_code}: the body is not JSON") from None
