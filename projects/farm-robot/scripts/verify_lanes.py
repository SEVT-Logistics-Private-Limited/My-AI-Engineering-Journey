"""Gate G1, driving the lanes: ``python scripts/verify_lanes.py``. Ends with 1 if anything failed.

``--runs`` makes it smaller for a quick check (that is not the gate); ``--first`` chooses fresh seeds for a rerun after a failure, or
practice seeds (10000 to 49999); ``--only`` picks conditions by name.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")

from house_fetch import runner  # noqa: E402

from farm_robot import gates  # noqa: E402

PROJECT = Path(__file__).resolve().parents[1]


def commit() -> str:
    """House Fetch's runner looks for local changes in its own folder only. Here both count: this robot drives with its code."""
    def git(*what: str) -> str:
        return subprocess.run(["git", *what], cwd=PROJECT, capture_output=True, text=True, check=True).stdout.strip()
    dirty = git("status", "--porcelain", "--", "src", "scripts", "config", "../house-fetch")
    return git("rev-parse", "--short", "HEAD") + (" with local changes" if dirty else "")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=300)
    ap.add_argument("--first", type=int, default=200000)
    runner.options(ap)
    a = ap.parse_args()
    runner.commit = commit
    return runner.gate("gate G1", gates.lanes, {"first": a.first, "runs": a.runs}, a, a.runs >= 300)


if __name__ == "__main__":
    sys.exit(main())
