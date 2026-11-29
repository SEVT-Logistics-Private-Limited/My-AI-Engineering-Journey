"""Serve the simulation to browsers: drive the arm with keyboard, touch or gamepad.

    python scripts/serve_remote.py --task place                                         # this computer only
    TELEOP_TOKEN=<secret> python scripts/serve_remote.py --task place --host 0.0.0.0    # phone, same Wi-Fi
    python scripts/serve_remote.py --task place --host 0.0.0.0 --public                 # no token, turn limits

Then open the printed link. The token is read only from the environment
variable named by ``remote.token_env`` (TELEOP_TOKEN), never from a flag, which
other users of the machine could see in the process list. Generate one with
    python -c "import secrets; print(secrets.token_urlsafe(24))"
The printed link carries it after ``#``, so it never reaches a server log.
"""

from __future__ import annotations

import argparse
import os
import socket
import sys

from pickplace.config import load_config
from pickplace.remote.logs import setup_logging
from pickplace.remote.server import WS_MAX_SIZE, check_exposure, create_app, is_loopback
from pickplace.teleop import SIMS


def lan_address() -> str | None:
    """This machine's address on the local network (no packets are sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return None


def running_in_wsl(version_file: str = "/proc/version") -> bool:
    """Windows Subsystem for Linux: its addresses are private to this computer."""
    try:
        with open(version_file, encoding="utf-8") as f:
            return "microsoft" in f.read().lower()
    except OSError:
        return False


def links(host: str, port: int, token: str | None) -> list[str]:
    hosts = [host]
    if host in ("0.0.0.0", "::"):
        hosts = ["127.0.0.1"] + ([ip] if (ip := lan_address()) else [])
    suffix = f"/#token={token}" if token else "/"
    return [f"http://{'[' + h + ']' if ':' in h else h}:{port}{suffix}" for h in hosts]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--task", choices=sorted(SIMS), default="place",
                        help="place: pick the cube up and set it on the goal; lift: pick it up")
    parser.add_argument("--host", default=None, help="bind address (default: remote.host, 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="default: remote.port (8000)")
    parser.add_argument("--config", default=None, help="YAML config (default: config/default.yaml)")
    parser.add_argument("--public", action="store_true",
                        help="no token needed: a waiting room, turn limits and max_sessions keep it fair")
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args()

    cfg = load_config(args.config)
    host = args.host or cfg.remote.host
    port = args.port or cfg.remote.port
    public = args.public or cfg.remote.public
    token = os.environ.get(cfg.remote.token_env) or None
    try:
        check_exposure(host, token, public)
    except ValueError as exc:
        sys.exit(f"error: {exc}")

    import uvicorn  # after the checks, so a refused start is instant

    setup_logging(args.log_level)
    app = create_app(cfg, task=args.task, token=token, public=public)
    mode = "public mode (turn limits on)" if public else ("token required" if token else "no token: this computer only")
    print(f"\nPick-and-place remote control ({args.task}), {mode}. Open:", flush=True)
    for link in links(host, port, token):
        print(f"  {link}", flush=True)
    if not is_loopback(host):
        print("Anyone who can reach this address and has the link can control the arm.", flush=True)
        if running_in_wsl():
            print("Note: this is WSL, so the address above works only on this computer, not from a phone.\n"
                  "For a phone or a friend, run a tunnel in a second terminal (the server can stay on 127.0.0.1):\n"
                  "  cloudflared tunnel --protocol http2 --url http://localhost:8000", flush=True)
    print(flush=True)
    # One uvicorn worker: every simulation is already its own process.
    uvicorn.run(app, host=host, port=port, workers=1, ws_max_size=WS_MAX_SIZE, access_log=False,
                log_level=args.log_level.lower())


if __name__ == "__main__":   # required: simulations start with multiprocessing's "spawn"
    main()
