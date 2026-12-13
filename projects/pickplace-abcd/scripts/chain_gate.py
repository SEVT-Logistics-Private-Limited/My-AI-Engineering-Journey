"""Phase 6 gate: the full chain, pick at a, carry to b, place in b's drop zone (camera mode, release switches on).

    python scripts/chain_gate.py --seeds 20000-27199 --scale 0.1        # a quick look on tuning seeds
    python scripts/chain_gate.py --seeds <gate ranges> --learned --json docs/data/phase6_chain.json

Each episode is ``chain.ABCDChain``: the release pick at a, the transport re-seat, the swing to b, the place in
b's zone, then the final check (the block at b and nowhere else, and the robot's four-camera search agrees).

    flat      all 12 pairs x 300 (3,600), the live spawn draw, the planned place (release)
    rotated   all 12 pairs x 300 (3,600), the block's yaw drawn from object.yaw_range, the planned place
    learned   (--learned; measured, not gated) the place skill and its supervisor from the hand-over, at the
              ``learned_stations`` only (D5b): the 6 pairs that end there, on the flat test's seeds for those
              pairs, so the two places are compared on the same holds

``--seeds`` lists ranges ("lo-hi", inclusive, comma-separated); they are read in order, 300 at a time: the flat
test's 12 pairs, then the rotated test's. Every seed is distinct and lies in one seed range (tuning or gate).
Exit 0 only if both gated tests pass: every episode a success.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import permutations
from pathlib import Path

import numpy as np

GATE_SEEDS = (50000, 90000)
TUNING_SEEDS = (10000, 50000)
MIXED_SEEDS = (90000, 1_000_000)     # the final mixed run (Phase 8) only
PER_PAIR = 300
CHUNK = 50


def parse_seeds(spec: str, allow_mixed: bool = False) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        lo, _, hi = part.strip().partition("-")
        lo, hi = int(lo), int(hi or lo)
        if hi < lo:
            raise ValueError(f"empty seed range {part!r}")
        out.extend(range(lo, hi + 1))
    if len(set(out)) != len(out):
        raise ValueError("--seeds repeats a seed")
    for lo, hi in (TUNING_SEEDS, GATE_SEEDS, *([MIXED_SEEDS] if allow_mixed else [])):
        inside = [lo <= s < hi for s in out]
        if all(inside):
            return out
        if any(inside):
            break
    raise ValueError("every seed must lie in one range: tuning 10000-49999 or gate 50000-89999"
                     + (" or mixed 90000+" if allow_mixed else ""))


def run_chunk(a: str, b: str, seeds: list[int], rotated: bool, place: str) -> list[dict]:
    from pickplace.config import load_config, project_path

    from pickplace_abcd.chain import ABCDChain
    from pickplace_abcd.env import StationPickPlaceEnv
    from pickplace_abcd.equivalence import live_evaluate

    cfg = load_config()
    if not (cfg.rl.pick_recovery and cfg.rl.align_wrist and cfg.perception.occlusion_check):
        raise RuntimeError("the release switches (pick_recovery, align_wrist, occlusion_check) must be on")
    ev = live_evaluate()
    lift = ev._load_policy(cfg, str(project_path(ev.DEFAULT_MODELS["lift"])))
    skill = ev._load_policy(cfg, str(project_path(ev.DEFAULT_MODELS["place_skill"]))) if place == "learned" else None
    env = StationPickPlaceEnv(cfg, station=a, obs_source="perception",
                              object_yaw_range=cfg.object.yaw_range if rotated else None)
    chain = ABCDChain(env, lift, skill)
    out = []
    try:
        for s in seeds:
            rec = dataclasses.asdict(chain.run(a, b, s, place))
            rec["rotated"] = rotated
            out.append(rec)
    finally:
        env.close()
    return out


def _stats(v, nd=3) -> dict:
    a = np.asarray([x for x in v if x is not None], float)
    return {"mean": round(float(a.mean()), nd), "p95": round(float(np.percentile(a, 95)), nd),
            "max": round(float(a.max()), nd)} if a.size else {}


def summarise(records: list[dict]) -> dict:
    by_pair: dict[str, list[dict]] = {}
    for r in records:
        by_pair.setdefault(r["pair"], []).append(r)
    ok = [r for r in records if r["outcome"] == "success"]
    fails = [r for r in records if r["outcome"] != "success"]
    pairs = {k: {"episodes": len(rs), "success": sum(r["outcome"] == "success" for r in rs),
                 "failures_by_stage": dict(Counter(r["outcome"] for r in rs if r["outcome"] != "success")),
                 "pick_recoveries": dict(Counter(x for r in rs for x in r["pick_recoveries"])),
                 "replaces": dict(Counter(x for r in rs for x in r["replaces"]))}
             for k, rs in sorted(by_pair.items())}
    return {
        "episodes": len(records), "success": len(ok),
        "failures_by_stage": dict(Counter(r["outcome"] for r in fails)),
        "failures_by_phase": dict(Counter(r["phase"] for r in fails)),
        "failures": fails,
        "pairs": pairs,
        "check": {"at_b_only": sum(len(r["at_stations"]) == 1 and r["pair"][-1] == r["at_stations"][0][-1]
                                   for r in records),
                  "seen_at_b_only": sum(len(r["seen_at"]) == 1 and r["pair"][-1] == r["seen_at"][0][-1]
                                        for r in records)},
        "replaced": sum(bool(r["replaces"]) for r in records),
        "let_go_retried": sum(r["let_go_retries"] > 0 for r in records),
        "let_go_retries": dict(Counter(r["let_go_retries"] for r in records if r["let_go_retries"])),
        "reseat_retried": sum(bool(r["reseat"].get("retries")) for r in records),
        "place": {"distance_to_goal_mm": _stats([r["place"].get("distance_to_goal_mm") for r in ok], 2),
                  "tilt_deg": _stats([r["place"].get("tilt_deg") for r in ok], 3),
                  "camera_goal_error_mm": _stats([r["place"].get("camera_goal_error_mm") for r in ok], 2)},
        "swing_slip_mm": _stats([r["swing"].get("max_slip_mm") for r in ok], 2),
        "seconds_per_episode": _stats([r["seconds"] for r in records], 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seeds", required=True, help="seed ranges lo-hi,lo-hi,... (flat pairs, then rotated)")
    parser.add_argument("--scale", type=float, default=1.0, help="fraction of the 300 episodes per pair")
    parser.add_argument("--learned", action="store_true", help="also measure the learned place (not gated)")
    parser.add_argument("--only", choices=("flat", "rotated"), help="run one gated test only (tuning)")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 4)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    try:
        seeds = parse_seeds(args.seeds)
    except ValueError as e:
        parser.error(str(e))
    n = max(1, round(PER_PAIR * args.scale))

    from pickplace_abcd.stations import load_layout

    layout = load_layout()
    all_pairs = list(permutations(layout.names, 2))
    tests = [t for t in ("flat", "rotated") if args.only in (None, t)]
    need = PER_PAIR * len(all_pairs) * len(tests)
    if len(seeds) < need:
        parser.error(f"--seeds gives {len(seeds)} seeds; the tests need {need} (300 per pair, even when scaled)")
    plan: dict[tuple[str, str, str], list[int]] = {}
    for t_i, t in enumerate(tests):
        for p_i, (a, b) in enumerate(all_pairs):
            k = PER_PAIR * (t_i * len(all_pairs) + p_i)
            plan[(t, a, b)] = seeds[k:k + n]
    if args.learned:
        for a, b in all_pairs:
            if b in layout.learned_stations:
                plan[("learned", a, b)] = plan[("flat", a, b)] if "flat" in tests else seeds[:0]

    jobs = [(a, b, ss[k:k + CHUNK], t == "rotated", "learned" if t == "learned" else "planned", t)
            for (t, a, b), ss in plan.items() for k in range(0, len(ss), CHUNK)]
    t0 = time.time()
    recs: dict[str, list[dict]] = {t: [] for t in {j[5] for j in jobs}}
    with ProcessPoolExecutor(args.workers) as pool:
        for job, chunk in zip(jobs, pool.map(run_chunk, *zip(*[j[:5] for j in jobs]))):
            recs[job[5]].extend(chunk)
    wall = time.time() - t0

    results = {t: summarise(rs) for t, rs in recs.items()}
    gated = {t: results[t]["success"] == results[t]["episodes"] for t in tests}
    summary = {"seeds": {f"{t}:{a[-1]}>{b[-1]}": [ss[0], ss[-1]] if ss else [] for (t, a, b), ss in plan.items()},
               "pass": all(gated.values()), "tests": gated, **results,
               "timing": {"wall_s": round(wall, 1), "workers": args.workers, "cpus": os.cpu_count(),
                          "episodes": sum(len(r) for r in recs.values()),
                          "episodes_per_s": round(sum(len(r) for r in recs.values()) / wall, 3)}}

    for t, s in results.items():
        tag = "measured" if t == "learned" else ("PASS" if gated[t] else "FAIL")
        for k, c in s["pairs"].items():
            print(f"{tag:<8} {t:<7} {k}  {c['success']}/{c['episodes']}  failures {c['failures_by_stage'] or '-'}  "
                  f"pick recoveries {c['pick_recoveries'] or '-'}  re-places {c['replaces'] or '-'}")
        print(f"{t:<7} {s['success']}/{s['episodes']}  by stage {s['failures_by_stage'] or '-'}  by phase "
              f"{s['failures_by_phase'] or '-'}  check {s['check']}  re-placed {s['replaced']}  let-go retried {s['let_go_retried']}  re-seat retried "
              f"{s['reseat_retried']}")
        print(f"        place {s['place']}  slip {s['swing_slip_mm']} mm  s/episode {s['seconds_per_episode']}")
        for f in s["failures"]:
            print(f"  failure {t} {f['pair']} seed {f['seed']}: {f['outcome']}: {f['reason']} ({f['phase']})  "
                  f"place {f['place'] or '-'}  at {f['at_stations']} seen {f['seen_at']}")
    print(f"tests     {gated}")
    print(f"timing    {summary['timing']}")
    print(f"overall   {'PASS' if summary['pass'] else 'FAIL'}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, indent=2) + "\n")
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
