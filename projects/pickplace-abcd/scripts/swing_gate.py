"""Phase 5 gate: swing the held block between stations (camera mode, release switches on).

    python scripts/swing_gate.py --json docs/data/phase5_swing.json              # the gate (seeds 53000+, 63000+)
    python scripts/swing_gate.py --scale 0.05 --blocks 15000,17000                 # a quick look on tuning seeds

Each episode: the cube spawns at station a (the live draw, in a's frame), the release pick lifts it (``ABCDPick``:
learned pick + pick_recovery + align_wrist + occlusion check + narrow-hold check), the transport grasp re-seats it
(``reseat``: set down, look, scripted pick: a centred hold, F9), and ``motion.swing`` carries it to station b:
up to the carry height, across to above a's drop-zone centre, joint 1 only to b, down to the hand-over height,
settle, rebase to b's frame.

    swing     all 12 pairs x 300 (3,600): 0 drops, 0 limit stops, every check inside its limit
    margin    B -> C and C -> B (the longest swings, 260 deg) x 300 at 1.5 x the nominal rotation speed (and 1.5 x
              its limits): 0 drops. The same seeds as those pairs in the swing test, so the holds are the same.
    rebase    after every swing, the env's positions in b's frame vs ground truth: pick spot, goal and hand
              < 1 mm; the held block's estimate moves with it (its error changes by less than the slip + 1 mm)
    hand-over the hand at the end of every swing inside the place skill's trained "above the goal" start

Each pair has its own 300 seeds: the first six pairs from the first block, the other six from the second. A pick
that fails is a failure too (label grasp or perception): the swing test needs a held block. Exit 0 only if every
test passes.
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

GATE_SEEDS = (50000, 65000)
TUNING_SEEDS = (10000, 50000)
CHUNK = 50
REBASE_TOL = 1e-3
MARGIN_FACTOR = 1.5
MARGIN_PAIRS = (("STATION_B", "STATION_C"), ("STATION_C", "STATION_B"))


def pairs(names: list[str]) -> list[tuple[str, str]]:
    return list(permutations(names, 2))


def run_chunk(a: str, b: str, seed: int, n: int, speed_factor: float) -> list[dict]:
    from pickplace.config import load_config, project_path
    from pickplace.pick_recovery import held_up

    from pickplace_abcd.env import StationPickPlaceEnv
    from pickplace_abcd.equivalence import live_evaluate
    from pickplace_abcd.failures import Stage
    from pickplace_abcd.frames import to_station, to_world
    from pickplace_abcd.motion import swing
    from pickplace_abcd.pick import LOST_SIGHT, ABCDPick
    from pickplace_abcd.reseat import reseat

    cfg = load_config()
    if not (cfg.rl.pick_recovery and cfg.rl.align_wrist and cfg.perception.occlusion_check):
        raise RuntimeError("the release switches (pick_recovery, align_wrist, occlusion_check) must be on")
    ev = live_evaluate()
    model = ev._load_policy(cfg, str(project_path(ev.DEFAULT_MODELS["lift"])))
    env = StationPickPlaceEnv(cfg, station=a, obs_source="perception")
    picker = ABCDPick(env, ev.act(model), held_up(env), cfg.rl.max_episode_steps)
    lay, world = env.layout, env.scene.world
    out = []
    try:
        for s in range(seed, seed + n):
            t0 = time.perf_counter()
            env.set_station(a)
            obs, info = env.reset(seed=s)
            rec = {"pair": f"{a[-1]}>{b[-1]}", "seed": s, "speed_factor": speed_factor}
            run = picker.run(obs, info)
            rec["recoveries"] = list(run.recoveries) + list(picker.tips)       # tips: F8 push-overs
            if run.gave_up or not picker.done(run.info):
                reason = run.gave_up or "not held up"
                rec.update(outcome=str(Stage.PERCEPTION if reason == LOST_SIGHT else Stage.GRASP), reason=reason,
                           seconds=time.perf_counter() - t0)
                out.append(rec)
                continue
            rs = reseat(env)
            rec["reseat"] = {"retries": rs.retries, "tips": rs.tips, "width_mm": 1000 * rs.width}
            if not rs.ok:
                rec.update(outcome=str(rs.stage), reason=rs.reason, phase="reseat", seconds=time.perf_counter() - t0)
                out.append(rec)
                continue
            # Ground truth before the swing, in the world: what the rebased env must agree with.
            ta = env.theta
            pick_w = to_world(np.r_[env._pick_xy, 0.0], ta)
            goal_w = to_world(env._goal, ta)
            est_err0 = env.object_estimate - env.scene.object_state().position          # station a's frame
            r = swing(env, b, lay.swing, lay.limits.joint1_limit_deg, lay.limits.margin_deg, speed_factor)
            rec.update(outcome="success" if r.ok else str(r.stage), reason=r.reason, phase=r.phase,
                       rotate_deg=r.rotate_deg, ticks=r.ticks, peak_speed_deg_s=r.peak_speed_deg_s,
                       peak_acc_deg_s2=r.peak_acc_deg_s2, max_lag_deg=r.max_lag_deg, max_drift_deg=r.max_drift_deg,
                       max_slip_mm=r.max_slip_m * 1000, handover_hand=r.handover_hand, contacts=r.contacts[:3])
            if r.ok:
                tb = env.theta
                hand_truth = to_station(_ee_world(world), tb)
                est_err1 = env.object_estimate - env.scene.object_state().position         # station b's frame
                rec["rebase_mm"] = {
                    "pick_xy": 1000 * float(np.linalg.norm(env._pick_xy - to_station(pick_w, tb)[:2])),
                    "goal": 1000 * float(np.linalg.norm(env._goal - to_station(goal_w, tb))),
                    "hand": 1000 * float(np.linalg.norm(env.controller.ee_position() - hand_truth)),
                    "target": 1000 * float(np.linalg.norm(env._target - hand_truth)),
                    "estimate_change": 1000 * float(np.linalg.norm(est_err1 - est_err0)),
                }
                rec["estimate_error_mm"] = (1000 * float(np.linalg.norm(est_err0)),
                                            1000 * float(np.linalg.norm(est_err1)))
                rec["still_held"] = bool(world.is_grasped())
            rec["seconds"] = time.perf_counter() - t0
            out.append(rec)
    finally:
        env.close()
    return out


def _ee_world(scene) -> np.ndarray:
    import pybullet as p
    from pickplace.sim import EE_LINK

    return np.array(p.getLinkState(scene.robot_id, EE_LINK, computeForwardKinematics=True,
                                   physicsClientId=scene.client)[4])


def rebase_ok(r: dict) -> bool:
    m = r.get("rebase_mm")
    return m is not None and max(m["pick_xy"], m["goal"], m["hand"], m["target"]) < REBASE_TOL * 1000 \
        and m["estimate_change"] < r["max_slip_mm"] + REBASE_TOL * 1000


def handover_ok(r: dict, layout) -> bool:
    """The hand at the end of the swing inside the place skill's trained "above the goal" start (checked again
    here, independently of ``swing``'s own start-check)."""
    h, sw = r.get("handover_hand"), layout.swing
    if h is None:
        return False
    c = np.asarray(layout.frame.drop_center, float)
    lo, hi = sw.handover_hand_z
    return bool(np.all(np.abs(np.asarray(h[:2]) - c) <= sw.handover_xy_tolerance) and lo <= h[2] <= hi)


