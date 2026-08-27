"""SQLite connection handling and schema setup."""

import os
import sqlite3
from pathlib import Path

DEFAULT_DB_PATH = Path.home() / ".local" / "share" / "habittracker" / "habits.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS habits (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS completions (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    habit_id  INTEGER NOT NULL REFERENCES habits(id) ON DELETE CASCADE,
    done_on   TEXT NOT NULL,
    UNIQUE (habit_id, done_on)
);

CREATE INDEX IF NOT EXISTS completions_by_habit ON completions (habit_id, done_on);
"""


def resolve_db_path(path=None):
    """Pick the database location: explicit arg, then env var, then default."""
    if path:
        return Path(path).expanduser()
    env = os.environ.get("HABITTRACKER_DB")
    if env:
        return Path(env).expanduser()
    return DEFAULT_DB_PATH


def connect(path=None):
    """Open a connection and make sure the schema exists."""
    db_path = resolve_db_path(path)
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    conn.commit()
    return conn
