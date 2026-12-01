"""Loaders for the shared plan-spec fixtures (``tests/fixtures/plan_spec_v1``)."""

from __future__ import annotations

import json
from pathlib import Path

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "plan_spec_v1"


def load_schema() -> dict:
    return json.loads((FIXTURE_DIR / "plan_schema.json").read_text())


def load_cases() -> list[dict]:
    return [json.loads(line) for line in (FIXTURE_DIR / "plan_cases.jsonl").read_text().splitlines() if line.strip()]
