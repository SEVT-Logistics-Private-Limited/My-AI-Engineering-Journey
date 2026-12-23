"""Runs a gate's conditions in parallel and prints one line per condition. Used by the scripts in ``scripts/``."""

from __future__ import annotations

import json
import multiprocessing as mp
import os
import subprocess
import sys
import time
from argparse import ArgumentParser, Namespace
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .gates import Condition, Result

ONE_THREAD = ("OMP_NUM_THREADS", "LP_NUM_THREADS")      # the workers share the cores; software rendering too
JOBS: list[Condition] = []
SMALLER = "passed (smaller than the gate)"


def options(ap: ArgumentParser) -> None:
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    ap.add_argument("--only", default="", help="part of a condition's name")
    ap.add_argument("--part", default="1/1", help="2/3 is the second of three equal shares of all runs, for three machines")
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
    part, parts = (int(x) for x in a.part.split("/"))
    if not 1 <= part <= parts:
        raise SystemExit(f"--part {a.part}: the first number goes from 1 to the second")
    use = [i for i, c in enumerate(JOBS) if a.only in c.name]
    jobs = [(i, seed) for i in use for seed in JOBS[i].seeds][part - 1::parts]
    share = Counter(i for i, _ in jobs)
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
            if len(done[i]) == share[i]:
                print(report(JOBS[i], done[i]), flush=True)
            if failed and a.stop:
                print("stopped at the first failure", flush=True)
                break
    total = sum(len(v) * JOBS[i].commands for i, v in done.items())
    whole = full and not a.only
    verdict = "FAILED" if failed else f"passed, part {part} of {parts}" if parts > 1 else "PASSED" if whole else SMALLER
    print(f"{verdict}: {total} runs, {failed} failures, {(time.time() - t0) / 60:.1f} min")
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps({"gate": name, "commit": commit(), "command": sys.argv, "whole": whole, "conditions": [
            {"name": JOBS[i].name, "seeds": [JOBS[i].seeds.start, JOBS[i].seeds.stop - 1], "of": len(JOBS[i].seeds) * JOBS[i].commands,
             "runs": len(v) * JOBS[i].commands, "failures": [vars(r) for r in v if not r.ok], "numbers": summary(v)}
            for i, v in done.items()]}, indent=1) + "\n")
    return int(failed > 0)


def merge(parts: list[dict]) -> dict:
    """One result from all the parts of a gate. Refuses parts that do not belong together, and a part that is missing or doubled."""
    def rest(d: dict) -> tuple:
        c = list(d["command"])
        i = c.index("--part")
        numbers.append(c[i + 1])
        c = c[:i] + c[i + 2:]
        return d["gate"], d["commit"], d["whole"], c, [(x["name"], x["seeds"], x["of"]) for x in d["conditions"]]

    numbers: list[str] = []
    kinds = [rest(d) for d in parts]
    if any(k != kinds[0] for k in kinds):
        raise ValueError("these are not parts of the same gate on the same commit")
    if sorted(numbers) != sorted(f"{i + 1}/{len(parts)}" for i in range(len(parts))):
        raise ValueError(f"parts missing or doubled: {', '.join(sorted(numbers))}")
    gate, commit, whole, command, conditions = kinds[0]
    out = []
    for k, (name, seeds, of) in enumerate(conditions):
        some = [d["conditions"][k] for d in parts]
        runs = sum(x["runs"] for x in some)
        if runs != of and not any(x["failures"] for d in parts for x in d["conditions"]):
            raise ValueError(f"{name}: {runs} of {of} runs")
        out.append({"name": name, "seeds": seeds, "of": of, "runs": runs, "failures": [f for x in some for f in x["failures"]],
                    "numbers": _joined([x["numbers"] for x in some])})
    return {"gate": gate, "commit": commit, "command": command, "whole": whole, "parts": len(parts), "conditions": out}


def _joined(numbers: list[dict]) -> dict[str, dict[str, float]]:
    out = {}
    for k in {k: None for x in numbers for k in x}:
        some = [x[k] for x in numbers if k in x]
        n = sum(x["n"] for x in some)
        out[k] = {"mean": round(sum(x["mean"] * x["n"] for x in some) / n, 3), "min": min(x["min"] for x in some),
                  "max": max(x["max"] for x in some), "sum": round(sum(x["sum"] for x in some), 1), "n": n}
    return out


def summary(results: list[Result]) -> dict[str, dict[str, float]]:
    keys = {k: None for r in results for k in r.numbers}
    out = {}
    for k in keys:
        v = np.array([r.numbers[k] for r in results if k in r.numbers], float)
        out[k] = {"mean": round(float(v.mean()), 3), "min": round(float(v.min()), 3), "max": round(float(v.max()), 3),
                  "sum": round(float(v.sum()), 1), "n": len(v)}
    return out


def report(c: Condition, results: list[Result]) -> str:
    bad = sum(not r.ok for r in results)
    n = len(results) * c.commands
    numbers = ", ".join(f"{k} {v['mean']:.2f} (max {v['max']:.2f})" for k, v in summary(results).items())
    return f"{c.name:<34} {n - bad}/{n}  seeds {c.seeds.start}-{c.seeds.stop - 1}  {numbers}"
