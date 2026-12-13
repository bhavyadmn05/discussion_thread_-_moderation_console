"""Data access. All SQL lives here, so every rule about comment state can be
reviewed in one place."""

import base64
import json
import sqlite3
import time

from .db import transaction

VISIBLE = "visible"
PENDING_REVIEW = "pending_review"
REMOVED = "removed"

# Every comment read includes its direct reply count, so the UI can show
# "Load N replies" without fetching the replies themselves.
_COLS = "c.*, (SELECT COUNT(*) FROM comments r WHERE r.parent_id = c.id) AS reply_count"


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def now_us() -> int:
    return time.time_ns() // 1000


# ---------------------------------------------------------------- views


def public_view(row: sqlite3.Row) -> dict:
    """What any viewer may see. Hidden comments keep their place in the tree
    (so replies still make sense) but their content is withheld."""
    status = row["status"]
    return {
        "id": row["id"],
        "thread_id": row["thread_id"],
        "parent_id": row["parent_id"],
        "author_name": None if status == REMOVED else row["author_name"],
        "body": row["body"] if status == VISIBLE else None,
        "status": status,
        "created_at": row["created_at"],
        "reply_count": row["reply_count"],
    }


# ---------------------------------------------------------------- cursors


def encode_cursor(created_at: int, comment_id: int) -> str:
    raw = json.dumps([created_at, comment_id]).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[int, int]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        created_at, comment_id = json.loads(base64.urlsafe_b64decode(padded))
        return int(created_at), int(comment_id)
    except Exception as exc:  # any malformed cursor is a client error
        raise ValueError("invalid cursor") from exc


# ---------------------------------------------------------------- comments


def get_comment(conn, comment_id: int) -> sqlite3.Row | None:
    return conn.execute(f"SELECT {_COLS} FROM comments c WHERE c.id = ?", (comment_id,)).fetchone()


def list_page(conn, thread_id: str, parent_id: int | None, cursor: str | None, limit: int):
    """One page of direct children of parent_id (None = top level), oldest first.

    Keyset pagination on (created_at, id): stable when new comments arrive
    mid-scroll, and never skips or repeats rows the way OFFSET can."""
    after = decode_cursor(cursor) if cursor else (-1, -1)
    rows = conn.execute(
        f"""SELECT {_COLS} FROM comments c
            WHERE c.thread_id = ? AND c.parent_id IS ? AND (c.created_at, c.id) > (?, ?)
            ORDER BY c.created_at, c.id
            LIMIT ?""",
        (thread_id, parent_id, after[0], after[1], limit + 1),
    ).fetchall()
    has_more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = encode_cursor(rows[-1]["created_at"], rows[-1]["id"]) if has_more else None
    return rows, next_cursor


def create_comment(conn, thread_id: str, parent_id: int | None, client_id: str, author_name: str, body: str):
    with transaction(conn):
        if parent_id is not None:
            parent = conn.execute("SELECT thread_id, status FROM comments WHERE id = ?", (parent_id,)).fetchone()
            if parent is None or parent["thread_id"] != thread_id:
                raise NotFound("parent comment not found in this thread")
            if parent["status"] != VISIBLE:
                raise Conflict("you can't reply to a comment that is removed or under review")
        cur = conn.execute(
            """INSERT INTO comments (thread_id, parent_id, author_name, client_id, body, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (thread_id, parent_id, author_name, client_id, body, now_us()),
        )
    return get_comment(conn, cur.lastrowid)