def _stats(v, nd=3) -> dict:
    a = np.asarray(v, float)
    return {"mean": round(float(a.mean()), nd), "p95": round(float(np.percentile(a, 95)), nd),
            "max": round(float(a.max()), nd)} if a.size else {}


def summarise_test(records: list[dict], layout) -> dict:
    by_pair: dict[str, list[dict]] = {}
    for r in records:
        by_pair.setdefault(r["pair"], []).append(r)
    ok = [r for r in records if r["outcome"] == "success"]
    per_pair = {}
    for k, rs in sorted(by_pair.items()):
        good = sum(r["outcome"] == "success" for r in rs)
        per_pair[k] = {"episodes": len(rs), "success": good,
                       "failures_by_stage": dict(Counter(r["outcome"] for r in rs if r["outcome"] != "success")),
                       "pick_recoveries": dict(Counter(x for r in rs for x in r["recoveries"])),
                       "reseat_retries": dict(Counter(x for r in rs for x in r.get("reseat", {}).get("retries", []))),
                       "rotate_deg": rs[0].get("rotate_deg")}
    rebased = [r for r in ok if "rebase_mm" in r]
    return {
        "episodes": len(records), "success": len(ok),
        "drops": sum(r["outcome"] == "transit" and r["reason"].startswith("dropped") for r in records),
        "limit_stops": sum(r["outcome"] == "limit" for r in records),
        "failures_by_stage": dict(Counter(r["outcome"] for r in records if r["outcome"] != "success")),
        "failures": [r for r in records if r["outcome"] != "success"],
        "rebase_pass": sum(rebase_ok(r) for r in ok), "handover_pass": sum(handover_ok(r, layout) for r in ok),
        "rebase_failures": [r for r in ok if not rebase_ok(r)],
        "handover_failures": [r for r in ok if not handover_ok(r, layout)],
        "still_held": sum(bool(r.get("still_held")) for r in ok),
        "pairs": per_pair,
        "rotation": {"peak_speed_deg_s": _stats([r["peak_speed_deg_s"] for r in ok], 2),
                     "peak_acc_deg_s2": _stats([r["peak_acc_deg_s2"] for r in ok], 1),
                     "max_lag_deg": _stats([r["max_lag_deg"] for r in ok]),
                     "max_drift_deg": _stats([r["max_drift_deg"] for r in ok], 4)},
        "slip_mm": _stats([r["max_slip_mm"] for r in ok], 2),
        "rebase_mm": {k: _stats([r["rebase_mm"][k] for r in rebased], 6)
                      for k in ("pick_xy", "goal", "hand", "target", "estimate_change")} if rebased else None,
        "estimate_error_mm": {"before": _stats([r["estimate_error_mm"][0] for r in rebased], 2),
                              "after": _stats([r["estimate_error_mm"][1] for r in rebased], 2)} if rebased else None,
        "handover_hand_z_m": _stats([r["handover_hand"][2] for r in ok if r.get("handover_hand")], 4),
        "seconds_per_episode": _stats([r["seconds"] for r in records], 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scale", type=float, default=1.0, help="fraction of the 300 episodes per pair")
    parser.add_argument("--blocks", default="53000,63000",
                        help="two base seeds: pairs 1-6 use the first, 7-12 the second (each 6 x 300 seeds)")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 4)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    n = max(1, round(300 * args.scale))
    blocks = [int(b) for b in args.blocks.split(",")]
    if len(blocks) != 2:
        parser.error("--blocks takes two base seeds")
    for base in blocks:
        if not any(lo <= base and base + 6 * 300 <= hi for lo, hi in (GATE_SEEDS, TUNING_SEEDS)):
            parser.error("seeds must lie inside the gate range (50000-64999) or the tuning range (10000-49999)")

    from pickplace_abcd.stations import load_layout

    layout = load_layout()
    all_pairs = pairs(layout.names)
    seeds = {pr: blocks[i // 6] + 300 * (i % 6) for i, pr in enumerate(all_pairs)}
    jobs = [(a, b, seeds[(a, b)] + k, min(CHUNK, n - k), 1.0) for a, b in all_pairs for k in range(0, n, CHUNK)]
    jobs += [(a, b, seeds[(a, b)] + k, min(CHUNK, n - k), MARGIN_FACTOR) for a, b in MARGIN_PAIRS
             for k in range(0, n, CHUNK)]
    t0 = time.time()
    swing_recs, margin_recs = [], []
    with ProcessPoolExecutor(args.workers) as pool:
        for job, chunk in zip(jobs, pool.map(run_chunk, *zip(*jobs))):
            (margin_recs if job[4] != 1.0 else swing_recs).extend(chunk)
    wall = time.time() - t0

    sw, mg = summarise_test(swing_recs, layout), summarise_test(margin_recs, layout)
    tests = {
        "swing": sw["success"] == sw["episodes"] and sw["drops"] == 0 and sw["limit_stops"] == 0,
        "margin": mg["success"] == mg["episodes"] and mg["drops"] == 0,
        "rebase": sw["rebase_pass"] == sw["episodes"] and mg["rebase_pass"] == mg["episodes"],
        "handover": sw["handover_pass"] == sw["episodes"] and mg["handover_pass"] == mg["episodes"],
    }
    summary = {"blocks": blocks, "seeds": {f"{a[-1]}>{b[-1]}": [s, s + n - 1] for (a, b), s in seeds.items()},
               "pass": all(tests.values()), "tests": tests, "swing": sw, "margin": mg,
               "timing": {"wall_s": round(wall, 1), "workers": args.workers, "cpus": os.cpu_count(),
                          "episodes_per_s": round((len(swing_recs) + len(margin_recs)) / wall, 3)}}

    for k, c in sw["pairs"].items():
        print(f"{'PASS' if c['success'] == c['episodes'] else 'FAIL'}  swing {k}  {c['success']}/{c['episodes']}  "
              f"rotate {c['rotate_deg']:+.0f} deg  failures {c['failures_by_stage'] or '-'}  "
              f"pick recoveries {c['pick_recoveries'] or '-'}  re-seat retries {c['reseat_retries'] or '-'}")
    for k, c in mg["pairs"].items():
        print(f"{'PASS' if c['success'] == c['episodes'] else 'FAIL'}  margin x{MARGIN_FACTOR} {k}  "
              f"{c['success']}/{c['episodes']}  failures {c['failures_by_stage'] or '-'}")
    for name, s in (("swing", sw), ("margin", mg)):
        print(f"{name:<7} {s['success']}/{s['episodes']}  drops {s['drops']}  limit stops {s['limit_stops']}  "
              f"rotation {s['rotation']}  slip {s['slip_mm']} mm")
        print(f"        rebase {s['rebase_pass']}/{s['episodes']} {s['rebase_mm']}  estimate error "
              f"{s['estimate_error_mm']}")
        print(f"        hand-over {s['handover_pass']}/{s['episodes']} hand z {s['handover_hand_z_m']} m  "
              f"still held {s['still_held']}  s/episode {s['seconds_per_episode']}")
    for f in sw["failures"] + mg["failures"]:
        print(f"  failure {f['pair']} seed {f['seed']} x{f['speed_factor']}: {f['outcome']}: {f['reason']} "
              f"({f.get('phase', 'pick')})  {f.get('contacts', '')}")
    for f in sw["rebase_failures"] + mg["rebase_failures"]:
        print(f"  rebase failure {f['pair']} seed {f['seed']} x{f['speed_factor']}: {f['rebase_mm']} "
              f"slip {f['max_slip_mm']:.2f} mm")
    for f in sw["handover_failures"] + mg["handover_failures"]:
        print(f"  hand-over failure {f['pair']} seed {f['seed']} x{f['speed_factor']}: {f['handover_hand']}")
    print(f"tests     {tests}")
    print(f"timing    {summary['timing']}")
    print(f"overall   {'PASS' if summary['pass'] else 'FAIL'}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, indent=2) + "\n")
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
