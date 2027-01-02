"""The test of task R3, the photos: ``python scripts/verify_photos.py``. Ends with 1 if anything failed.

1,080 random plants in 36 drives, a third of them in each kind of light. ``--runs`` (drives for each light), ``--first`` and ``--only``
as in ``verify_lanes.py``.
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
    ap.add_argument("--runs", type=int, default=12)
    ap.add_argument("--first", type=int, default=220000)
    runner.options(ap)
    a = ap.parse_args()
    runner.commit = commit
    return runner.gate("test of R3", gates.looks, {"first": a.first, "runs": a.runs}, a, a.runs >= 12)


if __name__ == "__main__":
    sys.exit(main())
