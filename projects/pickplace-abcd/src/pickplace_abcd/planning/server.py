"""The rule planner behind the Plan Spec v2 HTTP contract: ``GET /healthz`` and ``POST /plan``.

The same endpoints, bodies and status codes as the planner service (200 for a plan; 400 for INVALID_REQUEST, 422
for the other three codes), so the robot's client, the executor and the gates run unchanged against either. Used
in tests and to try the client end to end; it is not the planner service.

    uvicorn pickplace_abcd.planning.server:app --port 8001
"""

from __future__ import annotations

from typing import Any

from fastapi import Body, FastAPI
from fastapi.responses import JSONResponse

from . import rules
from .spec import SPEC_VERSION, check_error, check_plan

STATUS = {"INVALID_REQUEST": 400, "UNSUPPORTED_OBJECT": 422, "INVALID_STATION": 422, "PLAN_NOT_POSSIBLE": 422}


def create_app() -> FastAPI:
    app = FastAPI(title="pickplace-abcd rule planner (Plan Spec v2)")

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok", "spec_version": SPEC_VERSION}

    @app.post("/plan")
    def plan(request: Any = Body(default=None)) -> JSONResponse:      # noqa: B008 (FastAPI's idiom)
        body = rules.plan(request) if isinstance(request, dict) else rules.error_body(
            "INVALID_REQUEST", "the request must be a JSON object")
        if "error" in body:
            return JSONResponse(body, status_code=STATUS[check_error(body)])
        check_plan(body, request)
        return JSONResponse(body, status_code=200)

    return app


app = create_app()

__all__ = ["STATUS", "app", "create_app"]
