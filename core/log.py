"""
core/log.py — logging setup. Call setup() once at startup (server.py does).

Every module logs through its own logger:

    import logging
    log = logging.getLogger(__name__)
    log.info("Opened Spotify.")

Output goes to two places:
  • the console: just the message, as before
  • LOG_FILE (default logs/jarvis.log): timestamp, level, module and full
    tracebacks, rotated at 1 MB with 5 old files kept, so a failure
    can be traced after the fact
"""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import config

_configured = False


class _ConsoleFormatter(logging.Formatter):
    """Just the message: tracebacks go to the log file, not the terminal."""

    def format(self, record: logging.LogRecord) -> str:
        return record.getMessage()


def setup(level: str | None = None, log_file: str | None = None):
    global _configured
    if _configured:
        return
    level = (level or config.LOG_LEVEL).upper()
    log_file = config.LOG_FILE if log_file is None else log_file

    root = logging.getLogger()
    root.setLevel(level)

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(_ConsoleFormatter())
    root.addHandler(console)

    if log_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(log_file, maxBytes=1_000_000, backupCount=5, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
        root.addHandler(file_handler)

    # Third-party libraries are chatty at INFO; keep them to warnings
    for noisy in ("httpx", "httpcore", "openai", "urllib3", "googleapiclient", "primp", "ddgs"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    _configured = True
