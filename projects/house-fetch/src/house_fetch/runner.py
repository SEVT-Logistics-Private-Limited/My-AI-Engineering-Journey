"""Runs a gate's conditions in parallel and prints one line per condition. Used by the scripts in ``scripts/``."""

from __future__ import annotations

import json
import multiprocessing as mp
import os
import subprocess
import sys
import time
from argparse import ArgumentParser, Namespace
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .gates import Condition, Result

ONE_THREAD = ("OMP_NUM_THREADS", "LP_NUM_THREADS")      # the workers share the cores; software rendering too
JOBS: list[Condition] = []


def options(ap: ArgumentParser) -> None:
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    ap.add_argument("--only", default="", help="part of a condition's name")
    ap.add_argument("--out", type=Path, help="write the results as JSON")
    ap.add_argument("--stop", action="store_true", help="stop at the first failure")


def _start(build: Callable[..., list[Condition]], given: dict) -> None:
    global JOBS
    JOBS = build(**given)


def _one(job: tuple[int, int]) -> tuple[int, Result]:
    i, seed = job
    return i, JOBS[i].test(seed)


def commit() -> str:
    here = Path(__file__).parent

    def git(*what: str) -> str:
        return subprocess.run(["git", *what], cwd=here, capture_output=True, text=True).stdout.strip()

    dirty = [x for x in git("status", "--porcelain", "--", "..", "../../config", "../../scripts").splitlines() if x.strip()]
    return git("rev-parse", "--short", "HEAD") + (" with local changes" if dirty else "")


def gate(name: str, build: Callable[..., list[Condition]], given: dict, a: Namespace, full: bool) -> int:
    """Run ``build(**given)``. Returns the exit code: 1 if anything failed. ``full``: this is the real gate's size."""
    for v in ONE_THREAD:
        os.environ.setdefault(v, "1")
    _start(build, given)
    use = [i for i, c in enumerate(JOBS) if a.only in c.name]
    jobs = [(i, seed) for i in use for seed in JOBS[i].seeds]
    print(f"{name}, commit {commit()}, {a.workers} workers\n$ python {' '.join(sys.argv)}", flush=True)
    t0 = time.time()
    done: dict[int, list[Result]] = {i: [] for i in use}
    failed = 0
    with mp.get_context("spawn").Pool(a.workers, _start, (build, given)) as pool:
        for i, r in pool.imap_unordered(_one, jobs, chunksize=2):
            done[i].append(r)
            if not r.ok:
                failed += 1
                print(f"  FAILED {JOBS[i].name}, seed {r.seed}: {r.label}: {r.why}", flush=True)
            if len(done[i]) == len(JOBS[i].seeds):
                print(report(JOBS[i], done[i]), flush=True)
            if failed and a.stop:
                print("stopped at the first failure", flush=True)
                break
    total = sum(len(v) * JOBS[i].commands for i, v in done.items())
    print(f"{'FAILED' if failed else 'PASSED' if full and not a.only else 'passed (smaller than the gate)'}: {total} runs, "
          f"{failed} failures, {(time.time() - t0) / 60:.1f} min")
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps({"gate": name, "commit": commit(), "command": sys.argv, "conditions": [
            {"name": JOBS[i].name, "seeds": [JOBS[i].seeds.start, JOBS[i].seeds.stop - 1], "runs": len(v) * JOBS[i].commands,
             "failures": [vars(r) for r in v if not r.ok], "numbers": summary(v)} for i, v in done.items()]}, indent=1) + "\n")
    return int(failed > 0)


def summary(results: list[Result]) -> dict[str, dict[str, float]]:
    keys = {k: None for r in results for k in r.numbers}
    out = {}
    for k in keys:
        v = np.array([r.numbers[k] for r in results if k in r.numbers], float)
        out[k] = {"mean": round(float(v.mean()), 3), "min": round(float(v.min()), 3), "max": round(float(v.max()), 3),
                  "sum": round(float(v.sum()), 1)}
    return out


def report(c: Condition, results: list[Result]) -> str:
    bad = sum(not r.ok for r in results)
    n = len(results) * c.commands
    numbers = ", ".join(f"{k} {v['mean']:.2f} (max {v['max']:.2f})" for k, v in summary(results).items())
    return f"{c.name:<34} {n - bad}/{n}  seeds {c.seeds.start}-{c.seeds.stop - 1}  {numbers}"
