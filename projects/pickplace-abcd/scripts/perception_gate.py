"""Phase 3 gate: four cameras and perception.

    python scripts/perception_gate.py --json docs/data/phase3_perception.json     # the gate
    python scripts/perception_gate.py --scale 0.1 --seed 10000                     # a quick look on tuning seeds

    detection  300 random spawns per station: the live detector through that station's camera
               pass: 3D top-face error mean <= 2 mm and max <= 5 mm at every station, and no spawn missed
    search     1,200 runs, block at a random station, arm at home facing a random station: FIND renders all four
               cameras; pass: 1,200/1,200 see exactly one block, at the right station
    empty      300 runs, no block in any box, arm reaching to a random point over a random station (in view):
               pass: no camera reports a block, ever

Spawns use the live draw (``workspace.object_x/object_y``, any yaw in ``object.yaw_range``) in each station's
frame, so they cover each box to its corners, the cube's corners included, which is where the neighbour masks
(decision D5a) sit closest. Exit status 0 only if every check passes.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

DETECT_MEAN_MM, DETECT_MAX_MM = 2.0, 5.0
GATE_SEEDS = (50000, 65000)
TUNING_SEEDS = (10000, 50000)
# Seed offsets inside a range, one block per check (Phase 2 used the first 300 gate seeds).
OFFSETS = {"detection": 1000, "search": 2000, "empty": 4000}


def _world():
    from pickplace.config import load_config
    from pickplace.sim import Scene

    from pickplace_abcd.adapters import FramedScene
    from pickplace_abcd.cameras import StationCameras
    from pickplace_abcd.stations import load_layout
    from pickplace_abcd.world import draw_stations

    cfg, layout = load_config(), load_layout()
    scene = Scene(cfg, coupled_fingers=True)
    framed = {s.name: FramedScene(scene, s.theta, decorate=lambda sc: draw_stations(sc, layout)) for s in layout.stations}
    return cfg, layout, scene, framed, StationCameras(layout, cfg, scene.client)


def _spawn(framed, rng, cfg) -> np.ndarray:
    """Cube at a random spot in this station's box (the live draw), settled; its true top-face centre."""
    framed.randomize_object(rng, yaw_range=cfg.object.yaw_range)
    framed.step(10)
    return framed.object_state().position + np.array([0.0, 0.0, cfg.object.size / 2])


def run_detection(station: str, n: int, seed: int) -> dict:
    cfg, layout, scene, framed, cams = _world()
    errors, missed = [], []
    for i in range(n):
        rng = np.random.default_rng(seed + i)
        fs = framed[station]
        fs.reset()                                   # world rebuilt, stations drawn, arm at home facing this station
        top = _spawn(fs, rng, cfg)
        det = cams.detect(station)
        if det is None:
            missed.append(seed + i)
            continue
        errors.append(float(np.linalg.norm(det.position - top)))
    scene.close()
    e = np.array(errors) * 1000
    return {"station": station, "spawns": n, "missed": missed,
            "mean_mm": round(float(e.mean()), 3) if e.size else None,
            "max_mm": round(float(e.max()), 3) if e.size else None,
            "p95_mm": round(float(np.percentile(e, 95)), 3) if e.size else None}


def run_search(first: int, n: int, seed: int) -> dict:
    cfg, layout, scene, framed, cams = _world()
    wrong, errors = [], []
    for i in range(first, first + n):
        rng = np.random.default_rng(seed + i)
        target, facing = (layout.names[k] for k in rng.integers(0, len(layout.names), size=2))
        framed[facing].reset()                       # the arm rests at home facing the station it last worked at
        top = _spawn(framed[target], rng, cfg)
        found = cams.find()
        if found.station != target:
            wrong.append({"seed": seed + i, "target": target, "facing": facing, "seen_at": list(found.seen_at)})
        else:
            errors.append(float(np.linalg.norm(found.detection.position - top)))
    scene.close()
    return {"runs": n, "wrong": wrong, "errors_m": errors}


