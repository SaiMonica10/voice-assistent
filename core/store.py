"""
core/store.py — state that survives restarts, in one SQLite file (DB_PATH).

Holds:
  • the conversation history (so JARVIS remembers the chat after a restart)
  • which calendar events were already announced today (so reminders
    aren't repeated after a restart)

The standard library's sqlite3 is all it needs. One connection is shared by
every thread, guarded by a lock. Use get_store() for the process-wide store.
"""

import json
import logging
import sqlite3
import threading
from datetime import date, timedelta
from pathlib import Path

import config

log = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    position INTEGER PRIMARY KEY,
    data     TEXT NOT NULL          -- one chat message as JSON
);
CREATE TABLE IF NOT EXISTS announced (
    event_id TEXT NOT NULL,
    day      TEXT NOT NULL,         -- YYYY-MM-DD
    PRIMARY KEY (event_id, day)
);
"""


class Store:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")   # safe if the process dies mid-write
        self._db.executescript(_SCHEMA)
        self._lock = threading.Lock()

    # ─── Conversation history ─────────────────────────────────────────────────
    def load_history(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT data FROM messages ORDER BY position").fetchall()
        try:
            history = [json.loads(data) for (data,) in rows]
        except json.JSONDecodeError:
            log.warning("⚠️  Saved conversation history was unreadable; starting fresh.", exc_info=True)
            return []
        # A valid history always starts with a user message (see Agent._trim_history)
        return history if not history or history[0].get("role") == "user" else []

    def save_history(self, history: list[dict]):
        """Replace the saved history with this one (it is small: a few turns)."""
        with self._lock, self._db:
            self._db.execute("DELETE FROM messages")
            self._db.executemany(
                "INSERT INTO messages (position, data) VALUES (?, ?)",
                [(i, json.dumps(m, ensure_ascii=False)) for i, m in enumerate(history)],
            )

    # ─── Reminders ────────────────────────────────────────────────────────────
    def was_announced(self, event_id: str, day: str) -> bool:
        with self._lock:
            row = self._db.execute(
                "SELECT 1 FROM announced WHERE event_id = ? AND day = ?", (event_id, day)
            ).fetchone()
        return row is not None

    def mark_announced(self, event_id: str, day: str):
        cutoff = (date.fromisoformat(day) - timedelta(days=7)).isoformat()
        with self._lock, self._db:
            self._db.execute("INSERT OR IGNORE INTO announced (event_id, day) VALUES (?, ?)", (event_id, day))
            self._db.execute("DELETE FROM announced WHERE day < ?", (cutoff,))   # keep the table small

    def close(self):
        with self._lock:
            self._db.close()


_store: Store | None = None
_store_lock = threading.Lock()


def get_store() -> Store:
    """The process-wide store at config.DB_PATH, opened on first use."""
    global _store
    with _store_lock:
        if _store is None:
            _store = Store(config.DB_PATH)
        return _store
