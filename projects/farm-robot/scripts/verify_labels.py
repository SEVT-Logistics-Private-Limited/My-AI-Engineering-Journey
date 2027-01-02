"""The part of gate G2 about labels: ``python scripts/verify_labels.py``. Ends with 1 if anything failed.

300 runs with a label that is missing, covered or exchanged, which must all be noticed, and 100 drives past 30 plants whose labels are
right. ``--runs`` (for each condition), ``--first`` and ``--only`` as in ``verify_lanes.py``.
"""

from __future__ import annotations

import argparse
import os
import sys

os.environ.setdefault("MUJOCO_GL", "egl")

from house_fetch import runner  # noqa: E402
from verify_lanes import commit  # noqa: E402

from farm_robot import gates  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=100)
    ap.add_argument("--first", type=int, default=270000)
    runner.options(ap)
    a = ap.parse_args()
    runner.commit = commit
    return runner.gate("gate G2, labels", gates.identities, {"first": a.first, "runs": a.runs}, a, a.runs >= 100)


if __name__ == "__main__":
    sys.exit(main())
