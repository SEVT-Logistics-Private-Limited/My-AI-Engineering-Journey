"""Loaders for the shared plan-spec fixtures (``tests/fixtures/plan_spec_v1``)."""

from __future__ import annotations

import json
from pathlib import Path

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "plan_spec_v1"


def load_schema() -> dict:
    return json.loads((FIXTURE_DIR / "plan_schema.json").read_text())


def _jsonl(name: str) -> list[dict]:
    return [json.loads(line) for line in (FIXTURE_DIR / name).read_text().splitlines() if line.strip()]


def load_cases() -> list[dict]:
    """POST /plan requests and the answer each must get."""
    return _jsonl("plan_cases.jsonl")


def load_response_cases() -> list[dict]:
    """Planner answers (model outputs) and whether a v1 plan may be built from them."""
    return _jsonl("plan_response_cases.jsonl")


def request_body(case: dict) -> str:
    """The exact bytes to POST: ``request_raw`` for the malformed-JSON case, else ``request`` as JSON."""
    return case["request_raw"] if "request_raw" in case else json.dumps(case["request"])
