"""Release verification: every evaluated condition, run N in a row (default 300), with the release switches on.

The quality bar (ROADMAP.md, "Quality bar: zero failures") asks for 0 failures in 300 runs before a result
counts as "under 1%". This runs the whole matrix in one command, spread over CPU workers, and prints one
row per condition with its failures by stage (plan / perception / grasp / place) and the failing seeds.
Exits non-zero if any run in any condition failed.

    python scripts/verify_release.py                       # everything, 300 each, test seeds 30000+
    python scripts/verify_release.py --only hybrid-camera-rotated --episodes 100
    python scripts/verify_release.py --list

Release switches: rl.align_wrist (evaluate.py --align-wrist), rl.pick_recovery (--pick-recovery),
rl.place_recovery (--place-recovery),
perception.occlusion_check expected_blob (--occlusion-check expected_blob, both scripts) and
planning.executor.grasp_recovery (evaluate_instructions.py --grasp-recovery). All are off in config/default.yaml, so the live demo keeps
its published behaviour; this measures what turning them on would ship.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))
from pickplace.failures import format_breakdown, stage_of_outcome  # noqa: E402

RELEASE = ["--align-wrist", "--pick-recovery", "--place-recovery", "--occlusion-check", "expected_blob"]
INSTRUCTION_RELEASE = ["--grasp-recovery", "--occlusion-check", "expected_blob"]


@dataclass(frozen=True)
class Condition:
    name: str
    args: tuple[str, ...]                 # evaluate.py arguments, or () for the instructions
    instructions: bool = False


CONDITIONS = (
    Condition("pick-camera", ("--task", "lift", "--controller", "rl", "--obs-source", "perception")),
    Condition("pick-ground-truth", ("--task", "lift", "--controller", "rl")),
    Condition("baseline-camera", ("--task", "place", "--controller", "baseline")),
    Condition("hybrid-camera", ("--task", "place", "--controller", "hybrid", "--obs-source", "perception")),
    Condition("hybrid-ground-truth", ("--task", "place", "--controller", "hybrid")),
    Condition("hybrid-camera-rotated", ("--task", "place", "--controller", "hybrid", "--obs-source", "perception",
                                        "--random-yaw")),
    Condition("hybrid-camera-edge", ("--task", "place", "--controller", "hybrid", "--obs-source", "perception",
                                     "--edge-goals")),
    Condition("learned-camera", ("--task", "place", "--controller", "learned", "--obs-source", "perception")),
    Condition("learned-ground-truth", ("--task", "place", "--controller", "learned")),
    Condition("learned-camera-rotated", ("--task", "place", "--controller", "learned", "--obs-source", "perception",
                                         "--random-yaw")),
    Condition("learned-camera-edge", ("--task", "place", "--controller", "learned", "--obs-source", "perception",
                                      "--edge-goals")),
    Condition("instructions", (), instructions=True),
)

EPISODE = re.compile(r"^episode\s+(\d+):\s+(\S+)")
# evaluate.py prints these before the episode's own line: rl.pick_recovery / rl.place_recovery stepped in.
RECOVERY = re.compile(r"pick recovered from:|placed again after:|place guard kept")


@dataclass
class Result:
    name: str
    n: int = 0
    ok: int = 0
    failures: list[tuple[int, str, str]] = field(default_factory=list)   # (seed or id, outcome, stage)
    recovered: list[int] = field(default_factory=list)   # seeds a supervisor re-picked or re-placed (any outcome)
    error: str = ""
    seconds: float = 0.0


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=PROJECT, capture_output=True, text=True)


EXTRA: list[str] = []       # --policy-runtime numpy: evaluate.py runs the policies' .npz copies, as the live demo


def _shard(cond: Condition, seed: int, episodes: int) -> Result:
    """One evaluate.py process: ``episodes`` runs from ``seed``."""
    proc = _run([sys.executable, "scripts/evaluate.py", *cond.args, *RELEASE, *EXTRA,
                 "--episodes", str(episodes), "--seed", str(seed)])
    res = Result(cond.name)
    recovering = False
    for line in proc.stdout.splitlines():
        m = EPISODE.match(line)
        if not m:
            recovering = recovering or bool(RECOVERY.search(line))
            continue
        ep, outcome = int(m.group(1)), m.group(2)
        if recovering:
            res.recovered.append(seed + ep)
            recovering = False
        res.n += 1
        if outcome == "success":
            res.ok += 1
        else:
            # The pick-and-lift task reports "fail" (not lifted in time): a grasp-stage failure.
            stage = "grasp" if outcome == "fail" else stage_of_outcome(outcome)
            res.failures.append((seed + ep, outcome, stage))
    if res.n != episodes:
        res.error = f"seed {seed}: {res.n}/{episodes} episodes reported (exit {proc.returncode}): {proc.stderr[-300:]}"
    return res


def _instructions(n: int, workers: int, seed: int) -> Result:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "rows.json"
        proc = _run([sys.executable, "scripts/evaluate_instructions.py", "--n", str(n), "--workers", str(workers),
                     "--seed", str(seed), *INSTRUCTION_RELEASE, "--out", str(out)])
        res = Result("instructions")
        if not out.exists():
            res.error = f"no results (exit {proc.returncode}): {proc.stderr[-300:]}"
            return res
        data = json.loads(out.read_text())
    res.n, res.ok = data["n"], data["ok"]
    # The message says why (e.g. "I lost sight of the red block ..."), so a failure is never just "failed".
    res.failures = [(r["id"], repr((r.get("message") or "failed")[:80]), r["cause"]) for r in data["rows"] if not r["ok"]]
    return res


def verify(cond: Condition, episodes: int, seed: int, workers: int, pool: ThreadPoolExecutor) -> Result:
    t0 = time.time()
    if cond.instructions:
        res = _instructions(episodes, workers, seed + 30_000)          # 60000+: the cube positions of the 300 new
    else:
        size = -(-episodes // workers)
        starts = range(seed, seed + episodes, size)
        parts = list(pool.map(lambda s: _shard(cond, s, min(size, seed + episodes - s)), starts))
        res = Result(cond.name)
        for p in parts:
            res.n += p.n
            res.ok += p.ok
            res.failures += p.failures
            res.recovered += p.recovered
            res.error = "; ".join(e for e in (res.error, p.error) if e)
    res.seconds = time.time() - t0
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--episodes", type=int, default=300, help="runs per condition (default 300: 0 failures bounds "
                                                               "the failure rate below 1%%)")
    ap.add_argument("--seed", type=int, default=30_000, help="first seed (default: the held-out test seeds)")
    ap.add_argument("--workers", type=int, default=4, help="processes (about one per CPU)")
    ap.add_argument("--policy-runtime", choices=("sb3", "numpy"), default="sb3",
                    help="numpy: the .npz policy copies the live demo runs (robot conditions; instructions always do)")
    ap.add_argument("--only", nargs="+", metavar="NAME", help="run only these conditions (see --list)")
    ap.add_argument("--list", action="store_true", help="list the conditions and exit")
    ap.add_argument("--out", type=Path, help="write the results as JSON")
    args = ap.parse_args()
    if args.list:
        for c in CONDITIONS:
            print(f"{c.name:<24} {'evaluate_instructions.py ' + ' '.join(INSTRUCTION_RELEASE) if c.instructions else ' '.join(c.args + tuple(RELEASE))}")
        return 0
    names = {c.name for c in CONDITIONS}
    unknown = set(args.only or ()) - names
    if unknown:
        ap.error(f"unknown condition(s): {', '.join(sorted(unknown))}; see --list")
    if args.episodes < 1 or args.workers < 1:
        ap.error("--episodes and --workers must be at least 1")
    if args.policy_runtime != "sb3":
        EXTRA[:] = ["--policy-runtime", args.policy_runtime]
    chosen = [c for c in CONDITIONS if not args.only or c.name in args.only]

    results = []
    with ThreadPoolExecutor(args.workers) as pool:
        for cond in chosen:
            res = verify(cond, args.episodes, args.seed, args.workers, pool)
            results.append(res)
            print(_row(res), flush=True)

    clean = all(r.ok == r.n == args.episodes and not r.error for r in results)
    print(f"\n{'PASS' if clean else 'FAIL'}: {sum(r.ok for r in results)}/{sum(r.n for r in results)} runs, "
          f"{sum(1 for r in results if r.ok == r.n == args.episodes and not r.error)}/{len(results)} conditions "
          f"with no failure in {args.episodes}")
    print(f"failures by stage, all conditions: {format_breakdown([s for r in results for _, _, s in r.failures])}")
    if args.out:
        args.out.write_text(json.dumps([r.__dict__ for r in results], indent=1))
    return 0 if clean else 1


def _row(r: Result) -> str:
    stages = format_breakdown([s for _, _, s in r.failures])
    line = f"{r.name:<24} {r.ok:>4}/{r.n:<4} {stages}  ({r.seconds:.0f} s)"
    if r.recovered:
        line += f"  recovered {len(r.recovered)}: " + " ".join(map(str, sorted(r.recovered)))
    if r.failures:
        line += "\n    " + " ".join(f"{k}:{o}" for k, o, _ in sorted(r.failures))
    if r.error:
        line += f"\n    ERROR {r.error}"
    return line


if __name__ == "__main__":
    sys.exit(main())
