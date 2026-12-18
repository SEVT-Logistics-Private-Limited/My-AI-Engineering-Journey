"""Phase 10 demo gate: the web demo's own code path (``web.sim.DemoSim``: numpy policy runtime, the planner service
reading the sentences, the block kept between commands), 300 commands in a row with 0 failures required.

    python scripts/demo_gate.py --planner-url http://127.0.0.1:8100 --seeds 88544-88843 --json docs/data/phase10_demo_gate.json

Four chains, one per worker, each starting with its block at A, B, C or D and running 75 commands in a row, as visitors
would: 63 moves (each to a station drawn from the others, a held-out sentence for that pair from ``planning.wordings``)
and 12 refusals (two per category, where the block is), interleaved. One gate seed per command; the chain's new world
uses its first. Pass:

    move     the plan came from the planner (no fallback), the command succeeded, the block ends in b's box only and
             the robot's search sees it at b only
    refusal  the planner's answer is the expected v2 error code, nothing moved, the block did not move (< 1 mm)

Exit 0 only if all 300 pass. Failures are listed by stage (plan / perception / grasp / place, ...).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

CHAINS = 4
PER_CHAIN = 75
REFUSALS_PER_CHAIN = 12
KEY = "phase10-demo-gate"


def plan_chain(chain: int, first_seed: int, moves_by_pair: dict, refusals_by: dict) -> list[dict]:
    """The chain's commands: where the block will be before each, the sentence and what must happen."""
    from pickplace_abcd.planning.spec import STATIONS

    rng = random.Random(f"{KEY}/{chain}")
    kinds = ["move"] * (PER_CHAIN - REFUSALS_PER_CHAIN) + ["refusal"] * REFUSALS_PER_CHAIN
    rng.shuffle(kinds)
    at, items, k_ref = STATIONS[chain], [], 0
    for i, kind in enumerate(kinds):
        if kind == "move":
            b = rng.choice([s for s in STATIONS if s != at])
            sent = moves_by_pair[(at, b)].pop()
            items.append({"seed": first_seed + i, "start": at, "text": sent.instruction, "category": "move",
                          "expect": b, "naming": sent.naming})
            at = b
        else:
            cats = ("wrong_from", "already_there", "two_destinations", "no_destination", "unknown_station",
                    "other_object")
            cat = next(c for j in range(6) if refusals_by[(c := cats[(k_ref + j) % 6], at)])
            k_ref += 1
            sent = refusals_by[(cat, at)].pop()
            items.append({"seed": first_seed + i, "start": at, "text": sent.instruction, "category": cat,
                          "expect": sent.expect, "naming": sent.naming})
    return items


def run_chain(items: list[dict], planner_url: str) -> list[dict]:
    import numpy as np

    from pickplace_abcd.web.sim import DemoSim

    sim = DemoSim(lambda kind, payload: None, planner_url=planner_url, pace=False, policy="numpy")
    out = []
    try:
        sim.new_block(items[0]["start"], seed=items[0]["seed"])
        for it in items:
            if sim.block_at != it["start"]:
                raise RuntimeError(f"chain out of step: block at {sim.block_at}, expected {it['start']}")
            before = np.array(sim.poses()["cube_pose"][:3])
            t0 = time.perf_counter()
            r = sim.run(it["text"], seed=it["seed"])
            r["wall_s"] = round(time.perf_counter() - t0, 3)
            r["block_shift_mm"] = round(float(np.linalg.norm(np.array(sim.poses()["cube_pose"][:3]) - before)) * 1000, 3)
            r.update(start=it["start"], expect=it["expect"], category=it["category"], naming=it["naming"])
            r["ok"] = good(r)
            out.append(r)
            if not r["ok"]:
                break                     # the zero-failure bar: a failure stops the chain (root cause first)
    finally:
        sim.close()
    return out


