from conftest import post


def test_post_and_reply_at_any_depth(client):
    parent = post(client, "root").json()
    ids = [parent["id"]]
    for depth in range(1, 8):
        r = post(client, f"depth {depth}", parent_id=ids[-1])
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])

    # Walk down the chain one level at a time.
    for parent_id, child_id in zip(ids, ids[1:]):
        page = client.get("/api/threads/general/comments", params={"parent_id": parent_id}).json()
        assert [c["id"] for c in page["items"]] == [child_id]


def test_blank_and_too_long_comments_are_rejected(client):
    assert post(client, "   ").status_code == 422
    assert post(client, "x" * 2001).status_code == 422


def test_missing_client_id_is_rejected(client):
    r = client.post("/api/threads/general/comments", json={"body": "hi"})
    assert r.status_code == 400


def test_reply_to_unknown_or_other_thread_parent(client):
    other = post(client, "elsewhere", thread="other").json()
    assert post(client, "x", parent_id=99999).status_code == 404
    assert post(client, "x", parent_id=other["id"], thread="general").status_code == 404


def test_top_level_pagination_has_no_gaps_or_duplicates(client):
    created = [post(client, f"c{i}", client_id=f"author-{i:04d}").json()["id"] for i in range(6)]
    seen, cursor, pages = [], None, 0
    while True:
        params = {"limit": 3, "preview": 0}
        if cursor:
            params["cursor"] = cursor
        page = client.get("/api/threads/general/comments", params=params).json()
        seen += [c["id"] for c in page["items"]]
        pages += 1
        cursor = page["next_cursor"]
        if pages == 1:
            # A comment arriving mid-scroll lands at the end, not shifting pages.
            created.append(post(client, "late", client_id="author-late").json()["id"])
        if not cursor:
            break
    # 6 + 1 late = 7 posts, under the test IP limit of 8.
    assert seen == created
    assert pages == 3


def test_invalid_cursor(client):
    r = client.get("/api/threads/general/comments", params={"cursor": "not-a-cursor"})
    assert r.status_code == 400


def test_reply_preview_and_load_more(client):
    root = post(client, "root").json()
    reply_ids = [post(client, f"r{i}", parent_id=root["id"], client_id=f"replier-{i:03d}").json()["id"] for i in range(7)]

    top = client.get("/api/threads/general/comments", params={"preview": 3}).json()
    item = top["items"][0]
    assert item["reply_count"] == 7
    assert [r["id"] for r in item["replies"]["items"]] == reply_ids[:3]

    more = client.get(
        "/api/threads/general/comments",
        params={"parent_id": root["id"], "cursor": item["replies"]["next_cursor"], "limit": 10},
    ).json()
    assert [r["id"] for r in more["items"]] == reply_ids[3:]
    assert more["next_cursor"] is None
