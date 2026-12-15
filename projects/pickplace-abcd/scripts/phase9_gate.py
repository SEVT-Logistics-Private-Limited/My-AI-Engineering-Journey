"""Phase 9 gate: typed sentences end to end, the planner service reading them (Plan Spec v2.1, instruction-only).

    python scripts/phase9_gate.py --key prep-smoke --seeds 43000-44343 --scale 0.05      # a look, tuning seeds
    python scripts/phase9_gate.py --key <planner release commit> --seeds 86600-87943 \\
        --planner-url http://127.0.0.1:8000 --exclude <planner dev cases.jsonl> --json docs/data/phase9.json

The robot sends each sentence **without** ``destination_station``; the planner reads it. Four tests, all gated:

    health    GET /healthz answers status "ok" and spec_version "2" (the whole body is recorded)
    contract  the 60 shared v2 cases over HTTP, unchanged (v2.1 must still answer every v2 request) (60/60)
    moves     12 pairs x 100 held-out sentences (``planning.wordings``) through the executor, reader "planner": a
              new session with the block at a, then the sentence; success = the planner's plan places at b, the
              block ends at b only, seen there only, and the plan came from the planner (no fallback) (1,200/1,200)
    refusals  6 categories x 24 sentences that must be refused (wrong "from", already there, two destinations,
              no destination, unknown station, other object): the planner's error code is the expected one and
              the robot does not move (144/144)

``--key`` seeds the sentence draw: for the gate, the planner side's frozen release commit, so no sentence is known
before the release is frozen. ``--exclude`` drops the planner side's own development sentences from the draw
(a .jsonl with ``request.instruction`` or ``instruction`` fields, or plain text, one sentence a line). The set's
SHA-256 is printed and saved. ``--seeds``: one range, as in ``chain_gate.py``; moves take the first 1,200 in pair
order, refusals the next 144. Without ``--planner-url`` the robot side's rule planner (which reads instruction-only
requests the same way) is served on a local port. Exit 0 only if all four pass.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

from chain_gate import CHUNK, _stats, parse_seeds
from executor_gate import _executor, contract, serve_rule_planner

SCALE_MIN = 1


def load_exclude(path: Path | None) -> list[str]:
    if path is None:
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("{"):
            row = json.loads(line)
            text = (row.get("request") or {}).get("instruction") or row.get("instruction")
            if text:
                out.append(text)
        else:
            out.append(line)
    return out


def health(url: str) -> dict:
    import httpx

    from pickplace_abcd.planning.client import PlannerClient

    with PlannerClient(url) as client:
        ok = client.healthy()
    try:
        body = httpx.get(f"{url.rstrip('/')}/healthz", timeout=5).json()
    except (httpx.HTTPError, ValueError) as exc:
        body = {"error": str(exc)[:200]}
    return {"pass": ok, "body": body}


def run_items(items: list[dict], planner_url: str) -> list[dict]:
    """Each item: a sentence (``wordings.Sentence`` as a dict) and its seed. A new session per sentence."""
    ex = _executor(planner_url)
    ex.reader = "planner"
    out = []
    try:
        for it in items:
            ex.new_session(it["seed"], it["start"])
            rec = ex.command(it["instruction"], it["seed"]).to_dict()
            rec.update(start=it["start"], expect=it["expect"], category=it["category"], naming=it["naming"],
                       pair=f"{it['start'][-1]}>{it['expect'][-1]}" if it["category"] == "move" else "-")
            rec["ok"] = good(rec)
            out.append(rec)
    finally:
        ex.env.close()
        ex.planner.close()
    return out


def good(r: dict) -> bool:
    from_planner = r["answer_source"] == "planner"
    if r["category"] == "move":
        return from_planner and r["outcome"] == "success" and r["destination"] == r["expect"]
    return (from_planner and r["outcome"] == "plan" and r["phase"] == "plan" and r["error_code"] == r["expect"]
            and not r["moved"])


def summarise_moves(records: list[dict]) -> dict:
    fails = [r for r in records if not r["ok"]]
    chains = [r["chain"] for r in records if r["chain"]]
    by = lambda key: {k: f"{sum(r['ok'] for r in records if r[key] == k)}/{sum(r[key] == k for r in records)}"
                      for k in sorted({r[key] for r in records})}
    return {
        "episodes": len(records), "success": len(records) - len(fails),
        "by_pair": by("pair"), "by_naming": by("naming"),
        "failures_by_stage": dict(Counter(r["outcome"] if r["outcome"] != "success" else "plan" for r in fails)),
        "failures_by_phase": dict(Counter(r["phase"] for r in fails)),
        "answer_sources": dict(Counter(r["answer_source"] for r in records)),
        "planner_retries": sum(r["answer_detail"].startswith("retried") for r in records),
        "robot_reading_agrees": sum(r["robot_reading"] == r["expect"] for r in records),
        "check": {"at_b_only": sum(c["at_stations"] == [f"STATION_{c['pair'][-1]}"] for c in chains),
                  "seen_at_b_only": sum(c["seen_at"] == [f"STATION_{c['pair'][-1]}"] for c in chains)},
        "pick_recoveries": dict(Counter(x for c in chains for x in c["pick_recoveries"])),
        "replaced": sum(bool(c["replaces"]) for c in chains),
        "place_distance_mm": _stats([c["place"].get("distance_to_goal_mm") for c in chains if c["place"]], 2),
        "plan_ms": _stats([1000 * r["plan_seconds"] for r in records], 2),
        "seconds_per_command": _stats([r["seconds"] for r in records], 2),
        "failures": fails,
    }


def summarise_refusals(records: list[dict]) -> dict:
    fails = [r for r in records if not r["ok"]]
    return {"cases": len(records), "pass_count": len(records) - len(fails),
            "by_category": {k: f"{sum(r['ok'] for r in records if r['category'] == k)}/"
                               f"{sum(r['category'] == k for r in records)}"
                            for k in sorted({r["category"] for r in records})},
            "answer_sources": dict(Counter(r["answer_source"] for r in records)),
            "moved": sum(r["moved"] for r in records),
            "plan_ms": _stats([1000 * r["plan_seconds"] for r in records if r["plan_seconds"]], 2),
            "failures": fails}


def main() -> int:
    from pickplace_abcd.planning import wordings

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--key", required=True, help="seeds the sentence draw (gate: the planner release commit)")
    parser.add_argument("--seeds", required=True, help="one seed range with at least 1,344 seeds")
    parser.add_argument("--scale", type=float, default=1.0, help="fraction of the sentences per pair / category")
    parser.add_argument("--planner-url", help="a Plan Spec v2.1 planner (default: the rule planner served here)")
    parser.add_argument("--exclude", type=Path, help="the planner side's development sentences, never drawn")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 4)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    try:
        seeds = parse_seeds(args.seeds)
    except ValueError as e:
        parser.error(str(e))
    if not 0 < args.scale <= 1:
        parser.error("--scale must be in (0, 1]")
    exclude = load_exclude(args.exclude)
    moves, refusals = wordings.moves(args.key, exclude), wordings.refusals(args.key, exclude)
    need = len(moves) + len(refusals)
    if len(seeds) < need:
        parser.error(f"--seeds gives {len(seeds)} seeds; the gate needs {need}")
    digest = wordings.digest(moves + refusals)
    items = [dict(asdict(s), seed=seed) for s, seed in zip(moves + refusals, seeds)]

    def take(rows: list[dict], group: str, per: int) -> list[dict]:     # the first ``scale`` of each group
        n, seen, out = max(SCALE_MIN, round(per * args.scale)), Counter(), []
        for r in rows:
            k = (r["start"], r["expect"]) if group == "pair" else r["category"]
            if seen[k] < n:
                seen[k] += 1
                out.append(r)
        return out

    move_items = take(items[:len(moves)], "pair", wordings.PER_PAIR)
    refusal_items = take(items[len(moves):], "category", wordings.PER_REFUSAL)

    url, server = (args.planner_url, None) if args.planner_url else serve_rule_planner()
    t0 = time.time()
    health_res = health(url)
    contract_res = contract(url)
    todo = move_items + refusal_items
    jobs = [todo[k:k + CHUNK] for k in range(0, len(todo), CHUNK)]
    records: list[dict] = []
    with ProcessPoolExecutor(args.workers) as pool:
        for chunk in pool.map(run_items, jobs, [url] * len(jobs)):
            records.extend(chunk)
    wall = time.time() - t0
    if server is not None:
        server.should_exit = True

    m = summarise_moves([r for r in records if r["category"] == "move"])
    rf = summarise_refusals([r for r in records if r["category"] != "move"])
    tests = {"health": health_res["pass"], "contract": contract_res["pass"],
             "moves": m["success"] == m["episodes"], "refusals": rf["pass_count"] == rf["cases"]}
    summary = {"planner": args.planner_url or "rule planner (planning.server) over local HTTP",
               "key": args.key, "sentences_sha256": digest, "sentences": {"moves": len(moves),
                                                                         "refusals": len(refusals)},
               "excluded": len(exclude), "scale": args.scale,
               "seeds": [items[0]["seed"], items[-1]["seed"]], "pass": all(tests.values()), "tests": tests,
               "health": health_res, "contract": contract_res, "moves": m, "refusals": rf,
               "timing": {"wall_s": round(wall, 1), "workers": args.workers, "cpus": os.cpu_count(),
                          "commands": len(records), "commands_per_s": round(len(records) / wall, 3)}}

    print(f"sentences key {args.key!r}  sha256 {digest}  ({len(moves)} moves, {len(refusals)} refusals, "
          f"{len(exclude)} excluded)")
    print(f"{'PASS' if tests['health'] else 'FAIL'}     health    {health_res['body']}")
    c = contract_res
    print(f"{'PASS' if tests['contract'] else 'FAIL'}     contract  {c['pass_count']}/{c['cases']}  "
          f"{c['by_category']}")
    for f in c["failures"]:
        print(f"  contract failure {f}")
    print(f"{'PASS' if tests['moves'] else 'FAIL'}     moves     {m['success']}/{m['episodes']}  by stage "
          f"{m['failures_by_stage'] or '-'}  sources {m['answer_sources']} (retried {m['planner_retries']})  "
          f"check {m['check']}")
    print(f"          by pair {m['by_pair']}")
    print(f"          by naming {m['by_naming']}  robot reading agrees {m['robot_reading_agrees']}/{m['episodes']}")
    print(f"          place {m['place_distance_mm']} mm  plan {m['plan_ms']} ms  s/command {m['seconds_per_command']}")
    for f in m["failures"]:
        print(f"  move failure {f['pair']} seed {f['seed']}: {f['outcome']} at {f['phase']}: {f['reason']}  "
              f"({f['instruction']!r} -> {f['destination']}, want {f['expect']}; from {f['answer_source']} "
              f"{f['answer_detail']})")
    print(f"{'PASS' if tests['refusals'] else 'FAIL'}     refusals  {rf['pass_count']}/{rf['cases']}  "
          f"{rf['by_category']}  moved {rf['moved']}  sources {rf['answer_sources']}")
    for f in rf["failures"]:
        print(f"  refusal failure {f['category']} seed {f['seed']}: got {f['outcome']}/{f['error_code']} at "
              f"{f['phase']}, want {f['expect']}  ({f['instruction']!r}, block at {f['start']}; "
              f"{f['answer_source']} {f['answer_detail']})")
    print(f"tests     {tests}")
    print(f"timing    {summary['timing']}")
    print(f"overall   {'PASS' if summary['pass'] else 'FAIL'}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, indent=2, default=str) + "\n")
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
