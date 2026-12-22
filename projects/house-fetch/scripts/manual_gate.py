"""Gate M: 300 sessions at the manual controls by three scripted people. Exit code 1 if anything failed.

    python scripts/manual_gate.py                       gate M on the Stage 1 surfaces
    python scripts/manual_gate.py --stage 2 --first N   again on all six surfaces (gate S2)
    python scripts/manual_gate.py --stage 3 --first N   again with wheels that slip (gate S3)

What each session checks is in ``src/house_fetch/operators.py``.
"""

from __future__ import annotations

import argparse
import sys

from house_fetch import operators, runner


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", type=int, choices=(1, 2, 3), default=1)
    ap.add_argument("--runs", type=int, default=300)
    ap.add_argument("--first", type=int, default=110000)
    runner.options(ap)
    a = ap.parse_args()
    given = {"stage": a.stage, "first": a.first, "runs": a.runs}
    return runner.gate(f"gate M, stage {a.stage}", operators.gate, given, a, a.runs >= 300)


if __name__ == "__main__":
    sys.exit(main())
