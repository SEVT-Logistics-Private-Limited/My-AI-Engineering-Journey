"""Run one command in a new world.

    python scripts/run_task.py --say "bring the blue block from the kitchen"
    python scripts/run_task.py --object RED_BLOCK --room KITCHEN --seed 12345 --stage 2

``--planner URL`` (or PLANNER_URL) asks a planner service; without it the robot's own rule planner answers.
Exit code 0: done, or correctly reported or refused. 1: a safe stop.
"""

from __future__ import annotations

import argparse
import os
import sys

from house_fetch.arm import TUCK
from house_fetch.command import Commander
from house_fetch.house import FETCH_ROOMS, House
from house_fetch.kit import Kit
from house_fetch.planning.client import PlannerClient


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--say", help="a sentence for the planner")
    ap.add_argument("--object", choices=("RED_BLOCK", "BLUE_BLOCK", "GREEN_BLOCK", "ANY_BLOCK"))
    ap.add_argument("--room", choices=FETCH_ROOMS)
    ap.add_argument("--seed", type=int, default=10000, help="which world (gate seeds start at 100000)")
    ap.add_argument("--stage", type=int, choices=(1, 2, 3), default=1)
    ap.add_argument("--planner", default=os.environ.get("PLANNER_URL"))
    args = ap.parse_args()
    if bool(args.say) == bool(args.object and args.room):
        ap.error("give --say, or --object with --room")
    kit = Kit(House.load())
    c = Commander(kit, PlannerClient(args.planner), lambda e: print("  {:<6} {:<9} {}".format(*e), flush=True))
    c.executor.use_stage(args.stage)
    surfaces = {r: kit.house.stage_surface(r, min(args.stage, 2)).name for r in FETCH_ROOMS}
    blocks = kit.world.reset(args.seed, surfaces, arm=TUCK)
    c.executor.new_world()
    print("world", args.seed, ", ".join(f"{p.block} on {p.surface}" for p in blocks))
    out = c.say(args.say) if args.say else c.fetch(args.object, args.room)
    print(f"{out.kind}: {out.message}" + (f" [{out.label or out.code}]" if out.label or out.code else "")
          + (f"  ({out.seconds:.0f} s of robot time)" if out.seconds else ""))
    return int(out.kind == "stopped")


if __name__ == "__main__":
    sys.exit(main())
