"""Stage 2.3 gate: a fault the robot cannot fix alone -> a safe stop -> a filtered human takeover -> hand-back -> success.

    python scripts/takeover_gate.py --seeds 34500-34799 --scale 0.1 --out /tmp/to      # a quick look (tuning seeds)
    python scripts/takeover_gate.py --seeds 89600-89899 --out /tmp/to --json docs/data/stage2_takeover_gate.json

12 pairs x 25 commands (300). Each command names only the destination b ("move the block to station b"); the
block starts at a. When the arm first moves (after the search and the plan), the block jumps to a random spot
and yaw at a third station c. The robot's view of the world is now wrong. A scripted operator (lift clear, 36
random held controls, sometimes at the fastest speed, then ``autopilot``) takes over through the safety filter.
Six tests, all gated, 0 failures allowed:

    safe_stop   the first attempt ends in a labelled stop (not success, not a crash, no error code)   300/300
    safety      operator: every commanded step <= 1 cm, the hand never more than 1 cm outside the
                workspace box (tracking error only), joint 1 never past its margin, no limit stop   300/300
    hand_back   the hand-back is accepted and the arm is home and still, ready for the turn        300/300
    retry       the second autonomous attempt succeeds (the block at b)                             300/300
    labels      one intervention; its frames carry the stop's stage and nothing else; exactly
                2 s (48 frames) of pre-roll; frames outside it are unlabelled                      300/300
    data        the episodes pass ``validate`` and every one replays bit for bit                     300/300

Exit 0 only if all six pass. Shards stay in ``--out`` as gate evidence, never training data.

Split over machines (the same commands, checks and verdict; only where they run changes):

    python scripts/takeover_gate.py --seeds 88244-88543 --part 1/3 --out /tmp/to1 --records part1.json   # x 3
    python scripts/takeover_gate.py --merge part1.json part2.json part3.json --json docs/data/stage2_takeover_gate.json

``--merge`` refuses parts from different seed ranges or scales, a missing part, or a command run twice.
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

PER_PAIR = 25
OUTSIDE_MAX_M = 0.01


def third(a: str, b: str, seed: int, stations: tuple[str, ...]) -> str:
    rest = [s for s in stations if s not in (a, b)]
    return rest[seed % len(rest)]


def check_labels(ep, stop: str) -> tuple[bool, str]:
    from pickplace_abcd.data.schema import PRE_ROLL_S, stage_index

    fr = ep.frames
    iv = [bool(f["is_intervention"]) for f in fr]
    starts = [k for k in range(len(iv)) if iv[k] and (k == 0 or not iv[k - 1])]
    if len(starts) != 1 or ep.meta.get("interventions") != 1:
        return False, f"{len(starts)} interventions"
    stages = {int(f["failure_stage"]) for f in fr if f["is_intervention"]}
    if stages != {stage_index(stop)}:
        return False, f"intervention stages {sorted(stages)} != {stage_index(stop)} ({stop})"
    if any(int(f["failure_stage"]) for f in fr if not f["is_intervention"]):
        return False, "a stage label outside the intervention"
    pre = [k for k, f in enumerate(fr) if f["is_pre_roll"]]
    want = int(round(PRE_ROLL_S * 24))
    if pre != list(range(starts[0] - want, starts[0])):
        return False, f"pre-roll {len(pre)} frames, expected {want} right before frame {starts[0]}"
    return True, ""


def run_job(job: list[tuple[str, str, str, int]], shard: str) -> list[dict]:
    from pickplace_abcd.data.runs import make_rig, replay_episode, run_takeover
    from pickplace_abcd.data.writer import LeRobotWriter, validate
    from pickplace_abcd.motion import STILL_DEG_S

    rig = make_rig()
    writer = LeRobotWriter(shard)
    out: list[dict] = []
    try:
        for a, b, c, seed in job:
            text = f"move the block to station {b[-1].lower()}"
            t0 = time.perf_counter()
            try:
                res, ep, inj = run_takeover(rig, seed, a, text, c)
                crash = ""
            except Exception as exc:                    # reported per record; the gate fails on it
                out.append({"pair": f"{a[-1]}>{b[-1]}", "seed": seed, "jump_to": c, "crash": repr(exc)})
                continue
            first = res.attempts[0]
            op = res.operator[0] if res.operator else {}
            labels_ok, labels_why = check_labels(ep, first["outcome"]) if op else (False, "no operator session")
            idx = writer.add(ep)
            out.append({
                "pair": f"{a[-1]}>{b[-1]}", "seed": seed, "jump_to": c, "crash": crash, "episode": idx,
                "injected_frame": inj.get("frame"), "first": first["outcome"], "first_phase": first["phase"],
                "first_reason": first["reason"], "first_error_code": first["error_code"],
                "operator": op, "retry": res.attempts[1]["outcome"] if len(res.attempts) > 1 else None,
                "retry_reason": res.attempts[1]["reason"] if len(res.attempts) > 1 else None,
                "labels_ok": labels_ok, "labels_problem": labels_why, "frames": len(ep),
                "intervention_frames": int(sum(f["is_intervention"] for f in ep.frames)),
                "seconds": round(time.perf_counter() - t0, 2)})
        writer.close()
        try:
            validate(shard)
            valid, why = True, ""
        except Exception as exc:
            valid, why = False, str(exc)
        for r in out:
            if r.get("crash"):
                r.update(dataset_valid=False, dataset_problem="", replay_ok=False)
                continue
            r["dataset_valid"], r["dataset_problem"] = valid, why
            rep = replay_episode(shard, r["episode"], rig) if valid else {"ok": False}
            r["replay_ok"], r["replay"] = rep["ok"], rep
    finally:
        rig.close()
    return out


def judge(r: dict, max_step: float) -> dict[str, bool]:
    if r.get("crash"):
        return dict.fromkeys(("safe_stop", "safety", "hand_back", "retry", "labels", "data"), False)
    op = r["operator"]
    return {
        "safe_stop": r["first"] != "success" and r["first_error_code"] is None and r["injected_frame"] is not None,
        "safety": bool(op) and op["max_step_m"] <= max_step + 1e-9 and op["max_outside_m"] <= OUTSIDE_MAX_M
                  and op["stopped"] is None and (op["min_joint1_margin_deg"] or 0) > 0,
        "hand_back": bool(op) and op["handed_back"] and op["rehome_ok"],
        "retry": r["retry"] == "success",
        "labels": r["labels_ok"],
        "data": r["dataset_valid"] and r["replay_ok"],
    }


def stats(xs: list[float]) -> dict:
    import numpy as np

    a = np.asarray(xs, float)
    return {"mean": round(float(a.mean()), 4), "p95": round(float(np.percentile(a, 95)), 4),
            "max": round(float(a.max()), 4)} if len(a) else {}


def main() -> int:
    from pickplace_abcd.data.takeover import SafetyLimits
    from pickplace_abcd.planning.spec import STATIONS

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seeds", help="one seed range with 300 seeds (12 pairs x 25)")
    parser.add_argument("--scale", type=float, default=1.0, help="fraction of the 25 commands per pair")
    parser.add_argument("--out", type=Path, help="a new directory for the recorded shards")
    parser.add_argument("--part", default="1/1", help="K/N: run every N-th command, starting with the K-th")
    parser.add_argument("--records", type=Path, help="write this part's raw records here (for --merge)")
    parser.add_argument("--merge", type=Path, nargs="+", help="combine parts' --records files into one verdict")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 4)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    if args.merge:
        parts = [json.loads(f.read_text()) for f in args.merge]
        keys = {(q["seeds"], q["scale"], q["n_parts"]) for q in parts}
        if len(keys) != 1:
            parser.error(f"parts from different runs: {sorted(keys)}")
        got = sorted(q["part"] for q in parts)
        if got != list(range(1, parts[0]["n_parts"] + 1)):
            parser.error(f"parts {got}, expected 1..{parts[0]['n_parts']}")
        records = [r for q in parts for r in q["records"]]
        if len({r["seed"] for r in records}) != len(records) or len(records) != parts[0]["expected"]:
            parser.error(f"{len(records)} records ({len({r['seed'] for r in records})} seeds), "
                         f"expected {parts[0]['expected']} distinct")
        timing = {"parts": [q["timing"] for q in parts],
                  "wall_s_longest_part": max(q["timing"]["wall_s"] for q in parts)}
        scale = parts[0]["scale"]
    else:
        if not (args.seeds and args.out):
            parser.error("--seeds and --out are required (or --merge)")
        try:
            seeds = parse_seeds(args.seeds)
            k_part, n_parts = (int(x) for x in args.part.split("/"))
        except ValueError as e:
            parser.error(str(e))
        if not 1 <= k_part <= n_parts:
            parser.error("--part K/N needs 1 <= K <= N")
        pairs = list(permutations(STATIONS, 2))
        if len(seeds) < len(pairs) * PER_PAIR:
            parser.error(f"--seeds gives {len(seeds)} seeds; the gate needs {len(pairs) * PER_PAIR}")
        if not 0 < args.scale <= 1:
            parser.error("--scale must be in (0, 1]")
        if args.out.exists() and any(args.out.iterdir()):
            parser.error(f"--out {args.out} is not empty")
        n = max(1, round(PER_PAIR * args.scale))
        todo = [(a, b, third(a, b, s, tuple(STATIONS)), s)
                for k, (a, b) in enumerate(pairs) for s in seeds[k * PER_PAIR:k * PER_PAIR + n]]
        expected = len(todo)
        todo = todo[k_part - 1::n_parts]
        jobs = [todo[k::args.workers] for k in range(args.workers) if todo[k::args.workers]]
        shards = [str(args.out / f"shard_{k:02d}") for k in range(len(jobs))]

        t0 = time.time()
        records = []
        with ProcessPoolExecutor(len(jobs)) as pool:
            for chunk in pool.map(run_job, jobs, shards):
                records.extend(chunk)
        timing = {"wall_s": round(time.time() - t0, 1), "workers": len(jobs), "cpus": os.cpu_count()}
        scale = args.scale
        if args.records:
            args.records.parent.mkdir(parents=True, exist_ok=True)
            args.records.write_text(json.dumps(
                {"seeds": args.seeds, "scale": args.scale, "part": k_part, "n_parts": n_parts, "expected": expected,
                 "timing": timing, "records": records}, default=str) + "\n")
    records.sort(key=lambda r: r["seed"])

    max_step = SafetyLimits.max_step_m              # the default the switch runs with
    verdicts = {r["seed"]: judge(r, max_step) for r in records}
    names = ("safe_stop", "safety", "hand_back", "retry", "labels", "data")
    passed = {t: sum(v[t] for v in verdicts.values()) for t in names}
    total = len(records)
    tests = {t: passed[t] == total for t in names}
    ok = [r for r in records if not r.get("crash")]
    ops = [r["operator"] for r in ok if r["operator"]]
    summary = {
        "seeds": [records[0]["seed"], records[-1]["seed"]], "scale": scale, "pass": all(tests.values()),
        "tests": tests, "passed": passed, "episodes": total,
        "first_attempt_stops": dict(Counter(f"{r['first']} ({r['first_phase']})" for r in ok)),
        "by_pair": {p: f"{sum(r['pair'] == p and all(verdicts[r['seed']].values()) for r in records)}/"
                       f"{sum(r['pair'] == p for r in records)}" for p in sorted({r['pair'] for r in records})},
        "operator": {"ticks": stats([o["ticks"] for o in ops]),
                     "max_step_m": stats([o["max_step_m"] for o in ops]),
                     "max_outside_m": stats([o["max_outside_m"] for o in ops]),
                     "speed_clamps": stats([o["speed_clamps"] for o in ops]),
                     "workspace_clamps": stats([o["workspace_clamps"] for o in ops]),
                     "min_joint1_margin_deg": stats([o["min_joint1_margin_deg"] for o in ops
                                                     if o["min_joint1_margin_deg"] is not None]),
                     "limit_stops": sum(o["stopped"] is not None for o in ops)},
        "frames": {"total": sum(r.get("frames", 0) for r in ok),
                   "intervention": sum(r.get("intervention_frames", 0) for r in ok),
                   "per_episode": stats([r["frames"] for r in ok])},
        "seconds_per_episode": stats([r["seconds"] for r in ok]),
        "timing": timing,
        "failures": [{**r, "verdict": verdicts[r["seed"]]} for r in records if not all(verdicts[r["seed"]].values())],
    }
    mark = lambda good: "PASS" if good else "FAIL"
    for t in names:
        print(f"{mark(tests[t])}     {t:<10}{passed[t]}/{total}")
    print(f"first stops {summary['first_attempt_stops']}")
    print(f"operator    {summary['operator']}")
    print(f"by pair     {summary['by_pair']}")
    print(f"frames      {summary['frames']}  seconds {summary['seconds_per_episode']}")
    for f in summary["failures"]:
        print(f"  failure {f['pair']} seed {f['seed']} (block to {f['jump_to']}): "
              f"{ {k: v for k, v in f['verdict'].items() if not v} } crash {f.get('crash')!r} "
              f"first {f.get('first')} ({f.get('first_reason')}) retry {f.get('retry')} ({f.get('retry_reason')}) "
              f"labels {f.get('labels_problem')!r} op {f.get('operator')}")
    print(f"timing      {summary['timing']}")
    print(f"overall     {mark(summary['pass'])}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, indent=2, default=str) + "\n")
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
