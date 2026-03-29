"""SQLite schema migrations — creates all tables on startup."""

from db.connection import get_connection

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS pdfs (
    id                TEXT PRIMARY KEY,
    filename          TEXT NOT NULL,
    title             TEXT,
    upload_at         TEXT NOT NULL,
    total_pages       INTEGER NOT NULL,
    file_size_bytes   INTEGER DEFAULT 0,
    indexed           INTEGER DEFAULT 0,
    index_status      TEXT DEFAULT 'pending',
    indexed_at        TEXT,
    index_chunk_count INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS bookmarks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    pdf_id      TEXT NOT NULL,
    page        INTEGER NOT NULL,
    note        TEXT,
    created_at  TEXT NOT NULL,
    FOREIGN KEY (pdf_id) REFERENCES pdfs(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_bookmarks_pdf ON bookmarks(pdf_id);

CREATE TABLE IF NOT EXISTS chat_history (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    pdf_id        TEXT NOT NULL,
    session_id    TEXT,
    message_id    TEXT,
    role          TEXT DEFAULT 'user',
    content       TEXT NOT NULL,
    page          INTEGER,
    question      TEXT,
    answer        TEXT,
    source_pages  TEXT,
    tokens_used   INTEGER DEFAULT 0,
    cost_usd      REAL DEFAULT 0,
    model         TEXT,
    created_at    TEXT NOT NULL,
    FOREIGN KEY (pdf_id) REFERENCES pdfs(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chat_pdf ON chat_history(pdf_id);

CREATE TABLE IF NOT EXISTS cost_log (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    date             TEXT NOT NULL,
    input_tokens     INTEGER NOT NULL DEFAULT 0,
    output_tokens    INTEGER NOT NULL DEFAULT 0,
    embedding_tokens INTEGER NOT NULL DEFAULT 0,
    model            TEXT NOT NULL,
    cost_usd         REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cost_date ON cost_log(date);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def run_migrations() -> None:
    """Execute all schema migrations."""
    conn = get_connection()
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
    finally:
        conn.close()
