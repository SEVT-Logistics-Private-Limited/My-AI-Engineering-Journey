"""JSON-line logs for the remote server: one object per line, for CloudWatch, ``jq`` or grep.

    {"ts":"2026-11-29T10:15:02.114Z","level":"info","event":"episode_end","room":"main","outcome":"SUCCESS",...}

Tokens are never logged; peers are logged by IP address.
"""

from __future__ import annotations

import json
import logging
import sys
import time
from typing import IO, Any

LOGGER_NAME = "pickplace.remote"
log = logging.getLogger(LOGGER_NAME)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out: dict[str, Any] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + f".{int(record.msecs):03d}Z",
            "level": record.levelname.lower(),
            "event": record.getMessage(),
        }
        for key, value in getattr(record, "fields", {}).items():
            out.setdefault(key, value)              # the three keys above are reserved
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, default=str, separators=(",", ":"))


def log_event(event: str, level: int = logging.INFO, exc_info: bool = False, **fields: Any) -> None:
    log.log(level, event, exc_info=exc_info, extra={"fields": fields})


def setup_logging(level: str | int = "INFO", stream: IO[str] | None = None) -> None:
    """Write this package's logs to ``stream`` (stderr) as JSON lines. Safe to call again."""
    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(JsonFormatter())
    log.handlers[:] = [handler]
    log.setLevel(level)
    log.propagate = False


__all__ = ["JsonFormatter", "LOGGER_NAME", "log_event", "setup_logging"]
