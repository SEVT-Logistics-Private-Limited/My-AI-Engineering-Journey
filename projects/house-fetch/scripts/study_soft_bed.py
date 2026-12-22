"""R21, a study and not a gate: does fetching from the bed edge still work when the mattress gives way?

    python scripts/study_soft_bed.py [--runs 20 --first 31000]

The gates treat the bed as firm. Here it is a spring that the 50 g block sinks into by about 2, 5 and 10 mm. The robot does not
know this: it looks and grips as if the bed were firm. Each run is a whole typed command, judged like in gate S2.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter

import mujoco
import numpy as np

from house_fetch import gates, world

BED = "bed_1"
# Seconds a contact with the mattress takes to settle: longer is softer. The depths are measured, see the output.
SOFTNESS = {"firm, as in the gates": None, "sinks 2 mm": 0.0404, "sinks 5 mm": 0.0639, "sinks 10 mm": 0.0903}


def bench_on(softness: float | None) -> gates.Bench:
    made = world.build_spec

    def build(house):
        spec = made(house)
        if softness:
            g = spec.geom(BED)
            g.priority, g.solref, g.solimp = 1, [softness, 1.0], [0.5, 0.5, 0.001, 0.5, 2]
        return spec
    world.build_spec = build
    gates.bench.cache_clear()
    try:
        return gates.bench()
    finally:
        world.build_spec = made


def sunk(b: gates.Bench, seed: int) -> float:
    """How far the block lies in the mattress, in mm."""
    b.reset(seed, gates.in_use(b, BED))
    w = b.kit.world
    for _ in range(500):
        mujoco.mj_step(w.model, w.data)
    block = next(p.block for p in w.placements if p.surface == BED)
    return 1000 * (b.kit.house.surfaces[BED].height + b.kit.house.block_size / 2 - w.block_pose(block)[0][2])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--first", type=int, default=31000)
    a = ap.parse_args()
    for name, softness in SOFTNESS.items():
        depth = np.mean([sunk(bench_on(softness), a.first + k) for k in range(2)])
        results = [gates.fetch(s, surface=BED, stage=2) for s in range(a.first, a.first + a.runs)]
        good = [r for r in results if r.ok]
        again = sum(r.numbers["recovered"] for r in good)
        print(f"{name:<24}measured {depth:4.1f} mm   {len(good)}/{a.runs} fetched, {again:.0f} after a second try", flush=True)
        for why, n in Counter(f"{r.label}: {r.why}" for r in results if not r.ok).most_common(4):
            print(f"    {n} x {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
