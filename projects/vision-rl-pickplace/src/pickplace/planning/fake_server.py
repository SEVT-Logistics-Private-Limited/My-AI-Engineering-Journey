"""The fake planner as a web service with the real planner's API (``POST /plan``, ``GET /healthz``).

For local runs while the real model is not ready: ``python scripts/fake_planner_server.py``
serves it on port 8100, and ``PLANNER_URL=http://localhost:8100`` points the simulation at it.
"""

from __future__ import annotations

import json

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from .fake_planner import MODEL, FakePlanner
from .spec import Health, PlanError, PlannerRejected, PlanRequest


def _refusal(code: str, message: str) -> JSONResponse:
    return JSONResponse(PlanError(error=code, message=message[:500]).model_dump(), status_code=422)


def create_fake_planner_app(planner: FakePlanner | None = None) -> FastAPI:
    planner = planner or FakePlanner()
    app = FastAPI(title="fake planner", docs_url=None, redoc_url=None, openapi_url=None)

    @app.post("/plan")
    async def plan(request: Request) -> JSONResponse:
        try:
            body = PlanRequest.model_validate(json.loads(await request.body()))
        except (ValueError, ValidationError) as exc:      # bad JSON and bad fields alike
            detail = exc.errors(include_url=False)[0]["msg"] if isinstance(exc, ValidationError) else "not JSON"
            return _refusal("bad_request", detail)
        try:
            return JSONResponse(planner.plan(body).model_dump(mode="json"))
        except PlannerRejected as exc:
            return _refusal(exc.code, exc.message)

    @app.get("/healthz")
    async def healthz() -> JSONResponse:
        return JSONResponse(Health(ok=True, model=MODEL, loaded=True).model_dump())

    return app


__all__ = ["create_fake_planner_app"]
