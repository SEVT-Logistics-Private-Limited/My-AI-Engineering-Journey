"""The planner service for Plan Spec v4.  Start: uvicorn api_v4:app --port 8001 --timeout-keep-alive 30"""
import json
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from jsonschema import Draft202012Validator

import farm_rules_v4 as rules
from starter_reader_v4 import read

PLANNER_VERSION, MAX_BODY = "4.0.0", 64 * 1024


def _schema(name):
    return Draft202012Validator(json.loads((Path(__file__).parent / name).read_text(encoding="utf-8")))


REQUEST = _schema("request_schema_v4.json")
ANSWER = {200: _schema("plan_schema_v4.json"), 422: _schema("error_response_schema_v4.json")}


def invalid(message):
    return JSONResponse({"spec_version": "4", "error": {"code": "INVALID_REQUEST", "message": message}}, status_code=422)


def make_app(reader, planner_version, name):
    """reader: words -> (answer, how sure). The rules and the model are served by the same code."""
    app = FastAPI(title="Farm planner", version=planner_version)

    @app.get("/healthz")
    def healthz():
        return {"status": "ok", "spec_version": "4", "planner_version": planner_version, "reader": name}

    @app.post("/plan")
    async def plan(request: Request):
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > MAX_BODY:
                return invalid("The request body is larger than 64 KiB.")
        try:
            body = json.loads(bytes(raw))
            good = REQUEST.is_valid(body)
        except (ValueError, RecursionError):
            return invalid("The request body is not valid JSON.")
        if not good:
            return invalid("The request does not follow the v4 request schema.")
        status, answer = await run_in_threadpool(rules.answer_request, body, reader)
        ANSWER[status].validate(answer)                 # never send an answer that breaks the contract
        return JSONResponse(answer, status_code=status)

    return app


app = make_app(read, PLANNER_VERSION, "rules")
