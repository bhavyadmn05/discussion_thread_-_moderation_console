"""Data access. Every function that changes a comment also writes the matching
thread_events row in the same transaction, and returns those events so the
caller can publish them to live viewers after commit."""

import base64
import json
import sqlite3
import time
from dataclasses import dataclass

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


@dataclass
class AIResult:
    score: float  # 0..1, the highest of the category scores
    categories: list[str]
    reason: str
    provider: str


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


def moderator_view(row: sqlite3.Row, reports: list[dict]) -> dict:
    view = public_view(row)
    view.update(
        {
            "author_name": row["author_name"],
            "body": row["body"],
            "ai_status": row["ai_status"],
            "ai_score": row["ai_score"],
            "ai_categories": json.loads(row["ai_categories"]) if row["ai_categories"] else [],
            "ai_reason": row["ai_reason"],
            "ai_provider": row["ai_provider"],
            "queued_at": row["queued_at"],
            "moderation_action": row["moderation_action"],
            "report_count": len(reports),
            "reports": reports,
        }
    )
    return view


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


# ---------------------------------------------------------------- events


def _record_event(conn, thread_id: str, type_: str, comment_id: int | None, data: dict) -> dict:
    created_at = now_us()
    cur = conn.execute(
        "INSERT INTO thread_events (thread_id, type, comment_id, payload, created_at) VALUES (?, ?, ?, ?, ?)",
        (thread_id, type_, comment_id, json.dumps(data), created_at),
    )
    return {
        "id": cur.lastrowid,
        "type": type_,
        "thread_id": thread_id,
        "comment_id": comment_id,
        "data": data,
        "created_at": created_at,
    }


def _event_from_row(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "type": row["type"],
        "thread_id": row["thread_id"],
        "comment_id": row["comment_id"],
        "data": json.loads(row["payload"]),
        "created_at": row["created_at"],
    }


def latest_event_id(conn, thread_id: str) -> int:
    row = conn.execute("SELECT MAX(id) FROM thread_events WHERE thread_id = ?", (thread_id,)).fetchone()
    return row[0] or 0


def events_since(conn, thread_id: str, since: int, limit: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM thread_events WHERE thread_id = ? AND id > ? ORDER BY id LIMIT ?",
        (thread_id, since, limit),
    ).fetchall()
    return [_event_from_row(r) for r in rows]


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
        row = get_comment(conn, cur.lastrowid)
        events = [_record_event(conn, thread_id, "comment_created", row["id"], public_view(row))]
    return row, events


def pending_ai_ids(conn) -> list[int]:
    return [r[0] for r in conn.execute("SELECT id FROM comments WHERE ai_status = 'pending' ORDER BY id")]


# ---------------------------------------------------------------- reports & queue


def _open_queue(conn, comment_id: int):
    conn.execute(
        "UPDATE comments SET queue_state = 'open', queued_at = ? WHERE id = ? AND queue_state IS NOT 'open'",
        (now_us(), comment_id),
    )


def add_report(conn, comment_id: int, client_id: str, reason: str):
    with transaction(conn):
        row = get_comment(conn, comment_id)
        if row is None:
            raise NotFound("comment not found")
        if row["status"] == REMOVED:
            raise Conflict("this comment has already been removed")
        cur = conn.execute(
            """INSERT OR IGNORE INTO reports (comment_id, reporter_client_id, reason, created_at)
               VALUES (?, ?, ?, ?)""",
            (comment_id, client_id, reason, now_us()),
        )
        if cur.rowcount == 0:
            raise Conflict("you have already reported this comment")
        # A new report reopens the queue item even after an earlier approval:
        # someone new is objecting, so a moderator should look again.
        _open_queue(conn, comment_id)
        events = [_record_event(conn, row["thread_id"], "queue_changed", comment_id, {"reason": "report"})]
    return events


