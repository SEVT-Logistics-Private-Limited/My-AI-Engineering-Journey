"""Phase 8: release verification of the whole robot side, at one commit, on fresh seeds.

    python scripts/verify_abcd.py --rotated-seeds 79400-82999 --flat-seeds 83000-86599 \\
        --mixed-seeds 90000-92999 --json docs/data/phase8_release.json
    python scripts/verify_abcd.py ... --scale 0.02                      # a quick look (use tuning seeds)

Five tests, all gated (0 failures):

    contract  the 60 shared Plan Spec v2 cases over HTTP (as ``executor_gate.py``)                  60/60
    stops     every error answer stops the robot before any motion (as ``executor_gate.py``)          34/34
    rotated   the matrix through the executor, the block at any yaw: 12 pairs x 300                3,600/3,600
    flat      the same matrix with the block square to its box (yaw 0): 12 pairs x 300            3,600/3,600
    mixed     3,000 commands in a row as a user would give them: 300 sessions of 10 commands in one kept
              world each (the block stays where the last command put it). Each command is drawn from its
              seed: 80% a move to another station in one of the six phrasings, 20% a command the robot must
              refuse without moving (the block already there, a wrong "from X", another object, a station
              that does not exist, no single destination). Success = a move ends with the block at its
              destination (plan from the planner, no fallback); a refusal stops in the expected phase with
              the expected error code and the arm and block unmoved (max change < 1e-4)              3,000/3,000

``--tests`` runs a subset (the release run is split into parts at one commit, each well inside a 2-hour job
limit; it passes when every part passes). After a failed command its session continues from a new world (``new_session`` on the next command's seed), as
the executor's contract asks. ``mixed`` also reports the longest run of successes in seed order; it equals the
command count only when there is no failure. Exit 0 only if all five pass.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import permutations
from pathlib import Path

import numpy as np
from chain_gate import CHUNK, PER_PAIR, _stats, parse_seeds
from executor_gate import (
    PHRASES,
    _executor,
    contract,
    run_chunk,
    run_stops,
    serve_rule_planner,
    summarise,
)

SESSION = 10                  # commands per kept world
SESSIONS_PER_JOB = 5
REFUSE_SHARE = 0.2
STILL = 1e-4                  # max joint/pose change allowed on a refusal
REFUSALS = ("already there", "wrong from", "other object", "no such station", "no single destination")


def draw_command(seed: int, at: str, stations: tuple[str, ...]) -> tuple[str, dict]:
    """The command for ``seed`` with the block at ``at``: (instruction, what must happen)."""
    rng = np.random.default_rng(seed)
    others = [s for s in stations if s != at]
    if rng.random() >= REFUSE_SHARE:
        b = others[int(rng.integers(len(others)))]
        return PHRASES[int(rng.integers(len(PHRASES)))](at, b), {"kind": "move", "to": b}
    kind = REFUSALS[int(rng.integers(len(REFUSALS)))]
    x, y = (others[int(k)] for k in rng.permutation(len(others))[:2])
    text, phase, code = {
        "already there": (f"move the block to station {at[-1]}", "plan", "PLAN_NOT_POSSIBLE"),
        "wrong from": (f"move the block from {x[-1]} to {y[-1]}", "check", None),
        "other object": (f"move the {('ball', 'blue block', 'cup')[int(rng.integers(3))]} to station {x[-1]}",
                         "parse", "UNSUPPORTED_OBJECT"),
        "no such station": (f"move the block to station {'EFGH'[int(rng.integers(4))]}", "parse", "INVALID_STATION"),
        "no single destination": ((f"move the block to {x[-1]} and {y[-1]}", "move it")[int(rng.integers(2))],
                                  "parse", "INVALID_REQUEST"),
    }[kind]
    return text, {"kind": kind, "phase": phase, "error_code": code}


def pose_state(env) -> np.ndarray:
    import pybullet as p
    from pickplace.sim import ARM_JOINTS

    w = env.scene.world
    q = [p.getJointState(w.robot_id, j, physicsClientId=w.client)[0] for j in ARM_JOINTS]
    pos, orn = p.getBasePositionAndOrientation(w.object_id, physicsClientId=w.client)
    return np.r_[q, pos, orn]


def judge(rec: dict, expect: dict, at: str, change: float) -> str | None:
    """Why the command did not do what it had to (None: it did)."""
    if expect["kind"] == "move":
        if rec["outcome"] != "success":
            return f"{rec['outcome']} at {rec['phase']}: {rec['reason']}"
        if rec["answer_source"] != "planner":
            return f"plan from {rec['answer_source']} ({rec['answer_detail']})"
        if rec["found_at"] != at:
            return f"found at {rec['found_at']}, the block was at {at}"
        return None
    if rec["outcome"] != "plan" or rec["phase"] != expect["phase"]:
        return f"expected a {expect['phase']} refusal, got {rec['outcome']} at {rec['phase']}: {rec['reason']}"
    if expect["error_code"] is not None and rec["error_code"] != expect["error_code"]:
        return f"expected {expect['error_code']}, got {rec['error_code']}"
    if rec["moved"] or change >= STILL:
        return f"the robot moved on a refusal (max change {change:.2e})"
    return None


def run_sessions(sessions: list[list[int]], planner_url: str) -> list[dict]:
    from pickplace_abcd.planning.spec import STATIONS

    ex = _executor(planner_url)
    out = []
    try:
        for seeds in sessions:
            at = ex.new_session(seeds[0])
            for k, s in enumerate(seeds):
                text, expect = draw_command(s, at, STATIONS)
                before = pose_state(ex.env)
                rec = ex.command(text, s).to_dict()
                change = float(np.max(np.abs(pose_state(ex.env) - before)))
                why = judge(rec, expect, at, change)
                rec.update(session=seeds[0], index=k, at=at, expect=expect, max_change=change, ok=why is None,
                           why=why, chain=None if rec["chain"] is None else {
                               key: rec["chain"][key] for key in ("place", "swing", "pick_recoveries")})
                out.append(rec)
                if why is not None:                # a failed command: the rest of the session in a new world
                    if k + 1 < len(seeds):
                        at = ex.new_session(seeds[k + 1])
                elif expect["kind"] == "move":
                    at = expect["to"]
    finally:
        ex.env.close()
        ex.planner.close()
    return out


def summarise_mixed(records: list[dict]) -> dict:
    records = sorted(records, key=lambda r: r["seed"])
    best = run = 0
    for r in records:
        run = run + 1 if r["ok"] else 0
        best = max(best, run)
    kinds = Counter(r["expect"]["kind"] for r in records)
    fails = [r for r in records if not r["ok"]]
    moves = [r for r in records if r["expect"]["kind"] == "move" and r["chain"]]
    return {"commands": len(records), "success": len(records) - len(fails), "longest_run": best,
            "by_kind": {k: f"{sum(r['ok'] for r in records if r['expect']['kind'] == k)}/{n}"
                        for k, n in sorted(kinds.items())},
            "failures_by_stage": dict(Counter(r["outcome"] for r in fails)),
            "failures_by_phase": dict(Counter(r["phase"] for r in fails)),
            "answer_sources": dict(Counter(r["answer_source"] for r in records if r["answer_source"])),
            "refusal_max_change": max((r["max_change"] for r in records if r["expect"]["kind"] != "move"),
                                      default=0.0),
            "place_distance_mm": _stats([r["chain"]["place"].get("distance_to_goal_mm") for r in moves], 2),
            "plan_ms": _stats([1000 * r["plan_seconds"] for r in records if r["answer_source"]], 2),
            "seconds_per_move": _stats([r["seconds"] for r in moves], 2),
            "failures": [{k: r[k] for k in ("seed", "session", "index", "instruction", "at", "expect", "outcome",
                                             "phase", "why")} for r in fails]}


TESTS = ("contract", "stops", "rotated", "flat", "mixed")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rotated-seeds", help="12 x 300 seeds, the block at any yaw")
    parser.add_argument("--flat-seeds", help="12 x 300 seeds, the block at yaw 0")
    parser.add_argument("--mixed-seeds", help="3,000 seeds (300 sessions x 10 commands); stops use the first")
    parser.add_argument("--tests", default=",".join(TESTS),
                        help="the tests to run, comma-separated (default: all five). The release run may be split "
                             "into parts at one commit; it passes when every part passes")
    parser.add_argument("--scale", type=float, default=1.0, help="fraction of every test's runs (a quick look)")
    parser.add_argument("--planner-url", help="a Plan Spec v2 planner (default: the rule planner served here)")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 4)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    run = [t.strip() for t in args.tests.split(",") if t.strip()]
    if not run or set(run) - set(TESTS):
        parser.error(f"--tests takes some of {', '.join(TESTS)}")
    need = {"rotated": "rotated_seeds", "flat": "flat_seeds", "mixed": "mixed_seeds", "stops": "mixed_seeds"}
    seeds: dict[str, list[int]] = {}
    try:
        for t in run:
            if t in need:
                spec = getattr(args, need[t])
                if not spec:
                    parser.error(f"--tests {t} needs --{need[t].replace('_', '-')}")
                seeds[need[t]] = parse_seeds(spec, allow_mixed=need[t] == "mixed_seeds")
    except ValueError as e:
        parser.error(str(e))
    given = [set(v) for v in seeds.values()]
    if any(a & b for k, a in enumerate(given) for b in given[k + 1:]):
        parser.error("the seed sets must not overlap")
    from pickplace_abcd.stations import load_layout

    pairs = list(permutations(load_layout().names, 2))
    n = max(1, round(PER_PAIR * args.scale))
    matrices = {}
    for name in ("rotated", "flat"):
        if name in run:
            ss = seeds[f"{name}_seeds"]
            if len(ss) < PER_PAIR * len(pairs):
                parser.error(f"--{name}-seeds gives {len(ss)} seeds; the matrix needs {PER_PAIR * len(pairs)}")
            matrices[name] = {(a, b): ss[PER_PAIR * i:PER_PAIR * i + n] for i, (a, b) in enumerate(pairs)}
    sessions: list[list[int]] = []
    if "mixed" in run:
        mixed = seeds["mixed_seeds"]
        if len(mixed) < 300 * SESSION:
            parser.error(f"--mixed-seeds gives {len(mixed)} seeds; 3,000 are needed")
        sessions = [mixed[SESSION * i:SESSION * (i + 1)] for i in range(max(1, round(300 * args.scale)))]

    url, server = (args.planner_url, None) if args.planner_url else serve_rule_planner()
    t0 = time.time()
    contract_res = contract(url) if "contract" in run else None
    matrix_jobs = [(a, b, ss[k:k + CHUNK], url, name == "rotated", name) for name, plan in matrices.items()
                   for (a, b), ss in plan.items() for k in range(0, len(ss), CHUNK)]
    records: dict[str, list[dict]] = {name: [] for name in matrices}
    mixed_records: list[dict] = []
    stops: list[dict] = []
    with ProcessPoolExecutor(args.workers) as pool:
        stops_f = pool.submit(run_stops, seeds["mixed_seeds"][0]) if "stops" in run else None
        mixed_fs = [pool.submit(run_sessions, sessions[k:k + SESSIONS_PER_JOB], url)
                    for k in range(0, len(sessions), SESSIONS_PER_JOB)]
        matrix_fs = [(job[-1], pool.submit(run_chunk, *job[:-1])) for job in matrix_jobs]
        for name, f in matrix_fs:
            records[name].extend(f.result())
        for f in mixed_fs:
            mixed_records.extend(f.result())
        if stops_f is not None:
            stops = stops_f.result()
    wall = time.time() - t0
    if server is not None:
        server.should_exit = True

    results = {name: summarise(rs) for name, rs in records.items()}
    mixed_res = summarise_mixed(mixed_records) if "mixed" in run else None
    stops_res = {"cases": len(stops), "pass_count": sum(s["ok"] for s in stops),
                 "pass": all(s["ok"] for s in stops), "results": stops} if "stops" in run else None
    tests = {}
    if contract_res is not None:
        tests["contract"] = contract_res["pass"]
    if stops_res is not None:
        tests["stops"] = stops_res["pass"]
    tests |= {name: r["success"] == r["episodes"] for name, r in results.items()}
    if mixed_res is not None:
        tests["mixed"] = mixed_res["success"] == mixed_res["commands"]
    all_cmds = sum(len(rs) for rs in records.values()) + len(mixed_records)
    summary = {"planner": args.planner_url or "rule planner (planning.server) over local HTTP",
               "seeds": {"rotated": args.rotated_seeds, "flat": args.flat_seeds, "mixed": args.mixed_seeds,
                         "scale": args.scale},
               "tests_run": run, "pass": all(tests.values()), "tests": tests, "contract": contract_res,
               "stops": stops_res, **results, "mixed": mixed_res,
               "timing": {"wall_s": round(wall, 1), "workers": args.workers, "cpus": os.cpu_count(),
                          "commands": all_cmds, "commands_per_s": round(all_cmds / wall, 3) if all_cmds else None}}

    if contract_res is not None:
        c = contract_res
        print(f"{'PASS' if tests['contract'] else 'FAIL'}     contract  {c['pass_count']}/{c['cases']}  healthy "
              f"{c['healthy']}  answer ms {c['answer_ms']}")
    if stops_res is not None:
        print(f"{'PASS' if tests['stops'] else 'FAIL'}     stops     {stops_res['pass_count']}/"
              f"{stops_res['cases']}  max change {max(s['max_change'] for s in stops):.2e}")
    for name, m in results.items():
        print(f"{'PASS' if tests[name] else 'FAIL'}     {name:<9} {m['success']}/{m['episodes']}  by stage "
              f"{m['failures_by_stage'] or '-'}  sources {m['answer_sources']} (retried {m['planner_retries']})  "
              f"check {m['check']}  place {m['place_distance_mm']} mm  slip {m['swing_slip_mm']} mm")
        for f in m["failures"]:
            print(f"  failure {f['pair']} seed {f['seed']}: {f['outcome']} at {f['phase']}: {f['reason']}")
    if mixed_res is not None:
        m = mixed_res
        print(f"{'PASS' if tests['mixed'] else 'FAIL'}     mixed     {m['success']}/{m['commands']}  longest run "
              f"{m['longest_run']}  by kind {m['by_kind']}  sources {m['answer_sources']}  refusal max change "
              f"{m['refusal_max_change']:.2e}  place {m['place_distance_mm']} mm")
        for f in m["failures"]:
            print(f"  failure seed {f['seed']} ({f['instruction']!r}, block at {f['at']}): {f['why']}")
    print(f"timing    {summary['timing']}")
    print(f"overall   {'PASS' if summary['pass'] else 'FAIL'}  ({', '.join(run)})")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, indent=2, default=str) + "\n")
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
