"""The robot's side of the planner API (Plan Spec v2): ask over HTTP, check the answer, never wait long.

``PlannerClient(url).plan(request)`` posts the request to ``<url>/plan`` and waits at most ``timeout_s`` (5 s, the
plan's fallback time) in total. The answer is one of:

* a plan (HTTP 200) that passes ``spec.check_plan`` against the request it answers: ``Answer.plan``;
* a refusal (HTTP 400 or 422) with a valid v2 error body: ``Answer.error_code``. A refusal is an answer, not an
  outage: the robot stops before any motion and says why;
* a connection that fails before an answer arrives (e.g. the server closed an idle keep-alive connection just
  as the request went out, F12) is retried once on a new connection, inside the same total time; ``/plan`` is a
  pure function of the request, so asking twice is safe. A retried answer says so in ``detail``;
* anything else (no planner configured, down, slow, a status or body outside the contract, a plan that does not
  answer this request): the rule planner answers instead (``source == "fallback"`` with the reason in
  ``detail``), so every request gets an answer and the record says whose it was.

The robot never runs a plan it has not checked; see ``spec.check_plan``.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from . import rules
from .spec import SPEC_VERSION, ContractError, check_error, check_plan

log = logging.getLogger("pickplace_abcd.planning")

DEFAULT_TIMEOUT_S = 5.0
MAX_REPLY_BYTES = 65_536        # a plan is a few hundred bytes; a bigger body is not read into memory
REFUSAL_STATUS = (400, 422)     # the planner's mapping of the four v2 error codes
KEEPALIVE_EXPIRY_S = 1.0        # drop idle connections before common server idle timeouts (uvicorn 5 s, gunicorn 2 s)
# Failures where the connection broke before an answer: retry once (F12). Timeouts are not retried (the deadline).
RETRY_ERRORS = (httpx.ConnectError, httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError)


@dataclass(frozen=True)
class Answer:
    body: dict                                   # the v2 plan or error body
    source: Literal["planner", "fallback", "rules"]
    seconds: float                               # from asking to having a checked answer
    detail: str = ""                             # fallback: why the planner's answer was not used; or a retry

    @property
    def plan(self) -> dict | None:
        return None if "error" in self.body else self.body

    @property
    def error_code(self) -> str | None:
        return self.body["error"]["code"] if "error" in self.body else None


class _Unusable(Exception):
    """The planner's answer cannot be used (outage or contract violation): fall back."""


class PlannerClient:
    def __init__(self, url: str | None = None, timeout_s: float = DEFAULT_TIMEOUT_S,
                 transport: httpx.BaseTransport | None = None, http: httpx.Client | None = None):
        """``transport`` or a whole ``http`` client (e.g. Starlette's ``TestClient``) replace the network in tests."""
        if timeout_s <= 0:
            raise ValueError("timeout_s must be positive")
        self.url = url.rstrip("/") if url else None
        self.timeout_s = timeout_s
        if http is not None and not self.url:
            raise ValueError("an http client needs the planner's url")
        self._http = http or (httpx.Client(timeout=timeout_s, transport=transport,
                                           limits=httpx.Limits(keepalive_expiry=KEEPALIVE_EXPIRY_S))
                               if self.url else None)

    def close(self) -> None:
        if self._http is not None:
            self._http.close()

    def __enter__(self) -> PlannerClient:       # noqa: PYI034 (typing.Self needs 3.11; we support 3.10)
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def plan(self, request: dict) -> Answer:
        t0 = time.perf_counter()
        if self._http is None:
            return Answer(rules.plan(request), "rules", time.perf_counter() - t0)
        # In a thread of its own: httpx limits each phase of a call, never the sum, and timeout_s is for everything (F26).
        # A call that is given up ends by itself soon after; its answer is not read.
        came: queue.SimpleQueue[tuple[dict | None, str]] = queue.SimpleQueue()
        threading.Thread(target=lambda: came.put(self._call(request, t0 + self.timeout_s)), name="ask-planner",
                         daemon=True).start()
        try:
            body, detail = came.get(timeout=self.timeout_s)
        except queue.Empty:
            body, detail = None, self._too_slow()
        if body is not None:
            return Answer(body, "planner", time.perf_counter() - t0, detail)
        log.warning("planner answer not used (%s): the rule planner answers", detail)
        return Answer(rules.plan(request), "fallback", time.perf_counter() - t0, detail)

    def _too_slow(self) -> str:
        return f"no answer within {self.timeout_s:g} s"

    def _call(self, request: dict, deadline: float) -> tuple[dict | None, str]:
        """The checked answer and what is worth noting about it, or None and why there is none to use. Never raises."""
        retried = ""
        try:
            try:
                return self._ask(request, deadline), ""
            except RETRY_ERRORS as exc:
                if time.perf_counter() >= deadline:
                    raise
                retried = f"retried once after {type(exc).__name__}: {str(exc)[:120]}"
                log.info("planner connection failed (%s): asking again on a new connection", retried)
                return self._ask(request, deadline), retried
        except _Unusable as exc:
            return None, str(exc)
        except httpx.TimeoutException:
            return None, self._too_slow()
        except Exception as exc:                # noqa: BLE001 (e.g. a mistyped address: the rule planner answers)
            return None, f"{type(exc).__name__}: {str(exc)[:200]}" + (f" ({retried})" if retried else "")

    def _ask(self, request: dict, deadline: float) -> dict:
        assert self._http is not None
        with self._http.stream("POST", f"{self.url}/plan", json=request) as res:
            body = _read_json(res, deadline)
            status = res.status_code
        try:
            if status == 200:
                check_plan(body, request)
                return body
            if status in REFUSAL_STATUS:
                check_error(body)
                return body
        except ContractError as exc:
            raise _Unusable(f"HTTP {status}: {exc}") from None
        raise _Unusable(f"HTTP {status} is not a v2 answer")

    def healthy(self) -> bool:
        """``GET /healthz`` answers ``{"status": "ok", "spec_version": "2"}``; never raises."""
        if self._http is None:
            return False
        try:
            with self._http.stream("GET", f"{self.url}/healthz") as res:
                body = _read_json(res, time.perf_counter() + self.timeout_s)
                return (res.status_code == 200 and isinstance(body, dict) and body.get("status") == "ok"
                        and body.get("spec_version") == SPEC_VERSION)
        except (httpx.HTTPError, httpx.InvalidURL, _Unusable):
            return False


def _read_json(res: httpx.Response, deadline: float) -> Any:
    declared = res.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_REPLY_BYTES:
        raise _Unusable(f"the reply is {declared} bytes, more than {MAX_REPLY_BYTES}")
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


__all__ = ["DEFAULT_TIMEOUT_S", "KEEPALIVE_EXPIRY_S", "MAX_REPLY_BYTES", "Answer", "PlannerClient"]