def good(r: dict) -> bool:
    if r["answer_source"] != "planner":
        return False
    if r["category"] == "move":
        b = r["expect"]
        return (r["outcome"] == "success" and r["destination"] == b and r["at_stations"] == [b]
                and r["seen_at"] == [b])
    return r["refused"] and not r["moved"] and r["error_code"] == r["expect"] and r["block_shift_mm"] < 1.0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--planner-url", required=True, help="the Plan Spec v2.1 planner service the demo uses")
    ap.add_argument("--seeds", required=True, help="first-last gate seeds (300)")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--trial", type=int, help="a trial run: only the first N commands of each chain (tuning seeds only)")
    args = ap.parse_args()
    first, last = (int(x) for x in args.seeds.split("-"))
    if last - first + 1 != CHAINS * PER_CHAIN:
        ap.error(f"--seeds must span {CHAINS * PER_CHAIN} seeds")
    if args.trial and not 10000 <= first <= last <= 49999:
        ap.error("--trial runs on tuning seeds (10000-49999) only")

    from pickplace_abcd.planning import wordings
    from pickplace_abcd.planning.client import PlannerClient

    with PlannerClient(args.planner_url) as pc:
        if not pc.healthy():
            print(f"FAIL: {args.planner_url} is not a healthy v2 planner")
            return 1
    by_pair: dict = {}
    for s in wordings.moves(KEY):
        by_pair.setdefault((s.start, s.expect), []).append(s)
    by_ref: dict = {}
    for s in wordings.refusals(KEY):
        by_ref.setdefault((s.category, s.start), []).append(s)
    chains = [plan_chain(c, first + c * PER_CHAIN, by_pair, by_ref)[:args.trial or PER_CHAIN] for c in range(CHAINS)]
    t0 = time.perf_counter()
    with ProcessPoolExecutor(CHAINS) as pool:
        results = list(pool.map(run_chain, chains, [args.planner_url] * CHAINS))
    wall = time.perf_counter() - t0
    records = [r for chain in results for r in chain]
    ran, passed = len(records), sum(r["ok"] for r in records)
    moves = [r for r in records if r["category"] == "move"]
    refusals = [r for r in records if r["category"] != "move"]
    fails = [r for r in records if not r["ok"]]
    by_stage = Counter((r["stage"] or "check") for r in fails)
    verdict = ran == sum(map(len, chains)) and passed == ran and not args.trial
    summary = {
        "pass": verdict, "seeds": args.seeds, "key": KEY, "planner_url": args.planner_url, "policy_runtime": "numpy",
        "commands": ran, "passed": passed,
        "moves": {"ran": len(moves), "passed": sum(r["ok"] for r in moves),
                  "pairs": dict(Counter(f"{r['start'][-1]}>{r['expect'][-1]}" for r in moves)),
                  "robot_seconds_mean": round(sum(r["robot_seconds"] for r in moves) / max(len(moves), 1), 2)},
        "refusals": {"ran": len(refusals), "passed": sum(r["ok"] for r in refusals),
                     "categories": dict(Counter(r["category"] for r in refusals))},
        "failures_by_stage": dict(by_stage), "fallbacks": sum(r["answer_source"] != "planner" for r in records),
        "wall_s": round(wall, 1), "failures": fails,
    }
    label = "TRIAL" if args.trial else "PASS" if verdict else "FAIL"
    print(f"{label}  {passed}/{ran} commands ({CHAINS} chains x {args.trial or PER_CHAIN}); "
          f"moves {summary['moves']['passed']}/{len(moves)}, refusals {summary['refusals']['passed']}/{len(refusals)}; "
          f"failures by stage {dict(by_stage) or 'none'}; fallbacks {summary['fallbacks']}; {wall:.0f} s")
    for r in fails:
        print(f"  FAIL seed {r['seed']} {r['category']} {r['text']!r}: {r['outcome']} {r['stage']} {r['reason']}")
    if args.json:
        summary["records"] = [{k: r[k] for k in ("seed", "start", "text", "category", "expect", "outcome", "stage",
                                                 "answer_source", "error_code", "destination", "robot_seconds", "ok")}
                              for r in records]
        args.json.write_text(json.dumps(summary, indent=1, default=str) + "\n")
    return 0 if verdict else 1


if __name__ == "__main__":
    sys.exit(main())
