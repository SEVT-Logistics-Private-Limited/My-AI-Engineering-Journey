"""Phase 2 gate: the equivalence tests E0, E-IK, E2-free, E1 and E2.

    python scripts/equivalence.py --json docs/data/phase2_equivalence.json      # the gate: 300 episodes, 1,000 IK targets
    python scripts/equivalence.py --episodes 20 --targets 100 --seed 10000      # a quick look on tuning seeds

    E0       no reused live module calls PyBullet outside scene / controller / camera          0 found
    E-IK     1,000 reachable targets per station: joint 1 = front + theta, joints 2-7 equal     within 1e-4 rad
    E2-free  the controller's own motion per station vs the front, contact-free (diagnostic)    within 1 mm, 0 contacts
    E1       station env at 0 deg vs the live env, release controller (camera), same seeds      bit-identical
    E2       the same seeds at A-D vs the live front box (ground truth), cube flat and turned,   same outcome and success,
             ABCD pick (live supervised pick + narrow-hold check, docs/failures.md F2)           every seed

E2 also reports how far the station-frame motion strays (path and final cube position): the live robot model's
wrist rubs on itself (a permanent panda_link7 - panda_hand contact) and PyBullet resolves that friction along
world-aligned axes, so the physics is not exactly the same in every direction (docs/design.md, D6). E2-free shows
the adapters themselves are exact once that one contact is switched off.

Exit status 0 only if every gate passes.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from pickplace_abcd import equivalence as E
from pickplace_abcd.boundary import scan
from pickplace_abcd.stations import load_layout

GATE_SEEDS = (50000, 90000)
TUNING_SEEDS = (10000, 50000)


def conditions(layout) -> list[E.Condition]:
    conds = [E.Condition("e1-live", "live", "FRONT", "perception"),
             E.Condition("e1-front", "station", "FRONT", "perception")]
    for rot in (False, True):
        sfx = "-rotated" if rot else ""
        conds.append(E.Condition(f"e2-front{sfx}", "live", "FRONT", "ground_truth", rot, loop="abcd"))
        conds += [E.Condition(f"e2-{n}{sfx}", "station", n, "ground_truth", rot, loop="abcd") for n in layout.names]
    return conds


def _job(kind: str, arg, episodes: int, targets: int, seed: int, angles: list[float]):
    if kind == "run":
        return E.run_condition(arg, episodes, seed)
    if kind == "eik":
        return E.ik_equivalence(angles, targets, seed)
    if kind == "free":
        return E.free_motion_equivalence(angles, max(1, targets // 10), seed, contact_free=arg)
    raise ValueError(kind)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--episodes", type=int, default=300)
    parser.add_argument("--targets", type=int, default=1000, help="E-IK targets per station (E2-free uses a tenth)")
    parser.add_argument("--seed", type=int, default=GATE_SEEDS[0], help="first seed (gates 50000-89999)")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--json", type=Path, help="also write the summary here")
    args = parser.parse_args()
    in_range = [lo <= args.seed and args.seed + args.episodes <= hi for lo, hi in (GATE_SEEDS, TUNING_SEEDS)]
    if not any(in_range):
        parser.error("seeds must lie inside the gate range (50000-89999) or the tuning range (10000-49999)")

    layout = load_layout()
    angles = [s.angle_deg for s in layout.stations]
    t0 = time.time()
    e0 = scan()
    jobs = [("eik", None), ("free", True), ("free", False)] + [("run", c) for c in conditions(layout)]
    with ProcessPoolExecutor(args.workers) as pool:
        futures = [pool.submit(_job, k, a, args.episodes, args.targets, args.seed, angles) for k, a in jobs]
        results = [f.result() for f in futures]
    eik, free_on, free_off, runs = results[0], results[1], results[2], {r["condition"]: r for r in results[3:]}

    summary: dict = {"seed": args.seed, "episodes": args.episodes, "ik_targets": args.targets,
                     "stations": {s.name: s.angle_deg for s in layout.stations}, "gates": {}}
    gates = summary["gates"]
    gates["E0"] = {"pass": e0.clean, "reached": list(e0.reached), "bypasses": list(e0.bypasses),
                   "own_bypasses": list(e0.own_bypasses)}
    gates["E-IK"] = {"pass": all(r.passed for r in eik), "tol_rad": E.E_IK_TOL,
                     "stations": [r.__dict__ for r in eik]}
    gates["E2-free"] = {"pass": E.free_motion_passed(free_on), "tol_m": E.E2_PATH_TOL,
                        "contact_free": free_on, "live_contacts_for_contrast": free_off}
    e1 = E.compare_identical(runs["e1-live"], runs["e1-front"])
    gates["E1"] = {"pass": e1["identical"] == args.episodes, **e1,
                   "outcomes": {k: E.outcomes(runs[k]) for k in ("e1-live", "e1-front")}}
    e2 = {}
    for rot in ("", "-rotated"):
        ref = runs[f"e2-front{rot}"]
        e2[f"front{rot}"] = {"outcomes": E.outcomes(ref), "recoveries": E.recovery_counts(ref)}
        for n in layout.names:
            run = runs[f"e2-{n}{rot}"]
            e2[f"{n}{rot}"] = {"outcomes": E.outcomes(run), "recoveries": E.recovery_counts(run),
                               **E.compare_rotated(ref, run)}
    for v in e2.values():
        v["pass"] = v["outcomes"].get("success", 0) == args.episodes and \
            v.get("same_outcome", args.episodes) == args.episodes
    gates["E2"] = {"pass": all(v["pass"] for v in e2.values()), "runs": e2}
    summary["seconds"] = round(time.time() - t0, 1)
    summary["run_seconds"] = {k: r["seconds"] for k, r in runs.items()}
    summary["pass"] = all(g["pass"] for g in gates.values())

    print(f"E0       {'PASS' if e0.clean else 'FAIL'}  {len(e0.reached)} live modules reached; PyBullet outside "
          f"scene/controller/camera: {list(e0.bypasses) or 'none'}; in this project outside the adapters: "
          f"{list(e0.own_bypasses) or 'none'}")
    for r in eik:
        print(f"E-IK     {'PASS' if r.passed else 'FAIL'}  {r.angle_deg:7.1f} deg  {r.targets} targets "
              f"({r.unreachable_skipped} unreachable skipped)  joint 1 err {r.max_joint1_error:.2e}  "
              f"joints 2-7 err {r.max_other_error:.2e} rad")
    for name, s in free_on["stations"].items():
        off = free_off["stations"][name]["max_hand_m"]
        ok = s['max_hand_m'] <= E.E2_PATH_TOL and s['contact_ticks'] == 0 and s['ticks'] == free_on['ticks']
        print(f"E2-free  {'PASS' if ok else 'FAIL'}  {float(name):7.1f} deg  {s['ticks']} ticks  "
              f"contact ticks {s['contact_ticks']} (front {free_on['front_contact_ticks']})  "
              f"max hand deviation {1000 * s['max_hand_m']:.3f} mm (contacts on: {1000 * off:.1f} mm)")
    print(f"E1       {'PASS' if gates['E1']['pass'] else 'FAIL'}  {e1['identical']}/{e1['episodes']} episodes "
          f"bit-identical  outcomes live {gates['E1']['outcomes']['e1-live']} station {gates['E1']['outcomes']['e1-front']}")
    for k, v in e2.items():
        verdict = 'PASS' if v['pass'] else 'FAIL'
        if "same_outcome" not in v:
            print(f"E2       {verdict}  {k:20s} (reference) outcomes {v['outcomes']}  pick recoveries {v['recoveries']}")
            continue
        print(f"E2       {verdict}  {k:20s} same outcome {v['same_outcome']}/{v['episodes']}  outcomes {v['outcomes']}  "
              f"pick recoveries {v['recoveries']}  final cube dev mm {v['final_cube_mm']}  "
              f"cube path dev mm {v['cube_path_mm']}")
    print(f"overall  {'PASS' if summary['pass'] else 'FAIL'}  ({summary['seconds']} s)")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, indent=2, default=float) + "\n")
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
