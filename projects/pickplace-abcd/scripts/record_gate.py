"""Stage 2.2 gate: the recorder changes nothing, and what it records replays exactly.

    python scripts/record_gate.py --seeds 34200-34499 --scale 0.1 --out /tmp/rec      # a quick look (tuning seeds)
    python scripts/record_gate.py --seeds 89300-89599 --out /tmp/rec --json docs/data/stage2_record_gate.json

12 pairs x 25 commands (300), each run twice on the same seed in the same simulation: once unrecorded, once
recorded (both cameras on). Every command goes through the executor as in the release (camera mode, release
switches on, block at any yaw, rule planner in process). Four tests, all gated, 0 failures allowed:

    commands    both runs succeed (the block at b)                                             300/300
    on_off      the recorded run is bit-identical to the unrecorded one: the same result and the
                same final physics state (every joint position and speed, the block's pose and
                velocity, float64 SHA-256)                                                     300/300
    dataset     the recorded episodes, written in the LeRobot v2.1 layout, pass ``validate``  300/300
    replay      read back from disk, each command log replayed in the simulation reproduces every
                frame's observation.state and the final physics state bit for bit             300/300

Exit 0 only if all four pass. The datasets (one shard per job) stay in ``--out``; they are gate evidence, not
training data (gate seeds never train anything).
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

from chain_gate import parse_seeds
from executor_gate import instruction

PER_PAIR = 25
COMPARED = ("outcome", "phase", "reason", "destination", "found_at", "error_code", "answer_source")


def run_job(job: list[tuple[str, str, int]], shard: str) -> list[dict]:
    from pickplace_abcd.data.runs import make_rig, replay_episode, run_plain, run_recorded
    from pickplace_abcd.data.writer import LeRobotWriter, validate

    rig = make_rig()
    writer = LeRobotWriter(shard)
    out: list[dict] = []
    try:
        for a, b, seed in job:
            text = instruction(a, b, seed)
            t0 = time.perf_counter()
            plain, digest = run_plain(rig, seed, a, text)
            t1 = time.perf_counter()
            rec, ep = run_recorded(rig, seed, a, text)
            t2 = time.perf_counter()
            pd, rd = plain.to_dict(), rec.to_dict()
            diff = [k for k in COMPARED if pd[k] != rd[k]]
            idx = writer.add(ep)
            out.append({"pair": f"{a[-1]}>{b[-1]}", "seed": seed, "instruction": text, "episode": idx,
                        "plain": pd["outcome"], "recorded": rd["outcome"], "reason": rd["reason"],
                        "phase": rd["phase"], "result_diff": diff,
                        "state_identical": digest == ep.meta["final_state_sha256"], "frames": len(ep),
                        "log_entries": len(ep.log), "plain_s": round(t1 - t0, 2), "recorded_s": round(t2 - t1, 2)})
        writer.close()
        try:
            validate(shard)
            valid, why = True, ""
        except Exception as exc:                        # reported per record; the gate fails on it
            valid, why = False, str(exc)
        for r in out:
            r["dataset_valid"], r["dataset_problem"] = valid, why
            t = time.perf_counter()
            rep = replay_episode(shard, r["episode"], rig) if valid else {"ok": False, "mismatched": None,
                                                                           "first_mismatch": None,
                                                                           "final_state": False}
            r.update(replay_ok=rep["ok"], replay_mismatched=rep["mismatched"],
                     replay_first_mismatch=rep["first_mismatch"], replay_final=rep["final_state"],
                     replay_s=round(time.perf_counter() - t, 2))
    finally:
        rig.close()
    return out


def stats(xs: list[float]) -> dict:
    import numpy as np

    a = np.asarray(xs, float)
    return {"mean": round(float(a.mean()), 2), "p95": round(float(np.percentile(a, 95)), 2),
            "max": round(float(a.max()), 2)}


def main() -> int:
    from pickplace_abcd.planning.spec import STATIONS

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seeds", required=True, help="one seed range with 300 seeds (12 pairs x 25)")
    parser.add_argument("--scale", type=float, default=1.0, help="fraction of the 25 commands per pair")
    parser.add_argument("--out", type=Path, required=True, help="a new directory for the recorded shards")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 4)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    try:
        seeds = parse_seeds(args.seeds)
    except ValueError as e:
        parser.error(str(e))
    pairs = list(permutations(STATIONS, 2))
    if len(seeds) < len(pairs) * PER_PAIR:
        parser.error(f"--seeds gives {len(seeds)} seeds; the gate needs {len(pairs) * PER_PAIR}")
    if not 0 < args.scale <= 1:
        parser.error("--scale must be in (0, 1]")
    if args.out.exists() and any(args.out.iterdir()):
        parser.error(f"--out {args.out} is not empty")
    n = max(1, round(PER_PAIR * args.scale))
    todo = [(a, b, seeds[k * PER_PAIR + j]) for k, (a, b) in enumerate(pairs) for j in range(n)]
    jobs = [todo[k::args.workers] for k in range(args.workers) if todo[k::args.workers]]
    shards = [str(args.out / f"shard_{k:02d}") for k in range(len(jobs))]

    t0 = time.time()
    records: list[dict] = []
    with ProcessPoolExecutor(len(jobs)) as pool:
        for chunk in pool.map(run_job, jobs, shards):
            records.extend(chunk)
    wall = time.time() - t0
    records.sort(key=lambda r: r["seed"])

    total = len(records)
    ok_cmd = [r for r in records if r["plain"] == "success" and r["recorded"] == "success"]
    ok_onoff = [r for r in records if r["state_identical"] and not r["result_diff"]]
    ok_data = [r for r in records if r["dataset_valid"]]
    ok_replay = [r for r in records if r["replay_ok"]]
    tests = {"commands": len(ok_cmd) == total, "on_off": len(ok_onoff) == total,
             "dataset": len(ok_data) == total, "replay": len(ok_replay) == total}
    fails = Counter(r["recorded"] for r in records if r["recorded"] != "success")
    summary = {
        "seeds": [records[0]["seed"], records[-1]["seed"]], "scale": args.scale, "pass": all(tests.values()),
        "tests": tests, "episodes": total,
        "commands": {"success": len(ok_cmd), "failures_by_stage": dict(fails),
                     "by_pair": {p: f"{sum(r['pair'] == p and r in ok_cmd for r in records)}/"
                                    f"{sum(r['pair'] == p for r in records)}"
                                 for p in sorted({r['pair'] for r in records})}},
        "on_off": {"identical": len(ok_onoff)}, "dataset": {"valid": len(ok_data), "shards": len(shards)},
        "replay": {"identical": len(ok_replay), "frames": sum(r["frames"] for r in records)},
        "frames_per_episode": stats([r["frames"] for r in records]),
        "seconds": {"plain": stats([r["plain_s"] for r in records]),
                    "recorded": stats([r["recorded_s"] for r in records]),
                    "replay": stats([r["replay_s"] for r in records])},
        "timing": {"wall_s": round(wall, 1), "workers": len(jobs), "cpus": os.cpu_count()},
        "failures": [r for r in records if not (r in ok_cmd and r in ok_onoff and r["dataset_valid"]
                                                 and r["replay_ok"])],
    }
    mark = lambda ok: "PASS" if ok else "FAIL"
    print(f"{mark(tests['commands'])}     commands  {len(ok_cmd)}/{total}  by stage {dict(fails) or '-'}")
    print(f"          by pair {summary['commands']['by_pair']}")
    print(f"{mark(tests['on_off'])}     on_off    {len(ok_onoff)}/{total} bit-identical (result + final state)")
    print(f"{mark(tests['dataset'])}     dataset   {len(ok_data)}/{total} valid ({len(shards)} shards)")
    print(f"{mark(tests['replay'])}     replay    {len(ok_replay)}/{total} bit-identical "
          f"({summary['replay']['frames']} frames)")
    print(f"frames    {summary['frames_per_episode']}  seconds {summary['seconds']}")
    for f in summary["failures"]:
        print(f"  failure {f['pair']} seed {f['seed']}: plain {f['plain']} recorded {f['recorded']} "
              f"({f['phase']}: {f['reason']}); diff {f['result_diff']}; state {f['state_identical']}; "
              f"dataset {f['dataset_valid']} {f['dataset_problem']}; replay {f['replay_ok']} "
              f"(mismatched {f['replay_mismatched']}, first {f['replay_first_mismatch']}, final {f['replay_final']})")
    print(f"timing    {summary['timing']}")
    print(f"overall   {mark(summary['pass'])}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, indent=2, default=str) + "\n")
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
