"""Run a release gate: ``python scripts/verify_house.py --stage 1``. Exit code 1 if anything failed.

``--runs`` and ``--long`` make it smaller for a quick check (that is not a gate); ``--only`` picks conditions by name;
``--first`` and ``--first-mixed`` choose fresh seeds for a rerun after a failure (docs/PLAN.md, seed ranges).
"""

from __future__ import annotations

import argparse
import sys

from house_fetch import gates, runner

STAGES = {1: gates.stage1, 2: gates.stage2, 3: gates.stage3}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", type=int, choices=sorted(STAGES), required=True)
    ap.add_argument("--runs", type=int, default=300)
    ap.add_argument("--long", type=int, default=3000)
    ap.add_argument("--first", type=int)
    ap.add_argument("--first-mixed", type=int)
    runner.options(ap)
    a = ap.parse_args()
    given = {"runs": a.runs, "long": a.long}
    given |= {k: v for k, v in (("first", a.first), ("first_mixed", a.first_mixed)) if v is not None}
    return runner.gate(f"gate S{a.stage}", STAGES[a.stage], given, a, a.runs >= 300 and a.long >= 3000)


if __name__ == "__main__":
    sys.exit(main())
