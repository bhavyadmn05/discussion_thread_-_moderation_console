"""SQLite connection, schema and transaction helper."""

import sqlite3
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS comments (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id         TEXT    NOT NULL,
    parent_id         INTEGER REFERENCES comments(id),
    author_name       TEXT    NOT NULL,
    client_id         TEXT    NOT NULL,
    body              TEXT    NOT NULL,
    status            TEXT    NOT NULL DEFAULT 'visible'
                      CHECK (status IN ('visible', 'pending_review', 'removed')),
    ai_status         TEXT    NOT NULL DEFAULT 'pending'
                      CHECK (ai_status IN ('pending', 'clean', 'flagged', 'unchecked')),
    ai_score          REAL,
    ai_categories     TEXT,
    ai_reason         TEXT,
    ai_provider       TEXT,
    ai_attempts       INTEGER NOT NULL DEFAULT 0,
    queue_state       TEXT    CHECK (queue_state IN ('open', 'resolved')),
    queued_at         INTEGER,
    moderation_action TEXT    CHECK (moderation_action IN ('approved', 'removed')),
    moderated_at      INTEGER,
    created_at        INTEGER NOT NULL
);

-- Serves "page of children of X in thread T, ordered by (created_at, id)".
CREATE INDEX IF NOT EXISTS idx_comments_page
    ON comments (thread_id, parent_id, created_at, id);

CREATE INDEX IF NOT EXISTS idx_comments_queue
    ON comments (queue_state, queued_at);

CREATE TABLE IF NOT EXISTS reports (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    comment_id         INTEGER NOT NULL REFERENCES comments(id),
    reporter_client_id TEXT    NOT NULL,
    reason             TEXT    NOT NULL,
    created_at         INTEGER NOT NULL,
    UNIQUE (comment_id, reporter_client_id)
);

CREATE TABLE IF NOT EXISTS thread_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id  TEXT    NOT NULL,
    type       TEXT    NOT NULL,
    comment_id INTEGER,
    payload    TEXT    NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_thread ON thread_events (thread_id, id);
"""


def connect(path: str) -> sqlite3.Connection:
    # isolation_level=None: we manage transactions explicitly with BEGIN/COMMIT.
    # check_same_thread=False: the connection is only used from the event loop
    # thread, but TestClient may create it on a different thread.
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection):
    """Run a block atomically. Comment changes and their events are always
    written inside one of these, so an event can never be lost or orphaned."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")
