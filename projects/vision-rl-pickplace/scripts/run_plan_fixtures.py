"""Run the shared plan fixtures against a planner service, end to end (Plan B, B7).

    python scripts/run_plan_fixtures.py --url http://localhost:8100                       # the fake planner service
    python scripts/run_plan_fixtures.py --url https://<random>.trycloudflare.com          # M1: the planner's Colab tunnel
    python scripts/run_plan_fixtures.py --url $PLANNER_URL --markdown mismatches.md       # M2: the real service
    python scripts/run_plan_fixtures.py --url $PLANNER_URL --cases tests/fixtures/plan_heldout_v1/plan_cases.jsonl
                                                                                          # the 300 held-out cases

Each case in ``tests/fixtures/plan_spec_v1/plan_cases.jsonl`` is POSTed to ``<url>/plan``; the answer must
match the case's ``expect`` (the plan's steps, or the error code) and the schema. Messages and the planner's
extra numbers (confidence, latency) are not compared. ``--fake-only`` runs only the cases the rule-based fake
planner is expected to pass (``"fake": true``). A mismatch is written, ready to paste as an issue on the
planner repo (``--markdown``), because that is where a planner problem is fixed. ``--cases`` runs another file of
cases in the same format (the held-out set, ``scripts/make_planner_heldout.py``); results are broken down by tier,
and ``--out`` writes every answer as JSON. Exit code 1 on any mismatch.
Needs ``httpx`` and ``jsonschema`` (``pip install -e ".[remote,dev]"``); the planner's own URL is the only link
between the two repos.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import httpx
from jsonschema import Draft202012Validator

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "plan_spec_v1"


def validator(schema: dict, name: str) -> Draft202012Validator:
    return Draft202012Validator({"$ref": f"#/$defs/{name}", "$defs": schema["$defs"]})


def run_case(client: httpx.Client, url: str, case: dict, schema: dict) -> tuple[bool, str, float]:
    """(passed, what went wrong, seconds)."""
    t0 = time.perf_counter()
    try:
        body = case["request_raw"] if "request_raw" in case else json.dumps(case["request"])   # malformed JSON: as is
        res = client.post(f"{url}/plan", content=body, headers={"content-type": "application/json"})
    except httpx.HTTPError as exc:
        return False, f"no answer: {type(exc).__name__}: {exc}", time.perf_counter() - t0
    seconds = time.perf_counter() - t0
    try:
        body = res.json()
    except ValueError:
        return False, f"HTTP {res.status_code}, not JSON: {res.text[:120]!r}", seconds
    expect = case["expect"]
    if "steps" in expect:
        if res.status_code != 200:
            return False, f"expected a plan, got HTTP {res.status_code}: {body}", seconds
        problems = sorted(e.message for e in validator(schema, "response").iter_errors(body))
        if problems:
            return False, f"the answer breaks the schema: {problems[0]}", seconds
        if body["steps"] != expect["steps"]:
            return False, f"wrong steps: got {body['steps']}", seconds
        return True, "", seconds
    if res.status_code != 422:
        return False, f"expected HTTP 422 {expect['error']}, got HTTP {res.status_code}: {body}", seconds
    problems = sorted(e.message for e in validator(schema, "error").iter_errors(body))
    if problems:
        return False, f"the error breaks the schema: {problems[0]}", seconds
    if body["error"] != expect["error"]:
        return False, f"wrong error: got {body['error']!r}", seconds
    return True, "", seconds


def by_tier(rows: list[dict]) -> dict[str, list[int]]:
    """tier -> [passed, cases], in the order the tiers first appear."""
    out: dict[str, list[int]] = {}
    for row in rows:
        out.setdefault(row["tier"], [0, 0])
        out[row["tier"]][0] += row["ok"]
        out[row["tier"]][1] += 1
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", required=True, help="the planner's address, e.g. http://localhost:8100")
    ap.add_argument("--fixtures", type=Path, default=FIXTURES, help="a folder with plan_cases.jsonl and plan_schema.json")
    ap.add_argument("--cases", type=Path, help="a cases file (default: plan_cases.jsonl in --fixtures)")
    ap.add_argument("--fake-only", action="store_true", help='only the cases marked "fake": true')
    ap.add_argument("--timeout", type=float, default=30.0, help="seconds to wait for each answer (a cold start is slow)")
    ap.add_argument("--markdown", type=Path, help="write the mismatches here, ready to paste as an issue")
    ap.add_argument("--out", type=Path, help="write every case's result as JSON")
    args = ap.parse_args()
    schema = json.loads((args.fixtures / "plan_schema.json").read_text())
    cases_file = args.cases or args.fixtures / "plan_cases.jsonl"
    cases = [json.loads(line) for line in cases_file.read_text().splitlines() if line.strip()]
    if args.fake_only:
        cases = [c for c in cases if c["fake"]]
    url = args.url.rstrip("/")
    failures, times, rows = [], [], []
    with httpx.Client(timeout=args.timeout) as client:
        try:
            health = client.get(f"{url}/healthz").json()
        except (httpx.HTTPError, ValueError) as exc:
            sys.exit(f"FAIL {url}: /healthz did not answer ({type(exc).__name__}: {exc})")
        print(f"{url}: model {health.get('model')!r}, loaded={health.get('loaded')}; {len(cases)} cases")
        for case in cases:
            ok, why, seconds = run_case(client, url, case, schema)
            times.append(seconds)
            rows.append({"id": case["id"], "tier": case["tier"], "ok": ok, "why": why, "ms": round(seconds * 1000)})
            print(f"  {'ok  ' if ok else 'FAIL'} {case['id']:<22} {case['tier']:<12} {seconds * 1000:6.0f} ms  {why}")
            if not ok:
                failures.append((case, why))
    times.sort()
    print(f"{len(cases) - len(failures)}/{len(cases)} passed; median {times[len(times) // 2] * 1000:.0f} ms, "
          f"slowest {times[-1] * 1000:.0f} ms")
    print("by tier: " + ", ".join(f"{tier} {ok}/{n}" for tier, (ok, n) in by_tier(rows).items()))
    if args.out:
        args.out.write_text(json.dumps({"url": url, "model": health.get("model"), "cases": str(cases_file),
                                        "n": len(cases), "passed": len(cases) - len(failures),
                                        "by_tier": by_tier(rows), "rows": rows}, indent=1))
    if failures and args.markdown:
        lines = [f"## Plan fixtures: {len(failures)} of {len(cases)} cases failed against `{url}`", "",
                 (f"Planner: `{health.get('model')}`. Spec v1, cases from `{cases_file.name}` in "
                  f"`{cases_file.parent.name}` (`plan_spec_v1` is the same file in both repos)."), ""]
        for case, why in failures:
            request = case.get("request") or {}
            lines += [f"### `{case['id']}` ({case['tier']})", "",
                      f"> {request.get('instruction', case.get('request_raw', ''))}", "",
                      f"- request `objects`: {request.get('objects')}, `locations`: {request.get('locations')}",
                      f"- expected: `{json.dumps(case['expect'])}`", f"- got: {why}", ""]
        args.markdown.write_text("\n".join(lines))
        print(f"mismatches written to {args.markdown}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
