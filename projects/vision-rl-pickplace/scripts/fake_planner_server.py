"""Serve the fake planner with the real planner's API, for local runs (default port 8100).

    python scripts/fake_planner_server.py
    PLANNER_URL=http://localhost:8100 python scripts/serve_remote.py
"""

from __future__ import annotations

import argparse

import uvicorn

from pickplace.planning.fake_server import create_fake_planner_app


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8100)
    args = ap.parse_args()
    uvicorn.run(create_fake_planner_app(), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
