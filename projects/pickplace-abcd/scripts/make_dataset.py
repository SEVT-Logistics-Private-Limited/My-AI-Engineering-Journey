"""Stage 2.4: a small expert dataset in the LeRobot v2.1 layout, from tuning seeds only.

    python scripts/make_dataset.py --seeds 28000-28143 --out /data/abcd_expert_v1 --json docs/data/stage2_dataset.json

12 pairs x (``--expert`` scripted-expert commands + ``--takeover`` fault-injected takeover commands). Expert
episodes are whole release-path commands (camera mode, release switches on, block at any yaw). Takeover episodes
carry ``is_intervention`` / ``is_pre_roll`` / ``failure_stage`` labels (see ``takeover_gate.py``). One shard per
worker, each a complete LeRobot v2.1 dataset (load them together with ``MultiLeRobotDataset``), plus
``manifest.json`` at the root.

Only successful episodes are kept (expert: the block at b; takeover: the retry succeeds and the labels check).
Every kept episode is validated and replayed bit for bit. Exit 0 only if nothing was dropped and every check
passed; a dropped episode is a failure under the zero-failure bar (root cause in docs/failures.md).

The dataset itself is not committed (it is ~1 GB of video); ``--json`` writes the manifest that is.
"""

from __future__ import annotations

import argparse
import hashlib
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
from takeover_gate import check_labels, third

TUNING = range(10000, 50000)


def run_job(job: list[tuple[str, str, str, int]], shard: str) -> list[dict]:
    from pickplace_abcd.data.runs import make_rig, replay_episode, run_recorded, run_takeover
    from pickplace_abcd.data.writer import LeRobotWriter, validate

    rig = make_rig()
    writer = LeRobotWriter(shard)
    out: list[dict] = []
    try:
        for kind, a, b, seed in job:
            rec = {"kind": kind, "pair": f"{a[-1]}>{b[-1]}", "seed": seed, "shard": Path(shard).name}
            if kind == "expert":
                text = instruction(a, b, seed)
                res, ep = run_recorded(rig, seed, a, text)
                rec.update(outcome=res.outcome, reason=res.reason, kept=res.outcome == "success")
            else:
                text = f"move the block to station {b[-1].lower()}"
                c = third(a, b, seed, ("STATION_A", "STATION_B", "STATION_C", "STATION_D"))
                res, ep, _ = run_takeover(rig, seed, a, text, c)
                good = len(res.attempts) == 2 and res.attempts[1]["outcome"] == "success"
                labels_ok, why = check_labels(ep, res.attempts[0]["outcome"]) if res.operator else (False, "no takeover")
                rec.update(outcome=res.outcome, first=res.attempts[0]["outcome"], jump_to=c,
                           labels_problem=why, kept=good and labels_ok)
            rec.update(instruction=text, frames=len(ep),
                       intervention_frames=int(sum(f["is_intervention"] for f in ep.frames)))
            if rec["kept"]:
                rec["episode"] = writer.add(ep)
            out.append(rec)
        writer.close()
        try:
            validate(shard)
            valid, why = True, ""
        except Exception as exc:
            valid, why = False, str(exc)
        for r in out:
            if r["kept"]:
                r["dataset_valid"], r["dataset_problem"] = valid, why
                r["replay_ok"] = valid and replay_episode(shard, r["episode"], rig)["ok"]
    finally:
        rig.close()
    return out


def tree_digest(root: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(p for p in root.rglob("*") if p.is_file()):
        h.update(str(f.relative_to(root)).encode())
        h.update(hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def main() -> int:
    from pickplace_abcd.data import schema
    from pickplace_abcd.planning.spec import STATIONS

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seeds", required=True, help="tuning seeds only (10000-49999)")
    parser.add_argument("--expert", type=int, default=10, help="scripted-expert commands per pair")
    parser.add_argument("--takeover", type=int, default=2, help="takeover commands per pair")
    parser.add_argument("--out", type=Path, required=True, help="a new directory for the dataset")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 4)
    parser.add_argument("--json", type=Path, help="also write the manifest here (the committed record)")
    args = parser.parse_args()
    try:
        seeds = parse_seeds(args.seeds)
    except ValueError as e:
        parser.error(str(e))
    if any(s not in TUNING for s in seeds):
        parser.error("training data comes from tuning seeds (10000-49999) only")
    pairs = list(permutations(STATIONS, 2))
    per = args.expert + args.takeover
    if per < 1 or len(seeds) < len(pairs) * per:
        parser.error(f"--seeds gives {len(seeds)} seeds; {len(pairs)} pairs x {per} need {len(pairs) * per}")
    if args.out.exists() and any(args.out.iterdir()):
        parser.error(f"--out {args.out} is not empty")
    todo = [("expert" if j < args.expert else "takeover", a, b, seeds[k * per + j])
            for k, (a, b) in enumerate(pairs) for j in range(per)]
    jobs = [todo[k::args.workers] for k in range(args.workers) if todo[k::args.workers]]
    shards = [str(args.out / f"shard_{k:02d}") for k in range(len(jobs))]

    t0 = time.time()
    records: list[dict] = []
    with ProcessPoolExecutor(len(jobs)) as pool:
        for chunk in pool.map(run_job, jobs, shards):
            records.extend(chunk)
    records.sort(key=lambda r: r["seed"])
    kept = [r for r in records if r["kept"]]
    checked = [r for r in kept if r["dataset_valid"] and r["replay_ok"]]
    ok = len(kept) == len(records) and len(checked) == len(kept)
    manifest = {
        "name": args.out.name, "pass": ok, "codebase_version": schema.CODEBASE_VERSION, "fps": schema.FPS,
        "robot_type": schema.ROBOT_TYPE, "seeds": [seeds[0], seeds[len(todo) - 1]], "seed_set": "tuning",
        "layout": "one LeRobot v2.1 dataset per shard", "shards": [Path(s).name for s in shards],
        "episodes": {"kept": len(kept), "planned": len(records),
                     "by_kind": dict(Counter(r["kind"] for r in kept)),
                     "dropped": [r for r in records if not r["kept"]]},
        "frames": {"total": sum(r["frames"] for r in kept),
                   "intervention": sum(r["intervention_frames"] for r in kept)},
        "checks": {"validated_and_replayed": len(checked)},
        "first_stops": dict(Counter(r["first"] for r in kept if r["kind"] == "takeover")),
        "bytes": sum(f.stat().st_size for f in args.out.rglob("*") if f.is_file()),
        "sha256_tree": tree_digest(args.out),
        "wall_s": round(time.time() - t0, 1),
        "episode_list": [{k: r.get(k) for k in ("shard", "episode", "kind", "pair", "seed", "instruction",
                                                 "frames", "intervention_frames")} for r in kept],
    }
    text = json.dumps(manifest, indent=2, default=str) + "\n"
    (args.out / "manifest.json").write_text(text)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(text)
    print(f"{'PASS' if ok else 'FAIL'}  kept {len(kept)}/{len(records)} {manifest['episodes']['by_kind']}, "
          f"validated + replayed {len(checked)}/{len(kept)}; frames {manifest['frames']}; "
          f"{manifest['bytes'] / 1e6:.0f} MB; {manifest['wall_s']} s")
    for r in manifest["episodes"]["dropped"]:
        print(f"  dropped {r}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