def _reports_for(conn, comment_ids: list[int]) -> dict[int, list[dict]]:
    if not comment_ids:
        return {}
    marks = ",".join("?" * len(comment_ids))
    rows = conn.execute(
        f"""SELECT comment_id, reason, created_at FROM reports
            WHERE comment_id IN ({marks}) ORDER BY created_at""",
        comment_ids,
    ).fetchall()
    out: dict[int, list[dict]] = {cid: [] for cid in comment_ids}
    for r in rows:
        out[r["comment_id"]].append({"reason": r["reason"], "created_at": r["created_at"]})
    return out


def list_queue(conn) -> list[dict]:
    # One row per comment, however many reports or AI flags it has:
    # the queue is a state on the comment, not a list of complaints.
    rows = conn.execute(
        f"SELECT {_COLS} FROM comments c WHERE c.queue_state = 'open' ORDER BY c.queued_at, c.id"
    ).fetchall()
    reports = _reports_for(conn, [r["id"] for r in rows])
    return [moderator_view(r, reports[r["id"]]) for r in rows]


def moderate(conn, comment_id: int, action: str):
    if action not in ("approve", "remove"):
        raise ValueError(action)
    with transaction(conn):
        row = get_comment(conn, comment_id)
        if row is None:
            raise NotFound("comment not found")
        if row["status"] == REMOVED:
            raise Conflict("this comment has already been removed")
        new_status = VISIBLE if action == "approve" else REMOVED
        conn.execute(
            """UPDATE comments
               SET status = ?, moderation_action = ?, moderated_at = ?,
                   queue_state = CASE WHEN queue_state IS NULL THEN NULL ELSE 'resolved' END
               WHERE id = ?""",
            (new_status, "approved" if action == "approve" else "removed", now_us(), comment_id),
        )
        row = get_comment(conn, comment_id)
        events = [
            _record_event(conn, row["thread_id"], "comment_updated", comment_id, public_view(row)),
            _record_event(conn, row["thread_id"], "queue_changed", comment_id, {"reason": action}),
        ]
    return row, events


# ---------------------------------------------------------------- AI result


def apply_ai_result(conn, comment_id: int, result: AIResult | None, threshold: float, attempts: int):
    """Store the AI outcome and route the comment.

    - flagged (score >= threshold): hide as pending_review and queue it,
      unless a moderator already made a call on this comment.
    - check failed after retries (result is None): leave it visible, mark
      'unchecked' and queue it so a human looks at it.
    - clean: just record the result."""
    with transaction(conn):
        row = get_comment(conn, comment_id)
        if row is None:
            return []
        thread_id = row["thread_id"]
        human_decided = row["moderation_action"] is not None
        events = []

        if result is None:
            conn.execute(
                "UPDATE comments SET ai_status = 'unchecked', ai_attempts = ? WHERE id = ?",
                (attempts, comment_id),
            )
            if not human_decided and row["status"] != REMOVED:
                _open_queue(conn, comment_id)
                events.append(_record_event(conn, thread_id, "queue_changed", comment_id, {"reason": "ai_unchecked"}))
            return events

        flagged = result.score >= threshold
        conn.execute(
            """UPDATE comments
               SET ai_status = ?, ai_score = ?, ai_categories = ?, ai_reason = ?, ai_provider = ?, ai_attempts = ?
               WHERE id = ?""",
            (
                "flagged" if flagged else "clean",
                result.score,
                json.dumps(result.categories),
                result.reason,
                result.provider,
                attempts,
                comment_id,
            ),
        )
        if flagged and not human_decided and row["status"] == VISIBLE:
            conn.execute("UPDATE comments SET status = ? WHERE id = ?", (PENDING_REVIEW, comment_id))
            _open_queue(conn, comment_id)
            row = get_comment(conn, comment_id)
            events.append(_record_event(conn, thread_id, "comment_updated", comment_id, public_view(row)))
            events.append(_record_event(conn, thread_id, "queue_changed", comment_id, {"reason": "ai_flag"}))
    return events
