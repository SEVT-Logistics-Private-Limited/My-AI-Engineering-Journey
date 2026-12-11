"""Joint-limit audit: how far joint 1 (base) and joint 7 (wrist) stray at today's front box.

    python scripts/limit_audit.py                      # 300 episodes per condition, tuning seeds 10000+
    python scripts/limit_audit.py --episodes 20        # quick look

Runs the live release controllers unchanged (config/default.yaml of the live project, release switches on,
camera mode) and records joint 1 and joint 7 after every physics step. A station at angle theta needs joint 1 to
reach theta plus the largest excursion seen here, so the back stations' angle is

    166 deg (the Panda's joint-1 limit) - 8 deg (safety margin) - largest |joint 1|, rounded down to 5 deg.

Conditions: learned pick + scripted place (the release place) and the fully learned controller (measured in
Phase 6 as an extra condition), each with the cube flat and turned up to +-45 deg (the start rule turns it at
random). Every episode outcome is reported too: a failed episode would mean the audit measured a motion the
release never makes.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

LIVE = Path(__file__).resolve().parents[2] / "vision-rl-pickplace"
TUNING_SEED = 10000
PANDA_LIMIT_DEG = 166.0             # the real Franka Panda's joint 1 and joint 7 (+-2.8973 rad); PyBullet's URDF allows 170
LIMIT_MARGIN_DEG = 8.0
ROUND_TO_DEG = 5.0
CONDITIONS = {                       # name: (controller, random_yaw)
    "hybrid-camera": ("hybrid", False),
    "hybrid-camera-rotated": ("hybrid", True),
    "learned-camera": ("learned", False),
    "learned-camera-rotated": ("learned", True),
}


def _live_evaluate():
    """The live evaluation script, imported as a module (it is a script, not part of the package)."""
    spec = importlib.util.spec_from_file_location("live_evaluate", LIVE / "scripts" / "evaluate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_condition(name: str, episodes: int, seed: int) -> dict:
    import numpy as np
    import pybullet as p

    from pickplace import sim
    from pickplace.config import load_config, project_path

    controller, random_yaw = CONDITIONS[name]
    stats = {"j1_min": math.inf, "j1_max": -math.inf, "j7_min": math.inf, "j7_max": -math.inf, "ticks": 0}
    original_step = sim.Scene.step

    def recording_step(self, n: int = 1):         # audit only: wraps the live method in this process
        original_step(self, n)
        q1 = p.getJointState(self.robot_id, sim.ARM_JOINTS[0], physicsClientId=self.client)[0]
        q7 = p.getJointState(self.robot_id, sim.ARM_JOINTS[6], physicsClientId=self.client)[0]
        stats["j1_min"], stats["j1_max"] = min(stats["j1_min"], q1), max(stats["j1_max"], q1)
        stats["j7_min"], stats["j7_max"] = min(stats["j7_min"], q7), max(stats["j7_max"], q7)
        stats["ticks"] += 1

    sim.Scene.step = recording_step
    ev = _live_evaluate()
    cfg = load_config()
    lift, place = str(project_path(ev.DEFAULT_MODELS["lift"])), str(project_path(ev.DEFAULT_MODELS["place_skill"]))
    t0 = time.time()
    with contextlib.redirect_stdout(io.StringIO()):          # the live evaluators print per-episode notes
        if controller == "hybrid":
            records = ev.evaluate_place_hybrid(cfg, lift, "perception", episodes, seed, None, False, random_yaw)
        else:
            records = ev.evaluate_place_learned(cfg, lift, place, "perception", episodes, seed, None, False,
                                                random_yaw)
    outcomes: dict[str, int] = {}
    for r in records:
        outcomes[r["outcome"]] = outcomes.get(r["outcome"], 0) + 1
    deg = {k: math.degrees(v) for k, v in stats.items() if k != "ticks"}
    return {"condition": name, "episodes": episodes, "seed": seed, "seconds": round(time.time() - t0, 1),
            "ticks": stats["ticks"], "outcomes": outcomes, **{k: round(v, 3) for k, v in deg.items()},
            "j1_excursion": round(max(abs(deg["j1_min"]), abs(deg["j1_max"])), 3)}


def back_station_angle(excursion_deg: float, limit_deg: float) -> float:
    """The largest station angle that keeps joint 1 inside its limit minus the margin, rounded down to 5 deg."""
    return math.floor((limit_deg - LIMIT_MARGIN_DEG - excursion_deg) / ROUND_TO_DEG) * ROUND_TO_DEG


def joint_limits_deg() -> tuple[tuple[float, float], tuple[float, float]]:
    """Joint 1 and joint 7 limits from the robot's URDF, in degrees."""
    import pybullet as p
    import pybullet_data

    from pickplace import sim
    from pickplace.config import load_config

    cfg = load_config()
    client = p.connect(p.DIRECT)
    try:
        p.setAdditionalSearchPath(pybullet_data.getDataPath(), physicsClientId=client)
        robot = p.loadURDF(cfg.robot.urdf, useFixedBase=True, physicsClientId=client)
        lim = []
        for j in (sim.ARM_JOINTS[0], sim.ARM_JOINTS[6]):
            info = p.getJointInfo(robot, j, physicsClientId=client)
            lim.append((math.degrees(info[8]), math.degrees(info[9])))
        return lim[0], lim[1]
    finally:
        p.disconnect(client)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--episodes", type=int, default=300)
    parser.add_argument("--seed", type=int, default=TUNING_SEED, help="first seed (tuning range 10000-49999)")
    parser.add_argument("--workers", type=int, default=len(CONDITIONS))
    parser.add_argument("--json", type=Path, help="also write the results here")
    args = parser.parse_args()
    if not (10000 <= args.seed and args.seed + args.episodes <= 50000):
        parser.error("the audit uses tuning seeds only (10000-49999)")

    (j1_lo, j1_hi), (j7_lo, j7_hi) = joint_limits_deg()
    with ProcessPoolExecutor(args.workers) as pool:
        results = list(pool.map(run_condition, CONDITIONS, [args.episodes] * len(CONDITIONS),
                                [args.seed] * len(CONDITIONS)))
    excursion = max(r["j1_excursion"] for r in results)
    limit = min(abs(j1_lo), j1_hi, PANDA_LIMIT_DEG)        # the stricter of the model and the real arm
    angle = back_station_angle(excursion, limit)
    print(f"URDF limits: joint 1 {j1_lo:.2f}..{j1_hi:.2f} deg, joint 7 {j7_lo:.2f}..{j7_hi:.2f} deg; "
          f"the real Panda: +-{PANDA_LIMIT_DEG:.0f} deg (used)")
    j7_lo, j7_hi = max(j7_lo, -PANDA_LIMIT_DEG), min(j7_hi, PANDA_LIMIT_DEG)
    print(f"{'condition':24s} {'episodes':>8s} {'ticks':>8s} {'joint 1 (deg)':>18s} {'joint 7 (deg)':>18s}  outcomes")
    for r in results:
        print(f"{r['condition']:24s} {r['episodes']:8d} {r['ticks']:8d} {r['j1_min']:8.2f}..{r['j1_max']:7.2f}"
              f" {r['j7_min']:8.2f}..{r['j7_max']:7.2f}  {r['outcomes']}  ({r['seconds']} s)")
    j7_margin = min(r["j7_min"] - j7_lo for r in results), min(j7_hi - r["j7_max"] for r in results)
    print(f"largest joint-1 excursion: {excursion:.2f} deg")
    print(f"back-station angle: {limit:.0f} - {LIMIT_MARGIN_DEG:.0f} - {excursion:.2f} = "
          f"{limit - LIMIT_MARGIN_DEG - excursion:.2f} -> {angle:.0f} deg (rounded down to {ROUND_TO_DEG:.0f})")
    print(f"joint 7 margin to its limits: {j7_margin[0]:.2f} deg (low), {j7_margin[1]:.2f} deg (high)")
    failed = {r["condition"]: r["outcomes"] for r in results if set(r["outcomes"]) != {"success"}}
    if failed:
        print(f"WARNING: not every audit episode succeeded: {failed}")
    if args.json:
        args.json.write_text(json.dumps({"results": results, "j1_limit_deg": [j1_lo, j1_hi],
                                         "j7_limit_deg": [j7_lo, j7_hi], "limit_used_deg": limit, "j1_excursion_deg": excursion,
                                         "back_station_angle_deg": angle}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
