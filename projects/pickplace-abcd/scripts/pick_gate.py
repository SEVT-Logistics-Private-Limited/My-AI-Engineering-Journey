"""Phase 4 gate: turn to each station, then pick there (camera mode, release switches on).

    python scripts/pick_gate.py --json docs/data/phase4_pick.json        # the gate (seeds 51000+)
    python scripts/pick_gate.py --scale 0.1 --seed 13000                  # a quick look on tuning seeds

Each episode: the world is built with the cube in the pick station's box (the live draw, in that station's frame)
and the arm at home facing another station or the front (cycled by seed, so each start appears equally often).
``motion.turn_to`` turns joint 1 to the pick station within its limits (checked every tick), the live reset
continues (camera primed, wrist aligned, hand to its start), and the release pick runs: the learned pick with
``pick_recovery``, ``align_wrist``, the occlusion check and the ABCD narrow-hold check (``pick.ABCDPick``).

    flat     300 in a row at each of A, B, C, D (1,200): the cube at the live training yaw (rl.object_yaw_range)
    rotated  the same with the cube at any yaw in object.yaw_range (1,200)

Pass: 2,400/2,400 end with the turn inside its limits and the cube held and lifted. Every failure is reported with
its stage (turn, limit, perception, grasp) and seed. The run also measures the time per episode and the throughput
of the worker pool, to size the later 3,600-run matrices (plan, Phase 4).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

GATE_SEEDS = (50000, 65000)
TUNING_SEEDS = (10000, 50000)
OFFSETS = {"flat": 0, "rotated": 1000}
CHUNK = 50


def run_chunk(station: str, condition: str, seed: int, n: int) -> list[dict]:
    from pickplace.config import load_config, project_path
    from pickplace.pick_recovery import held_up

    from pickplace_abcd.env import FRONT, StationPickPlaceEnv
    from pickplace_abcd.equivalence import live_evaluate
    from pickplace_abcd.pick import ABCDPick, turn_and_pick

    cfg = load_config()
    if not (cfg.rl.pick_recovery and cfg.rl.align_wrist and cfg.perception.occlusion_check):
        raise RuntimeError("the release switches (pick_recovery, align_wrist, occlusion_check) must be on")
    ev = live_evaluate()
    model = ev._load_policy(cfg, str(project_path(ev.DEFAULT_MODELS["lift"])))
    env = StationPickPlaceEnv(cfg, station=station, obs_source="perception",
                              object_yaw_range=cfg.object.yaw_range if condition == "rotated" else None)
    picker = ABCDPick(env, ev.act(model), held_up(env), cfg.rl.max_episode_steps)
    starts = [FRONT, *[s for s in env.layout.names if s != station]]
    out = []
    try:
        for s in range(seed, seed + n):
            t0 = time.perf_counter()
            ep = turn_and_pick(env, picker, s, starts[s % len(starts)])
            t = ep.turn
            out.append({
                "station": station, "condition": condition, "seed": s, "turn_from": starts[s % len(starts)],
                "outcome": ep.outcome, "reason": ep.reason, "seconds": time.perf_counter() - t0, "steps": ep.steps,
                "turn_ticks": t.ticks if t else 0, "turn_deg": abs(t.target_deg - t.start_deg) if t else 0.0,
                "peak_speed_deg_s": t.peak_speed_deg_s if t else 0.0, "max_lag_deg": t.max_lag_deg if t else 0.0,
                "max_drift_deg": t.max_drift_deg if t else 0.0, "recoveries": ep.recoveries,
                "lift_m": ep.lift, "width_m": ep.width, "tilt_deg": math.degrees(ep.tilt),
            })
    finally:
        env.close()
    return out


def _stats(v, nd=3) -> dict:
    a = np.asarray(v, float)
    return {"mean": round(float(a.mean()), nd), "p95": round(float(np.percentile(a, 95)), nd),
            "max": round(float(a.max()), nd)}


def summarise(records: list[dict], wall: float, workers: int) -> dict:
    conds = {}
    for r in records:
        conds.setdefault(f"{r['station']} {r['condition']}", []).append(r)
    failures = [r for r in records if r["outcome"] != "success"]
    per_cond = {}
    for k, rs in sorted(conds.items()):
        ok = sum(r["outcome"] == "success" for r in rs)
        per_cond[k] = {"episodes": len(rs), "success": ok, "pass": ok == len(rs),
                       "failures_by_stage": dict(Counter(r["outcome"] for r in rs if r["outcome"] != "success")),
                       "recoveries": dict(Counter(x for r in rs for x in r["recoveries"])),
                       "turn_from": dict(Counter(r["turn_from"] for r in rs))}
    turned = [r for r in records if r["turn_ticks"]]
    seconds = [r["seconds"] for r in records]
    per_ep = float(np.mean(seconds))
    throughput = len(records) / wall
    return {
        "episodes": len(records), "success": len(records) - len(failures), "pass": not failures,
        "failures_by_stage": dict(Counter(r["outcome"] for r in failures)),
        "failures": failures[:50],
        "conditions": per_cond,
        "turn": {"turns": len(turned), "peak_speed_deg_s": _stats([r["peak_speed_deg_s"] for r in turned], 2),
                 "max_lag_deg": _stats([r["max_lag_deg"] for r in turned]),
                 "max_drift_deg": _stats([r["max_drift_deg"] for r in turned], 4),
                 "ticks": {"min": min(r["turn_ticks"] for r in turned), "max": max(r["turn_ticks"] for r in turned)}}
        if turned else None,
        "hold": {"width_mm": _stats([r["width_m"] * 1000 for r in records if r["outcome"] == "success"], 2),
                 "lift_mm": _stats([r["lift_m"] * 1000 for r in records if r["outcome"] == "success"], 1),
                 "tilt_deg": _stats([r["tilt_deg"] for r in records if r["outcome"] == "success"], 2)},
        "timing": {"wall_s": round(wall, 1), "workers": workers, "cpus": os.cpu_count(),
                   "seconds_per_episode": _stats(seconds, 2),
                   "episodes_per_s": round(throughput, 3),
                   "matrix_3600_h_at_this_pool": round(3600 / throughput / 3600, 2),
                   "matrix_3600_h_per_worker": round(3600 * per_ep / 3600, 2)},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scale", type=float, default=1.0, help="fraction of the 300 episodes per condition")
    parser.add_argument("--seed", type=int, default=51000, help="base seed: 51000 (gate) or 10000+ (tuning)")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 4)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    n = max(1, round(300 * args.scale))
    top = args.seed + OFFSETS["rotated"] + n
    if not any(lo <= args.seed and top <= hi for lo, hi in (GATE_SEEDS, TUNING_SEEDS)):
        parser.error("seeds must lie inside the gate range (50000-64999) or the tuning range (10000-49999)")

    from pickplace_abcd.stations import load_layout

    names = load_layout().names
    jobs = [(st, cond, args.seed + OFFSETS[cond] + k, min(CHUNK, n - k))
            for cond in OFFSETS for st in names for k in range(0, n, CHUNK)]
    t0 = time.time()
    records: list[dict] = []
    with ProcessPoolExecutor(args.workers) as pool:
        for chunk in pool.map(run_chunk, *zip(*jobs)):
            records += chunk
    summary = {"seed": args.seed, **summarise(records, time.time() - t0, args.workers)}

    for k, c in summary["conditions"].items():
        print(f"{'PASS' if c['pass'] else 'FAIL'}  {k:<18} {c['success']}/{c['episodes']}  "
              f"failures {c['failures_by_stage'] or '-'}  recoveries {c['recoveries'] or '-'}")
    t = summary["turn"]
    if t:
        print(f"turn      {t['turns']} turns, ticks {t['ticks']['min']}-{t['ticks']['max']}, peak speed "
              f"{t['peak_speed_deg_s']} deg/s, lag {t['max_lag_deg']} deg, joints 2-7 drift {t['max_drift_deg']} deg")
    print(f"hold      {summary['hold']}")
    tm = summary["timing"]
    print(f"timing    {tm['seconds_per_episode']} s/episode, {tm['episodes_per_s']} episodes/s with {tm['workers']} "
          f"workers ({tm['cpus']} CPUs), wall {tm['wall_s']} s; a 3,600-episode matrix of these: "
          f"{tm['matrix_3600_h_at_this_pool']} h at this pool, {tm['matrix_3600_h_per_worker']} h on one worker")
    for f in summary["failures"][:10]:
        print(f"  failure {f['station']} {f['condition']} seed {f['seed']} from {f['turn_from']}: "
              f"{f['outcome']}: {f['reason']}  recoveries {f['recoveries']}")
    print(f"overall   {'PASS' if summary['pass'] else 'FAIL'}  {summary['success']}/{summary['episodes']}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, indent=2) + "\n")
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
