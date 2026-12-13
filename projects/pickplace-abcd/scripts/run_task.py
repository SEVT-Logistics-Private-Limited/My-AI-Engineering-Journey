"""Run commands on the ABCD robot (camera mode, release switches on): one session, the block kept between commands.

    python scripts/run_task.py --from A --to C                       # "move the block from A to C"
    python scripts/run_task.py --instruct "move the block to station D" --start B
    python scripts/run_task.py --instruct "to C" --instruct "to the front-left station"     # one after the other
    python scripts/run_task.py --to D --planner-url http://127.0.0.1:8000   # ask a Plan Spec v2 planner service
    python scripts/run_task.py --to D --video run.mp4                        # also record it

Without ``--planner-url`` the rule planner answers. A new session puts the block at ``--start`` (default: drawn
from ``--seed``). Each command prints its outcome, where it stopped and why; the exit code is 0 only if every
command succeeded. ``--json`` writes the full records.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--instruct", action="append", default=[], help="an instruction (repeat for several)")
    ap.add_argument("--from", dest="src", help="start station letter for --to (A-D)")
    ap.add_argument("--to", help="destination station letter (A-D): 'move the block [from X] to Y'")
    ap.add_argument("--start", help="where the session puts the block (A-D; default: drawn from the seed)")
    ap.add_argument("--seed", type=int, default=10000, help="session seed (tuning range by default)")
    ap.add_argument("--planner-url", help="a Plan Spec v2 planner service (default: the rule planner)")
    ap.add_argument("--flat", action="store_true", help="the block at the live training yaw, not any yaw")
    ap.add_argument("--video", help="record an MP4 of the session (the active station's camera)")
    ap.add_argument("--json", help="write the command records here")
    args = ap.parse_args(argv)

    def station(letter: str | None) -> str | None:
        if letter is None:
            return None
        name = letter.upper() if letter.upper().startswith("STATION_") else f"STATION_{letter.upper()}"
        if name not in ("STATION_A", "STATION_B", "STATION_C", "STATION_D"):
            ap.error(f"unknown station {letter!r}")
        return name

    instructions = []
    if args.to:
        src = f"from {station(args.src)[-1]} " if args.src else ""
        instructions.append(f"move the block {src}to station {station(args.to)[-1]}")
    instructions += args.instruct          # --to first, then each --instruct in order
    if not instructions:
        ap.error("give --instruct or --to")
    start = station(args.start) or (station(args.src) if args.src else None)

    from pickplace.config import load_config, project_path

    from pickplace_abcd.env import StationPickPlaceEnv
    from pickplace_abcd.equivalence import live_evaluate
    from pickplace_abcd.executor import ABCDExecutor
    from pickplace_abcd.planning.client import PlannerClient

    cfg = load_config()
    if not (cfg.rl.pick_recovery and cfg.rl.align_wrist and cfg.perception.occlusion_check):
        raise SystemExit("the release switches (pick_recovery, align_wrist, occlusion_check) must be on")
    ev = live_evaluate()
    lift = ev._load_policy(cfg, str(project_path(ev.DEFAULT_MODELS["lift"])))
    env = StationPickPlaceEnv(cfg, station="STATION_A", obs_source="perception",
                              object_yaw_range=None if args.flat else cfg.object.yaw_range)
    frames: list = []
    on_step = (lambda: frames.append(env.camera.capture().rgb)) if args.video else None
    records, ok = [], True
    with PlannerClient(args.planner_url) as planner:
        if args.planner_url and not planner.healthy():
            print(f"warning: {args.planner_url}/healthz is not a healthy v2 planner; the rule planner will answer")
        ex = ABCDExecutor(env, lift, planner, on_step=on_step)
        try:
            print(f"session seed {args.seed}: the block starts at {ex.new_session(args.seed, start)}")
            for k, text in enumerate(instructions):
                r = ex.command(text, args.seed + k)
                ok &= r.ok
                why = "" if r.ok else f"  [{r.outcome} at {r.phase}] {r.reason}"
                print(f"{text!r}: {'done' if r.ok else 'STOPPED'} in {r.seconds:.1f} s  (block seen at {r.found_at}, "
                      f"plan from {r.answer_source or '-'}{', code ' + r.error_code if r.error_code else ''}){why}")
                if r.answer_detail:
                    print(f"  planner not used: {r.answer_detail}")
                records.append(r.to_dict())
        finally:
            env.close()
            if args.video and frames:
                from pickplace.video import save_video
                fps = round(1 / (cfg.sim.time_step * cfg.sim.control_substeps))
                print(f"video: {save_video(frames, args.video, fps)} ({len(frames)} frames)")
    if args.json:
        Path(args.json).write_text(json.dumps(records, indent=1, default=str))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
