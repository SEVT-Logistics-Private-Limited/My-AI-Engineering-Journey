"""Gate T: 300 sessions of a difficult visitor at the page. Exit code 1 if anything failed.

    python scripts/tester_gate.py --first N
    python scripts/tester_gate.py --url http://localhost:8124 --runs 20      with a planner service instead of the robot's own rules

What each session does and checks is in ``src/house_fetch/tester.py``.
"""

from __future__ import annotations

import argparse
import sys

from house_fetch import runner, tester


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=300)
    ap.add_argument("--first", type=int, default=155000)
    ap.add_argument("--url", help="a Plan Spec v3 planner")
    runner.options(ap)
    a = ap.parse_args()
    return runner.gate("gate T", tester.gate, {"first": a.first, "runs": a.runs, "planner_url": a.url}, a, a.runs >= 300)


if __name__ == "__main__":
    sys.exit(main())