def run_empty(n: int, seed: int) -> dict:
    from pickplace_abcd.controller import StationController

    cfg, layout, scene, framed, cams = _world()
    false_hits = []
    lo, hi = np.array(cfg.workspace.ee_low), np.array(cfg.workspace.ee_high)
    for i in range(n):
        rng = np.random.default_rng(seed + i)
        name = layout.names[int(rng.integers(0, len(layout.names)))]
        fs = framed[name]
        fs.reset()
        scene.place_object(np.array([3.0, 3.0]), 0.0)          # world frame: far outside every camera's view
        ctl = StationController(fs, fs.theta)
        target = rng.uniform(lo, np.r_[hi[:2], 0.25])
        ctl.move_to(target, float(rng.uniform(-math.pi / 4, math.pi / 4)), max_steps=60)
        found = cams.find()
        if found.seen_at:
            false_hits.append({"seed": seed + i, "arm_at": name, "seen_at": list(found.seen_at)})
    scene.close()
    return {"runs": n, "false_hits": false_hits}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scale", type=float, default=1.0, help="fraction of the gate's run counts (quick looks)")
    parser.add_argument("--seed", type=int, default=GATE_SEEDS[0], help="base seed: 50000 (gate) or 10000 (tuning)")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    n_det, n_search, n_empty = (max(1, round(k * args.scale)) for k in (300, 1200, 300))
    top = args.seed + OFFSETS["empty"] + n_empty
    if not any(lo <= args.seed and top <= hi for lo, hi in (GATE_SEEDS, TUNING_SEEDS)):
        parser.error("seeds must lie inside the gate range (50000-64999) or the tuning range (10000-49999)")

    from pickplace_abcd.stations import load_layout

    names = load_layout().names
    t0 = time.time()
    chunks = 4
    per = math.ceil(n_search / chunks)
    with ProcessPoolExecutor(args.workers) as pool:
        det_f = [pool.submit(run_detection, s, n_det, args.seed + OFFSETS["detection"]) for s in names]
        search_f = [pool.submit(run_search, k * per, min(per, n_search - k * per), args.seed + OFFSETS["search"])
                    for k in range(chunks) if k * per < n_search]
        empty_f = pool.submit(run_empty, n_empty, args.seed + OFFSETS["empty"])
        det = [f.result() for f in det_f]
        searches = [f.result() for f in search_f]
        empty = empty_f.result()

    det_pass = all(not d["missed"] and d["mean_mm"] <= DETECT_MEAN_MM and d["max_mm"] <= DETECT_MAX_MM for d in det)
    wrong = [w for s in searches for w in s["wrong"]]
    s_err = np.array([e for s in searches for e in s["errors_m"]]) * 1000
    search = {"runs": n_search, "right": n_search - len(wrong), "wrong": wrong,
              "error_mm": {"mean": round(float(s_err.mean()), 3), "max": round(float(s_err.max()), 3)} if s_err.size else None}
    summary = {
        "seed": args.seed, "seconds": round(time.time() - t0, 1),
        "detection": {"pass": det_pass, "mean_limit_mm": DETECT_MEAN_MM, "max_limit_mm": DETECT_MAX_MM, "stations": det},
        "search": {"pass": not wrong, **search},
        "empty": {"pass": not empty["false_hits"], **empty},
    }
    summary["pass"] = all(summary[k]["pass"] for k in ("detection", "search", "empty"))

    for d in det:
        ok = not d["missed"] and d["mean_mm"] <= DETECT_MEAN_MM and d["max_mm"] <= DETECT_MAX_MM
        print(f"detection {'PASS' if ok else 'FAIL'}  {d['station']}  {d['spawns'] - len(d['missed'])}/{d['spawns']} "
              f"detected  error mean {d['mean_mm']} mm  p95 {d['p95_mm']} mm  max {d['max_mm']} mm")
    print(f"search    {'PASS' if not wrong else 'FAIL'}  {search['right']}/{n_search} found exactly one block at the "
          f"right station  error {search['error_mm']}" + (f"  wrong: {wrong[:5]}" if wrong else ""))
    print(f"empty     {'PASS' if not empty['false_hits'] else 'FAIL'}  {n_empty - len(empty['false_hits'])}/{n_empty} "
          f"searches with no block reported no block" + (f"  false: {empty['false_hits'][:5]}" if empty["false_hits"] else ""))
    print(f"overall   {'PASS' if summary['pass'] else 'FAIL'}  ({summary['seconds']} s)")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, indent=2) + "\n")
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
