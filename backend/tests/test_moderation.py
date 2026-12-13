from conftest import MOD, post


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
