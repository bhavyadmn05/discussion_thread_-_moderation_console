from conftest import MOD, post


def _report(client, comment_id, client_id, reason="spam"):
    return client.post(
        f"/api/comments/{comment_id}/report", json={"reason": reason}, headers={"X-Client-Id": client_id}
    )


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
