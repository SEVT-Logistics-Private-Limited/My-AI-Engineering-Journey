"""Put the parts of a gate that ran on several machines together: ``python scripts/merge_gate.py part1.json part2.json --out s3.json``.

The parts come from ``--part 1/2 --out part1.json`` and so on. Exit code 1 if a run failed or anything is missing.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from house_fetch import runner


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("parts", nargs="+", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    d = runner.merge([json.loads(p.read_text()) for p in a.parts])
    print(f"{d['gate']}, commit {d['commit']}, {d['parts']} parts\n$ python {' '.join(d['command'])}")
    for c in d["conditions"]:
        print(f"{c['name']:<34} {c['runs'] - len(c['failures'])}/{c['runs']}  seeds {c['seeds'][0]}-{c['seeds'][1]}")
        for f in c["failures"]:
            print(f"  FAILED seed {f['seed']}: {f['label']}: {f['why']}")
    failed = sum(len(c["failures"]) for c in d["conditions"])
    verdict = "FAILED" if failed else "PASSED" if d["whole"] else runner.SMALLER
    print(f"{verdict}: {sum(c['runs'] for c in d['conditions'])} runs, {failed} failures")
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(d, indent=1) + "\n")
    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main())
