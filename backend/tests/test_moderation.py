from app import store
from app.db import connect
from app.store import AIResult
from conftest import MOD, post, wait_for


def _comment(client, comment_id):
    # Read through a separate connection. The app's own connection belongs to
    # the event-loop thread, and sharing it with the test thread can return a
    # half-read row while a background AI check is writing to it.
    conn = connect(client.app.state.settings.db_path)
    try:
        return store.get_comment(conn, comment_id)
    finally:
        conn.close()


def _report(client, comment_id, client_id, reason="spam"):
    return client.post(
        f"/api/comments/{comment_id}/report", json={"reason": reason}, headers={"X-Client-Id": client_id}
    )


def test_moderator_endpoints_need_moderator_view(client):
    assert client.get("/api/moderation/queue").status_code == 403
    c = post(client, "hello").json()
    assert client.post(f"/api/moderation/comments/{c['id']}/remove").status_code == 403


def test_removed_comment_becomes_placeholder_and_replies_stay(client):
    parent = post(client, "parent text", name="Asha").json()
    child = post(client, "child", parent_id=parent["id"]).json()

    r = client.post(f"/api/moderation/comments/{parent['id']}/remove", headers=MOD)
    assert r.status_code == 200

    page = client.get("/api/threads/general/comments").json()
    item = page["items"][0]
    assert item["status"] == "removed"
    assert item["body"] is None and item["author_name"] is None
    assert item["reply_count"] == 1
    assert item["replies"]["items"][0]["id"] == child["id"]
    assert item["replies"]["items"][0]["body"] == "child"

    # No new replies under a removed comment, and no double removal.
    assert post(client, "late reply", parent_id=parent["id"]).status_code == 409
    assert client.post(f"/api/moderation/comments/{parent['id']}/remove", headers=MOD).status_code == 409


def test_reports_are_deduplicated_and_queue_has_one_entry_per_comment(client):
    c = post(client, "questionable").json()
    assert _report(client, c["id"], "reporter-aaa").status_code == 201
    assert _report(client, c["id"], "reporter-aaa").status_code == 409  # same person again
    assert _report(client, c["id"], "reporter-bbb", "rude").status_code == 201

    queue = client.get("/api/moderation/queue", headers=MOD).json()["items"]
    assert [q["id"] for q in queue] == [c["id"]]
    assert queue[0]["report_count"] == 2
    assert {r["reason"] for r in queue[0]["reports"]} == {"spam", "rude"}
    # User reports alone don't hide a comment.
    assert queue[0]["status"] == "visible"


def test_approve_resolves_and_a_new_report_reopens(client):
    c = post(client, "fine actually").json()
    _report(client, c["id"], "reporter-aaa")
    assert client.post(f"/api/moderation/comments/{c['id']}/approve", headers=MOD).status_code == 200
    assert client.get("/api/moderation/queue", headers=MOD).json()["items"] == []

    _report(client, c["id"], "reporter-ccc")
    assert [q["id"] for q in client.get("/api/moderation/queue", headers=MOD).json()["items"]] == [c["id"]]


def test_ai_flag_hides_comment_and_queues_it(client):
    c = post(client, "buy my SPAM now").json()
    assert c["status"] == "visible"  # published immediately, checked after
    assert wait_for(lambda: _comment(client, c["id"])["ai_status"] == "flagged")

    row = _comment(client, c["id"])
    assert row["status"] == "pending_review"
    queue = client.get("/api/moderation/queue", headers=MOD).json()["items"]
    assert queue[0]["id"] == c["id"]
    assert queue[0]["ai_score"] >= 0.7 and queue[0]["ai_categories"] == ["spam"]

    # Regular viewers see a placeholder, not the text.
    item = client.get("/api/threads/general/comments").json()["items"][0]
    assert item["status"] == "pending_review" and item["body"] is None

    client.post(f"/api/moderation/comments/{c['id']}/approve", headers=MOD)
    assert _comment(client, c["id"])["status"] == "visible"


def test_clean_comment_is_not_queued(client):
    c = post(client, "nice post").json()
    assert wait_for(lambda: _comment(client, c["id"])["ai_status"] == "clean")
    assert _comment(client, c["id"])["status"] == "visible"
    assert client.get("/api/moderation/queue", headers=MOD).json()["items"] == []


def test_ai_failure_keeps_comment_visible_and_queues_it_unchecked(client, checker):
    checker.fail = True
    c = post(client, "hello while AI is down").json()
    assert wait_for(lambda: _comment(client, c["id"])["ai_status"] == "unchecked")

    row = _comment(client, c["id"])
    assert row["status"] == "visible"
    assert row["ai_attempts"] == 2  # retried before giving up
    assert checker.calls == 2
    assert [q["id"] for q in client.get("/api/moderation/queue", headers=MOD).json()["items"]] == [c["id"]]


def test_late_ai_flag_does_not_override_a_moderator(client, checker):
    checker.fail = True  # keep the background check from deciding first
    c = post(client, "already approved").json()
    conn = client.app.state.conn
    client.post(f"/api/moderation/comments/{c['id']}/approve", headers=MOD)

    store.apply_ai_result(conn, c["id"], AIResult(0.99, ["spam"], "late", "fake"), 0.7, 1)
    assert _comment(client, c["id"])["status"] == "visible"
