"""SQLite connection management."""

import sqlite3
from pathlib import Path

from config import settings

_db_path: str = settings.database_path


def get_db_path() -> str:
    """Return the configured database path."""
    return _db_path


def get_connection() -> sqlite3.Connection:
    """Create and return a new SQLite connection with WAL mode and foreign keys enabled."""
    db_path = get_db_path()
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn
