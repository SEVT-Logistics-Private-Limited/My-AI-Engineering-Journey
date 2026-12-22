"""Record a dataset of the robot fetching blocks, in the LeRobot v2.1 layout.

    python scripts/make_dataset.py out/fetch --episodes 20                 commands, all three stages in turn
    python scripts/make_dataset.py out/fetch --episodes 20 --pictures      and what the wrist and base cameras saw (slow on a CPU)

Every episode is one typed command with new blocks. An episode that did not end in success is reported and left out, and the exit
code is 1. The dataset is read back and checked at the end. Details: docs/data.md. Needs ``pip install -e .[data]``.
"""

from __future__ import annotations

import argparse
import sys
import time

from house_fetch.data import checks, pictures
from house_fetch.data.dataset import Writer, validate
from house_fetch.data.recorder import Recorder
from house_fetch.executor import ROOM_NAMES, block_words
from house_fetch.gates import bench


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", help="a new folder")
    ap.add_argument("--episodes", type=int, default=20)
    ap.add_argument("--first", type=int, default=40000, help="seed of the first episode (tuning seeds: 10000 to 49999)")
    ap.add_argument("--stage", type=int, choices=(1, 2, 3), help="one stage only")
    ap.add_argument("--pictures", action="store_true")
    a = ap.parse_args()
    if a.episodes < 1:
        ap.error("--episodes must be at least 1")
    if not (10000 <= a.first and a.first + a.episodes <= 50000):
        ap.error("seeds from 50000 up are kept for the gates")
    b, out, left_out, t0 = bench(), Writer(a.folder), 0, time.monotonic()
    for seed in range(a.first, a.first + a.episodes):
        stage = a.stage or 1 + seed % 3
        rng = checks.start(b, seed, stage)
        p = b.kit.world.placements[int(rng.integers(3))]
        text = f"bring the {block_words(p.block)} from {ROOM_NAMES[p.room]}"
        rec = Recorder(b.kit)
        rec.begin(text)
        end = b.commander.say(text)
        ep = rec.end({"seed": seed, "stage": stage, "source": "robot", "outcome": end.kind, "label": end.label})
        if end.ok:
            out.add(ep)
        else:
            left_out += 1
        note = "" if end.ok else f"  LEFT OUT: {end.message}"
        print(f"seed {seed}  stage {stage}  {text:<44} {end.kind:<10}{len(ep):>6} frames{note}", flush=True)
    root = out.close()
    if a.pictures:
        print("drawing the pictures from the replays ...", flush=True)
        pictures.add(root, b.kit)
    n = validate(root)
    print(f"{n['episodes']} episodes, {n['frames']} frames, {n['tasks']} different commands in {root}: read back and checked"
          f" ({time.monotonic() - t0:.0f} s)" + (f"; {left_out} left out" if left_out else ""))
    return 1 if left_out else 0


if __name__ == "__main__":
    sys.exit(main())
