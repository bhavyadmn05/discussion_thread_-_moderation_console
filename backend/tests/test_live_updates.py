from conftest import MOD, post


def _drain_until_ready(ws):
    events = []
    while True:
        msg = ws.receive_json()
        if msg["type"] == "ready":
            return events, msg["last_event_id"]
        events.append(msg)


def test_new_comments_are_pushed_live(client):
    with client.websocket_connect("/ws/threads/general") as ws:
        _, last = _drain_until_ready(ws)
        assert last == 0
        c = post(client, "hello live").json()
        msg = ws.receive_json()
        assert msg["type"] == "comment_created"
        assert msg["data"]["id"] == c["id"]
        assert msg["id"] > last


def test_moderation_actions_are_pushed_live(client):
    c = post(client, "to be removed").json()
    with client.websocket_connect("/ws/threads/general?since=999999") as ws:
        _drain_until_ready(ws)
        client.post(f"/api/moderation/comments/{c['id']}/remove", headers=MOD)
        updated = ws.receive_json()
        assert updated["type"] == "comment_updated"
        assert updated["data"]["status"] == "removed"
        assert updated["data"]["body"] is None  # removed text never goes over the wire
        assert ws.receive_json()["type"] == "queue_changed"


def test_reconnecting_viewer_catches_up_in_order(client):
    first = post(client, "before disconnect").json()
    page = client.get("/api/threads/general/comments").json()
    since = page["last_event_id"]

    # While "disconnected", things happen.
    second = post(client, "missed one").json()
    client.post(f"/api/moderation/comments/{first['id']}/remove", headers=MOD)
    third = post(client, "missed two").json()

    with client.websocket_connect(f"/ws/threads/general?since={since}") as ws:
        missed, last = _drain_until_ready(ws)
    kinds = [(m["type"], m["comment_id"]) for m in missed]
    assert kinds == [
        ("comment_created", second["id"]),
        ("comment_updated", first["id"]),
        ("queue_changed", first["id"]),
        ("comment_created", third["id"]),
    ]
    ids = [m["id"] for m in missed]
    assert ids == sorted(ids) and last == ids[-1]


def test_events_survive_a_backend_restart(settings, checker):
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app(settings, checker=checker)) as c1:
        since = c1.get("/api/threads/general/comments").json()["last_event_id"]
        post(c1, "posted before restart")

    with TestClient(create_app(settings, checker=checker)) as c2:
        with c2.websocket_connect(f"/ws/threads/general?since={since}") as ws:
            missed, _ = _drain_until_ready(ws)
    assert [m["type"] for m in missed][0] == "comment_created"
    assert missed[0]["data"]["body"] == "posted before restart"


def test_too_far_behind_gets_resync(client):
    client.app.state.settings.max_replay_events = 3
    for i in range(5):
        post(client, f"m{i}", client_id=f"burst-{i:04d}")
    with client.websocket_connect("/ws/threads/general?since=0") as ws:
        assert ws.receive_json()["type"] == "resync"


def test_threads_are_isolated(client):
    with client.websocket_connect("/ws/threads/other") as ws:
        _drain_until_ready(ws)
        post(client, "in general")
        mine = post(client, "in other", thread="other").json()
        assert ws.receive_json()["data"]["id"] == mine["id"]
