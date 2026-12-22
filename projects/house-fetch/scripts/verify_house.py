"""Run a release gate: ``python scripts/verify_house.py --stage 1``. Exit code 1 if anything failed.

``--runs`` and ``--long`` make it smaller for a quick check (that is not a gate); ``--only`` picks conditions by name;
``--first`` and ``--first-mixed`` choose fresh seeds for a rerun after a failure (docs/PLAN.md, seed ranges).
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")          # the workers share the cores
os.environ.setdefault("LP_NUM_THREADS", "1")           # software rendering too

import numpy as np

from house_fetch import gates

STAGES = {1: gates.stage1, 2: gates.stage2}
JOBS: list[gates.Condition] = []


def start(stage: int, options: dict) -> None:
    global JOBS
    JOBS = STAGES[stage](**options)


def one(job: tuple[int, int]) -> tuple[int, gates.Result]:
    i, seed = job
    return i, JOBS[i].test(seed)


def commit() -> str:
    here = Path(__file__).parent
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=here, capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "--", ".."], cwd=here, capture_output=True, text=True).stdout.strip()
    return head + (" with local changes" if dirty else "")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", type=int, choices=sorted(STAGES), required=True)
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    ap.add_argument("--runs", type=int, default=300)
    ap.add_argument("--long", type=int, default=3000)
    ap.add_argument("--first", type=int)
    ap.add_argument("--first-mixed", type=int)
    ap.add_argument("--only", default="", help="part of a condition's name")
    ap.add_argument("--out", type=Path, help="write the results as JSON")
    a = ap.parse_args()
    options = {"runs": a.runs, "long": a.long}
    options |= {k: v for k, v in (("first", a.first), ("first_mixed", a.first_mixed)) if v is not None}
    start(a.stage, options)
    jobs = [(i, seed) for i, c in enumerate(JOBS) if a.only in c.name for seed in c.seeds]
    print(f"gate S{a.stage}, commit {commit()}, {a.workers} workers\n$ python {' '.join(sys.argv)}", flush=True)
    t0 = time.time()
    done: dict[int, list[gates.Result]] = {i: [] for i, c in enumerate(JOBS) if a.only in c.name}
    failed = 0
    with mp.get_context("spawn").Pool(a.workers, start, (a.stage, options)) as pool:
        for i, r in pool.imap_unordered(one, jobs, chunksize=2):
            done[i].append(r)
            if not r.ok:
                failed += 1
                print(f"  FAILED {JOBS[i].name}, seed {r.seed}: {r.label}: {r.why}", flush=True)
            if len(done[i]) == len(JOBS[i].seeds):
                print(report(JOBS[i], done[i]), flush=True)
    total = sum(len(v) * JOBS[i].commands for i, v in done.items())
    full = a.runs >= 300 and a.long >= 3000 and not a.only
    print(f"{'FAILED' if failed else 'PASSED' if full else 'passed (smaller than the gate)'}: {total} runs, {failed} failures, "
          f"{(time.time() - t0) / 60:.1f} min")
    if a.out:
        a.out.write_text(json.dumps({"stage": a.stage, "commit": commit(), "command": sys.argv, "conditions": [
            {"name": JOBS[i].name, "seeds": [JOBS[i].seeds.start, JOBS[i].seeds.stop - 1], "runs": len(v) * JOBS[i].commands,
             "failures": [vars(r) for r in v if not r.ok], "numbers": summary(v)} for i, v in done.items()]}, indent=1))
    return int(failed > 0)


def summary(results: list[gates.Result]) -> dict[str, dict[str, float]]:
    keys = {k: None for r in results for k in r.numbers}
    out = {}
    for k in keys:
        v = np.array([r.numbers[k] for r in results if k in r.numbers])
        out[k] = {"mean": round(float(v.mean()), 3), "max": round(float(v.max()), 3), "sum": round(float(v.sum()), 1)}
    return out


def report(c: gates.Condition, results: list[gates.Result]) -> str:
    bad = sum(not r.ok for r in results)
    n = len(results) * c.commands
    numbers = ", ".join(f"{k} {v['mean']:.2f} (max {v['max']:.2f})" for k, v in summary(results).items())
    return f"{c.name:<34} {n - bad}/{n}  seeds {c.seeds.start}-{c.seeds.stop - 1}  {numbers}"


if __name__ == "__main__":
    sys.exit(main())
