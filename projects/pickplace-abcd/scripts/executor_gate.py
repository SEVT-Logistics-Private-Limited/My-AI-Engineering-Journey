"""Phase 7 gate: the executor with a Plan Spec v2 planner over HTTP (camera mode, release switches on).

    python scripts/executor_gate.py --seeds 35000-38599 --scale 0.1          # a quick look on tuning seeds
    python scripts/executor_gate.py --seeds 72200-75799 --json docs/data/phase7_executor.json
    python scripts/executor_gate.py --seeds ... --planner-url http://127.0.0.1:8000    # another v2 planner

Three tests, all gated:

    contract  the 60 shared cases (spec_v2/plan_cases_v2.jsonl): every response fixture follows the schemas, and
              the planner answers each case over HTTP with the expected plan or error code (60/60)
    stops     every error answer stops the robot before any motion: the 25 shared error fixtures served as the
              planner's answer, 4 plans that do not answer the request, and 5 refusals of the robot's own (an
              instruction it cannot read, a "from X" that is wrong, the block already there); the arm and the
              block must not move (34/34)
    matrix    12 pairs x 300 commands through the executor: a new session with the block at a (any yaw, the
              start rule), then an instruction to b in one of the phrasings below; success = the block at b
              only, seen there only, and every plan from the planner (no fallback) (3,600/3,600)

Without ``--planner-url`` the gate serves the rule planner (``planning.server``) on a local port and the
executor asks it over HTTP, so the network path is the one a planner service gets. ``--seeds`` as in
``chain_gate.py`` (12 x 300 seeds, in one range). Exit 0 only if all three pass.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import permutations
from pathlib import Path

from chain_gate import CHUNK, PER_PAIR, _stats, parse_seeds

CORNER = {"STATION_A": "front-left", "STATION_B": "back-left", "STATION_C": "back-right", "STATION_D": "front-right"}
COLOUR = {"STATION_A": "green", "STATION_B": "blue", "STATION_C": "purple", "STATION_D": "yellow"}
PHRASES = (
    lambda a, b: f"move the block from {a[-1]} to {b[-1]}",
    lambda a, b: f"move the block to station {b[-1].lower()}",
    lambda a, b: f"Put RED_BLOCK in {b}",
    lambda a, b: f"move the cube to the {CORNER[b]} station",
    lambda a, b: f"send the red block to the {COLOUR[b]} zone",
    lambda a, b: f"Can you place RED_BLOCK at {b}?",
)


def instruction(a: str, b: str, seed: int) -> str:
    return PHRASES[seed % len(PHRASES)](a, b)


# ---------------------------------------------------------------------- the planner over HTTP
def serve_rule_planner() -> tuple[str, object]:
    import uvicorn

    from pickplace_abcd.planning.server import app

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            return f"http://127.0.0.1:{port}", server
        time.sleep(0.05)
    raise RuntimeError("the rule planner did not start")


def contract(url: str) -> dict:
    from pickplace_abcd.planning import spec
    from pickplace_abcd.planning.client import PlannerClient

    cases = spec.load_cases()
    fixtures = {r["case_id"]: r["expected_response"] for r in spec.load_cases("plan_response_cases_v2.jsonl")}
    rows = []
    with PlannerClient(url) as client:
        healthy = client.healthy()
        for c in cases:
            exp, fx = c["expected"], fixtures[c["case_id"]]
            row = {"case_id": c["case_id"], "category": c["category"]}
            try:
                if exp["status"] == "SUCCESS":
                    spec.check_plan(fx, c["request"])
                else:
                    spec.check_error(fx)
                row["fixture_ok"] = True
            except spec.ContractError as e:
                row["fixture_ok"], row["fixture_error"] = False, str(e)
            ans = client.plan(c["request"])
            row.update(source=ans.source, ms=round(1000 * ans.seconds, 2), detail=ans.detail)
            row["answer_ok"] = ans.source == "planner" and (
                ans.plan is not None and ans.plan["steps"] == exp["actions"] if exp["status"] == "SUCCESS"
                else ans.error_code == exp["error_code"])
            if not row["answer_ok"]:
                row["answer"] = ans.body
            rows.append(row)
    ok = [r for r in rows if r["fixture_ok"] and r["answer_ok"]]
    by_cat = Counter(r["category"] for r in rows)
    return {"healthy": healthy, "cases": len(rows), "pass_count": len(ok), "pass": healthy and len(ok) == len(rows),
            "by_category": {k: f"{sum(r['category'] == k for r in ok)}/{n}" for k, n in sorted(by_cat.items())},
            "answer_ms": _stats([r["ms"] for r in rows], 2), "failures": [r for r in rows if r not in ok]}


# ---------------------------------------------------------------------- the robot (worker processes)
def _executor(planner_url: str | None, rotated: bool = True):
    from pickplace.config import load_config, project_path

    from pickplace_abcd.env import StationPickPlaceEnv
    from pickplace_abcd.equivalence import live_evaluate
    from pickplace_abcd.executor import ABCDExecutor
    from pickplace_abcd.planning.client import PlannerClient

    cfg = load_config()
    if not (cfg.rl.pick_recovery and cfg.rl.align_wrist and cfg.perception.occlusion_check):
        raise RuntimeError("the release switches (pick_recovery, align_wrist, occlusion_check) must be on")
    ev = live_evaluate()
    lift = ev._load_policy(cfg, str(project_path(ev.DEFAULT_MODELS["lift"])))
    env = StationPickPlaceEnv(cfg, station="STATION_A", obs_source="perception",
                              object_yaw_range=cfg.object.yaw_range if rotated else None)
    return ABCDExecutor(env, lift, PlannerClient(planner_url))


def run_chunk(a: str, b: str, seeds: list[int], planner_url: str, rotated: bool = True) -> list[dict]:
    ex = _executor(planner_url, rotated)
    out = []
    try:
        for s in seeds:
            ex.new_session(s, a)
            rec = ex.command(instruction(a, b, s), s).to_dict()
            rec["pair"] = f"{a[-1]}>{b[-1]}"
            out.append(rec)
    finally:
        ex.env.close()
        ex.planner.close()
    return out


def run_stops(seed: int) -> list[dict]:
    """Every error answer stops the robot before any motion (the arm and the block keep their poses)."""
    import numpy as np
    import pybullet as p
    from pickplace.sim import ARM_JOINTS

    from pickplace_abcd.executor import BLOCK_ID, scene_for
    from pickplace_abcd.planning import rules, spec
    from pickplace_abcd.planning.client import Answer, PlannerClient

    class Scripted(PlannerClient):
        def __init__(self, body):
            super().__init__(None)
            self.body = body

        def plan(self, request):
            return Answer(self.body, "planner", 0.0)

    def state(env):
        sc = env.scene.world
        q = [p.getJointState(sc.robot_id, j, physicsClientId=sc.client)[0] for j in ARM_JOINTS]
        pos, orn = p.getBasePositionAndOrientation(sc.object_id, physicsClientId=sc.client)
        return np.r_[q, pos, orn]

    def plan_to(station, oid=BLOCK_ID, conf=0.95):
        body = rules.plan(rules.build_request("x", scene_for("STATION_B"), station, BLOCK_ID))
        body["steps"][0]["object_id"] = body["steps"][1]["object_id"] = oid
        body["confidence"] = conf
        return body

    cases = [(f["case_id"], f["expected_response"], "move the block to station C")
             for f in spec.load_cases("plan_response_cases_v2.jsonl") if f["expected_response_type"] == "ERROR"]
    cases += [("plan for another destination", plan_to("STATION_D"), "move the block to station C"),
              ("plan for another object", plan_to("STATION_C", "RED_BLOCK_02"), "move the block to station C"),
              ("plan below 0.90", plan_to("STATION_C", conf=0.5), "move the block to station C"),
              ("plan with one step", {"spec_version": "2", "steps": [{"action": "END"}], "confidence": 1.0},
               "move the block to station C")]
    cases += [(f"robot refuses: {t}", None, t) for t in (
        "move the blue block to C", "move the block to station e", "move it", "move the block from A to C",
        "move the block to station B")]
    ex = _executor(None)
    out = []
    try:
        for name, body, text in cases:
            ex.planner = Scripted(body) if body is not None else PlannerClient(None)
            ex.new_session(seed, "STATION_B")
            before = state(ex.env)
            r = ex.command(text, seed)
            moved = float(np.max(np.abs(state(ex.env) - before)))
            out.append({"case": name, "outcome": r.outcome, "phase": r.phase, "error_code": r.error_code,
                        "reason": r.reason, "max_change": moved,
                        "ok": r.outcome == "plan" and not r.moved and moved < 1e-4})
    finally:
        ex.env.close()
    return out


# ---------------------------------------------------------------------- summary
def summarise(records: list[dict]) -> dict:
    by_pair: dict[str, list[dict]] = {}
    for r in records:
        by_pair.setdefault(r["pair"], []).append(r)

    def good(r):
        return r["outcome"] == "success" and r["answer_source"] == "planner"

    fails = [r for r in records if not good(r)]
    chains = [r["chain"] for r in records if r["chain"]]
    return {
        "episodes": len(records), "success": sum(good(r) for r in records),
        "failures_by_stage": dict(Counter(r["outcome"] for r in fails)),
        "failures_by_phase": dict(Counter(r["phase"] for r in fails)),
        "answer_sources": dict(Counter(r["answer_source"] for r in records)),
        "planner_retries": sum(r["answer_source"] == "planner" and r["answer_detail"].startswith("retried")
                               for r in records),
        "failures": fails,
        "pairs": {k: {"episodes": len(rs), "success": sum(good(r) for r in rs),
                      "failures_by_stage": dict(Counter(r["outcome"] for r in rs if not good(r))),
                      "phrases": dict(Counter(r["instruction"].split(" ")[0] for r in rs))}
                  for k, rs in sorted(by_pair.items())},
        "check": {"at_b_only": sum(c["at_stations"] == [f"STATION_{c['pair'][-1]}"] for c in chains),
                  "seen_at_b_only": sum(c["seen_at"] == [f"STATION_{c['pair'][-1]}"] for c in chains)},
        "pick_recoveries": dict(Counter(x for c in chains for x in c["pick_recoveries"])),
        "replaced": sum(bool(c["replaces"]) for c in chains),
        "let_go_retried": sum(c["let_go_retries"] > 0 for c in chains),
        "reseat_retried": sum(bool(c["reseat"].get("retries")) for c in chains),
        "place_distance_mm": _stats([c["place"].get("distance_to_goal_mm") for c in chains if c["place"]], 2),
        "swing_slip_mm": _stats([c["swing"].get("max_slip_mm") for c in chains if c["swing"]], 2),
        "plan_ms": _stats([1000 * r["plan_seconds"] for r in records], 2),
        "seconds_per_command": _stats([r["seconds"] for r in records], 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seeds", required=True, help="seed ranges lo-hi,... (12 pairs x 300)")
    parser.add_argument("--scale", type=float, default=1.0, help="fraction of the 300 commands per pair")
    parser.add_argument("--planner-url", help="a Plan Spec v2 planner (default: the rule planner served here)")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 4)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    try:
        seeds = parse_seeds(args.seeds)
    except ValueError as e:
        parser.error(str(e))
    from pickplace_abcd.stations import load_layout

    pairs = list(permutations(load_layout().names, 2))
    if len(seeds) < PER_PAIR * len(pairs):
        parser.error(f"--seeds gives {len(seeds)} seeds; the matrix needs {PER_PAIR * len(pairs)}")
    n = max(1, round(PER_PAIR * args.scale))
    plan = {(a, b): seeds[PER_PAIR * i:PER_PAIR * i + n] for i, (a, b) in enumerate(pairs)}

    url, server = (args.planner_url, None) if args.planner_url else serve_rule_planner()
    t0 = time.time()
    contract_res = contract(url)
    jobs = [(a, b, ss[k:k + CHUNK], url) for (a, b), ss in plan.items() for k in range(0, len(ss), CHUNK)]
    records: list[dict] = []
    with ProcessPoolExecutor(args.workers) as pool:
        stops_f = pool.submit(run_stops, seeds[0])
        for chunk in pool.map(run_chunk, *zip(*jobs)):
            records.extend(chunk)
        stops = stops_f.result()
    wall = time.time() - t0
    if server is not None:
        server.should_exit = True

    matrix = summarise(records)
    stops_res = {"cases": len(stops), "pass_count": sum(s["ok"] for s in stops),
                 "pass": all(s["ok"] for s in stops), "results": stops}
    tests = {"contract": contract_res["pass"], "stops": stops_res["pass"],
             "matrix": matrix["success"] == matrix["episodes"]}
    summary = {"planner": args.planner_url or "rule planner (planning.server) over local HTTP",
               "seeds": {f"{a[-1]}>{b[-1]}": [ss[0], ss[-1]] for (a, b), ss in plan.items()},
               "pass": all(tests.values()), "tests": tests, "contract": contract_res, "stops": stops_res,
               "matrix": matrix,
               "timing": {"wall_s": round(wall, 1), "workers": args.workers, "cpus": os.cpu_count(),
                          "commands": len(records), "commands_per_s": round(len(records) / wall, 3)}}

    c = contract_res
    print(f"{'PASS' if tests['contract'] else 'FAIL'}     contract  {c['pass_count']}/{c['cases']}  healthy "
          f"{c['healthy']}  {c['by_category']}  answer ms {c['answer_ms']}")
    for f in c["failures"]:
        print(f"  contract failure {f}")
    print(f"{'PASS' if tests['stops'] else 'FAIL'}     stops     {stops_res['pass_count']}/{stops_res['cases']}  "
          f"max change {max(s['max_change'] for s in stops):.2e}")
    for s in stops:
        if not s["ok"]:
            print(f"  stops failure {s}")
    for k, p in matrix["pairs"].items():
        print(f"{'PASS' if p['success'] == p['episodes'] else 'FAIL'}     matrix {k}  {p['success']}/{p['episodes']}  "
              f"failures {p['failures_by_stage'] or '-'}")
    m = matrix
    print(f"matrix    {m['success']}/{m['episodes']}  by stage {m['failures_by_stage'] or '-'}  by phase "
          f"{m['failures_by_phase'] or '-'}  sources {m['answer_sources']} (retried {m['planner_retries']})  "
          f"check {m['check']}")
    print(f"          pick recoveries {m['pick_recoveries']}  re-placed {m['replaced']}  let-go retried "
          f"{m['let_go_retried']}  re-seat retried {m['reseat_retried']}")
    print(f"          place {m['place_distance_mm']} mm  slip {m['swing_slip_mm']} mm  plan {m['plan_ms']} ms  "
          f"s/command {m['seconds_per_command']}")
    for f in m["failures"]:
        print(f"  failure {f['pair']} seed {f['seed']}: {f['outcome']} at {f['phase']}: {f['reason']}  "
              f"({f['instruction']!r}, plan from {f['answer_source']} {f['answer_detail']})")
    print(f"tests     {tests}")
    print(f"timing    {summary['timing']}")
    print(f"overall   {'PASS' if summary['pass'] else 'FAIL'}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, indent=2, default=str) + "\n")
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
