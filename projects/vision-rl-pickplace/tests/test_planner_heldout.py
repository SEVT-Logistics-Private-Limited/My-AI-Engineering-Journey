"""The held-out planner set (zero-failure plan, step 5) and the tools that run it against a planner service."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import pytest

from pickplace.config import load_config
from pickplace.planning.spec import LOCATIONS_V1, EndStep, FindStep, PickStep, PlaceStep, PlanRequest
from pickplace.planning.validate import validate_plan

ROOT = Path(__file__).resolve().parents[1]
HELDOUT = ROOT / "tests" / "fixtures" / "plan_heldout_v1" / "plan_cases.jsonl"
SHARED = ROOT / "tests" / "fixtures" / "plan_spec_v1" / "plan_cases.jsonl"


def _load(name: str):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _cases(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


@pytest.fixture(scope="module")
def cases() -> list[dict]:
    return _cases(HELDOUT)


@pytest.fixture(scope="module")
def planner_url():
    import uvicorn

    from pickplace.planning.fake_server import create_fake_planner_app

    server = uvicorn.Server(uvicorn.Config(create_fake_planner_app(), host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    thread.join(5)


# ------------------------------------------------------------------------------------------- the set itself
def test_the_checked_in_set_is_exactly_what_the_generator_builds():
    """Frozen: any change to the generator or the shared phrase lists shows up here, not silently in a run."""
    maker = _load("make_planner_heldout")
    assert HELDOUT.read_text() == maker.render(maker.build())


def test_300_cases_in_the_planned_mix_with_unique_ids_and_wordings(cases):
    assert len(cases) == 300
    assert Counter(c["tier"] for c in cases) == {"wording": 140, "synonym": 30, "subset": 30,
                                                 "cannot_plan": 50, "unsupported": 50}
    assert len({c["id"] for c in cases}) == 300
    assert len({c["request"]["instruction"].lower() for c in cases}) == 300


def test_no_case_repeats_a_shared_case_or_a_generated_instruction(cases):
    evaluate = _load("evaluate_instructions")
    known = {(c.get("request") or {}).get("instruction", "").lower() for c in _cases(SHARED)}
    known |= {it["text"].lower() for it in evaluate.build_instructions(500)}
    assert not known & {c["request"]["instruction"].lower() for c in cases}


def test_every_request_is_valid_and_every_expected_plan_passes_the_checks(cases):
    cfg = load_config()
    kinds = {"FIND": FindStep, "PICK": PickStep, "PLACE": PlaceStep, "END": EndStep}
    for case in cases:
        request = PlanRequest.model_validate(case["request"])
        assert set(request.locations) <= set(LOCATIONS_V1)
        expect = case["expect"]
        if "steps" in expect:
            steps = [kinds[s["action"]].model_validate(s) for s in expect["steps"]]
            validate_plan(steps, cfg.scene.objects, request.locations)
            assert expect["steps"][2]["location"] in request.locations
        else:
            assert expect["error"] in ("cannot_plan", "unsupported")


def test_plans_are_balanced_over_the_three_zones(cases):
    zones = Counter(c["expect"]["steps"][2]["location"] for c in cases if c["tier"] in ("wording", "subset"))
    assert zones == {"GREEN_ZONE": 57, "BLUE_ZONE": 57, "PURPLE_ZONE": 56}


def test_the_rule_planner_answers_every_case_except_the_colour_synonyms_it_does_not_know(cases):
    """The rules are the live page's fallback: a regression in them shows up as a case leaving this list."""
    missed = [c for c in cases if not c["fake"]]
    assert {c["tier"] for c in missed} == {"synonym"}
    assert all("violet" not in c["request"]["instruction"].lower() for c in missed)


# ------------------------------------------------------------------- the tools, over HTTP, as on the real one
def test_the_fixture_runner_runs_the_held_out_set_and_breaks_results_down_by_tier(planner_url, tmp_path):
    out = tmp_path / "heldout.json"
    run = subprocess.run([sys.executable, str(ROOT / "scripts" / "run_plan_fixtures.py"), "--url", planner_url,
                          "--cases", str(HELDOUT), "--out", str(out)], capture_output=True, text=True, timeout=120, check=False)
    fake = sum(c["fake"] for c in _cases(HELDOUT))
    assert run.returncode == 1                                         # the synonyms only a model knows
    assert f"{fake}/300 passed" in run.stdout
    assert "by tier: wording 140/140, synonym" in run.stdout and "unsupported 50/50" in run.stdout
    report = json.loads(out.read_text())
    assert report["n"] == 300 and report["passed"] == fake and len(report["rows"]) == 300
    assert report["by_tier"]["cannot_plan"] == [50, 50]


def test_plan_only_sends_every_instruction_to_the_planner_service_on_one_event_loop(planner_url):
    """Regression: a fresh asyncio.run() per request broke the second request ("Event loop is closed"), so
    ``--planner-url`` could never measure a real planner."""
    evaluate = _load("evaluate_instructions")
    items = evaluate.build_instructions(12)
    rows = evaluate.work((items, planner_url, 0, False, None, True, None))
    assert [r["source"] for r in rows] == ["planner"] * 12
    assert all(r["ok"] for r in rows), [r["message"] for r in rows if not r["ok"]]


def test_plan_only_counts_a_fallback_answer_as_a_plan_failure_when_measuring_a_planner():
    evaluate = _load("evaluate_instructions")
    steps = [FindStep(action="FIND", object="RED_BLOCK"), PickStep(action="PICK", object="RED_BLOCK"),
             PlaceStep(action="PLACE", location="BLUE_ZONE"), EndStep(action="END")]
    cfg = load_config()
    row = {"ok": False, "cause": None, "message": "", "source": "fallback"}
    assert evaluate.check_plan_only(row, steps, "BLUE_ZONE", cfg, True)["cause"] == "plan"
    assert evaluate.check_plan_only(row, steps, "BLUE_ZONE", cfg, False)["ok"]
    wrong = evaluate.check_plan_only({**row, "source": "planner"}, steps, "GREEN_ZONE", cfg, True)
    assert not wrong["ok"] and "asked for GREEN_ZONE" in wrong["message"]


def test_the_200_instructions_are_exported_as_cases_the_rules_all_plan_into_the_right_zone():
    """instructions_200.jsonl: the same 200 as evaluate_instructions.py, for checking a planner without the robot."""
    maker = _load("make_planner_heldout")
    path = HELDOUT.with_name("instructions_200.jsonl")
    assert path.read_text() == maker.render(maker.build_instruction_cases())
    evaluate = _load("evaluate_instructions")
    cases = _cases(path)
    assert [c["request"]["instruction"] for c in cases] == [it["text"] for it in evaluate.build_instructions(200)]
    from pickplace.planning.fake_planner import FakePlanner
    for case in cases:
        steps = FakePlanner().plan(PlanRequest.model_validate(case["request"])).steps
        assert [s.model_dump(mode="json", exclude_none=True) for s in steps] == case["expect"]["steps"]
