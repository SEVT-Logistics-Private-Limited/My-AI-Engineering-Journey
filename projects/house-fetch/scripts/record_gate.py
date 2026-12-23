"""Gate R9: 300 recorded commands and 300 takeovers. Exit code 1 if anything failed.

    python scripts/record_gate.py --runs 20 --first 20000      a quick look on tuning seeds
    python scripts/record_gate.py                              the gate

What is checked is in ``src/house_fetch/data/checks.py``.
"""

from __future__ import annotations

import argparse
import sys

from house_fetch import runner
from house_fetch.data import checks


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=300)
    ap.add_argument("--first", type=int, default=140000)
    runner.options(ap)
    a = ap.parse_args()
    return runner.gate("gate R9", checks.gate, {"first": a.first, "runs": a.runs}, a, a.runs >= 300)


if __name__ == "__main__":
    sys.exit(main())
