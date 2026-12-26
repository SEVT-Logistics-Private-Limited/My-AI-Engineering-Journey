"""The joint tests with the planner side. Exit code 1 if anything failed.

    python scripts/planner_gate.py --rehearse --per-pair 2 --per-kind 2           the reference planner behind real HTTP, tuning seeds
    python scripts/planner_gate.py --url https://... --key <release commit>       J2: 100 shared cases, 1,200 fetches, 144 refusals
    python scripts/planner_gate.py --test J3 --url https://... --key <commit>     J3, for the model reader
    python scripts/planner_gate.py ... --stage 3 --first 153000                   once more on the final robot

The key is the planner's frozen release commit: the sentences are drawn with it, so nobody can have seen them before.
``--exclude FILE`` (repeatable) leaves out sentences the planner side already used. What each run checks is in
``src/house_fetch/joint.py``.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from house_fetch import joint, runner
from house_fetch.planning import sentences

FIRST = {"J2": 111000, "J3": 113000}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--test", choices=sorted(FIRST), default="J2")
    ap.add_argument("--url", default=os.environ.get("PLANNER_URL"))
    ap.add_argument("--key", help="the planner's release commit (40 letters and digits)")
    ap.add_argument("--rehearse", action="store_true", help="use the reference planner on this computer")
    ap.add_argument("--stage", type=int, choices=(1, 2, 3), default=1)
    ap.add_argument("--first", type=int, help="first seed")
    ap.add_argument("--per-pair", type=int, default=sentences.PER_PAIR)
    ap.add_argument("--per-kind", type=int, default=sentences.PER_KIND)
    ap.add_argument("--exclude", type=Path, action="append", default=[])
    runner.options(ap)
    a = ap.parse_args()
    url, key, server = a.url, a.key or "", None
    if a.rehearse:
        if a.url or a.key:
            ap.error("--rehearse brings its own planner and key")
        (url, server), key = joint.stand_in(), "rehearsal"
    elif not url or not re.fullmatch(r"[0-9a-f]{40}", key):
        ap.error("give --url and --key (the release's full commit), or --rehearse")
    first = a.first if a.first is not None else 40000 if a.rehearse else FIRST[a.test]
    health = joint.awake(url)
    if not health:
        print(f"no healthy v3 planner at {url}/healthz")
        return 1
    used = tuple(x for f in a.exclude for x in joint.read_sentences(f))
    given = {"url": url, "key": key, "first": first, "stage": a.stage, "per_pair": a.per_pair, "per_kind": a.per_kind, "exclude": used}
    drawn = sentences.digest([*sentences.fetches(key, a.per_pair, used), *sentences.refusals(key, a.per_kind, used)])
    print(f"planner {health.get('planner_version')} ({health.get('reader')} reader), key {key}, "
          f"{len(used)} sentences left out, sentences {drawn}")
    full = not a.rehearse and a.per_pair >= sentences.PER_PAIR and a.per_kind >= sentences.PER_KIND
    try:
        return runner.gate("rehearsal" if a.rehearse else a.test, joint.conditions, given, a, full)
    finally:
        if server:
            server.terminate()


if __name__ == "__main__":
    sys.exit(main())
