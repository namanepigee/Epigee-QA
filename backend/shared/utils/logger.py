"""JSON-line logger. Every line goes to backend/logs/backend.log (the terminal stays quiet unless LOG_TO_CONSOLE=true)."""
from __future__ import annotations

import json
import sys
import threading
from datetime import datetime, timezone
from typing import Any

from shared.config import BACKEND_DIR, env

LOG_DIR = BACKEND_DIR / "logs"
LOG_FILE = LOG_DIR / "backend.log"
MAX_BYTES = 5 * 1024 * 1024
_WEIGHTS = {"debug": 0, "info": 1, "warn": 2, "error": 3}
_lock = threading.Lock()


def _append(line: str) -> None:
    try:
        with _lock:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            if LOG_FILE.exists() and LOG_FILE.stat().st_size > MAX_BYTES:
                LOG_FILE.replace(LOG_DIR / "backend.previous.log")
            with LOG_FILE.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
    except OSError:
        pass  # logging to file must never break the app


class Logger:
    def __init__(self, level: str = "info"):
        self.level = level if level in _WEIGHTS else "info"

    def _log(self, level: str, message: str, meta: Any = None) -> None:
        if _WEIGHTS[level] < _WEIGHTS[self.level]:
            return
        entry: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": level.upper(),
            "message": message,
        }
        if meta is not None:
            entry["meta"] = meta
        line = json.dumps(entry, default=str, ensure_ascii=False)
        _append(line)
        if env.LOG_TO_CONSOLE:
            print(line, file=sys.stderr if level in ("warn", "error") else sys.stdout, flush=True)

    def debug(self, message: str, meta: Any = None) -> None:
        self._log("debug", message, meta)

    def info(self, message: str, meta: Any = None) -> None:
        self._log("info", message, meta)

    def warn(self, message: str, meta: Any = None) -> None:
        self._log("warn", message, meta)

    warning = warn

    def error(self, message: str, meta: Any = None) -> None:
        self._log("error", message, meta)


logger = Logger(env.LOG_LEVEL)


def install_django_logging() -> None:
    """Send Django's own messages (request lines, server errors with tracebacks) to the same file."""
    import logging

    class _FileHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            try:
                msg = record.getMessage()
                if record.exc_info:
                    import traceback
                    msg += "\n" + "".join(traceback.format_exception(*record.exc_info))
                level = "error" if record.levelno >= logging.ERROR else "warn" if record.levelno >= logging.WARNING else "debug"
                logger._log(level, f"[{record.name}] {msg}")
            except Exception:  # noqa: BLE001
                pass

    handler = _FileHandler()
    for name in ("django.request", "django.server", "django.security"):
        lg = logging.getLogger(name)
        lg.handlers = [handler]
        lg.propagate = False
        lg.setLevel(logging.DEBUG)
