from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.main import create_app
from app.ratelimit import SlidingWindowLimiter
from conftest import post


def test_client_limit_returns_429_with_retry_after(client):
    for i in range(5):
        assert post(client, f"m{i}", client_id="fast-poster").status_code == 201
    r = post(client, "one too many", client_id="fast-poster")
    assert r.status_code == 429
    detail = r.json()["detail"]
    assert 1 <= detail["retry_after"] <= 60
    assert r.headers["Retry-After"] == str(detail["retry_after"])
    assert "too fast" in detail["message"]


def test_parallel_burst_lets_only_five_through(client):
    # Ten posts sent at the same moment from one client: the check and the
    # record happen with no await between them, so exactly 5 can succeed.
    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(lambda i: post(client, f"burst {i}", client_id="burst-poster").status_code, range(10)))
    assert sorted(codes) == [201] * 5 + [429] * 5
    listed = client.get("/api/threads/general/comments").json()["items"]
    assert len(listed) == 5


def test_other_clients_are_not_affected(client):
    for i in range(5):
        post(client, f"m{i}", client_id="fast-poster")
    assert post(client, "hello", client_id="calm-poster").status_code == 201


def test_ip_limit_stops_rotating_client_ids(client):
    # Test settings: 8 posts per IP per window. A fresh client ID per post
    # (what clearing localStorage would give) still hits the IP limit.
    codes = [post(client, f"m{i}").status_code for i in range(9)]
    assert codes[:8] == [201] * 8
    assert codes[8] == 429


def test_failed_posts_do_not_use_up_the_limit(client):
    for _ in range(6):
        assert post(client, "x", parent_id=424242, client_id="unlucky-poster").status_code == 404
    assert post(client, "now it works", client_id="unlucky-poster").status_code == 201


def test_sliding_window_has_no_edge_burst():
    now = [0.0]
    limiter = SlidingWindowLimiter(limit=3, window=60, clock=lambda: now[0])
    for t in (0, 30, 59):
        now[0] = t
        assert limiter.retry_after("k") == 0
        limiter.record("k")
    now[0] = 59.5
    # A fixed window resetting at t=60 would allow 3 more right now.
    assert limiter.retry_after("k") == 0.5
    now[0] = 60
    assert limiter.retry_after("k") == 0  # the t=0 hit has left the window


def test_forged_forwarded_for_does_not_dodge_the_ip_limit(settings, checker):
    # Behind one trusted proxy the real address is the LAST entry. A client that
    # invents earlier entries (and a new client ID each time) is still one IP.
    settings.trust_proxy = True
    with TestClient(create_app(settings, checker=checker)) as c:
        codes = []
        for i in range(9):
            r = c.post(
                "/api/threads/general/comments",
                json={"body": f"m{i}"},
                headers={"X-Client-Id": f"forger-{i:04d}", "X-Forwarded-For": f"10.0.{i}.1, 203.0.113.7"},
            )
            codes.append(r.status_code)
        assert codes[:8] == [201] * 8
        assert codes[8] == 429
        # A different real address (as seen by the proxy) is not affected.
        other = c.post(
            "/api/threads/general/comments",
            json={"body": "hello"},
            headers={"X-Client-Id": "someone-else-1", "X-Forwarded-For": "203.0.113.8"},
        )
        assert other.status_code == 201


def test_forwarded_for_is_ignored_when_proxy_is_not_trusted(settings, checker):
    with TestClient(create_app(settings, checker=checker)) as c:  # trust_proxy defaults to false
        codes = [
            c.post(
                "/api/threads/general/comments",
                json={"body": f"m{i}"},
                headers={"X-Client-Id": f"forger-{i:04d}", "X-Forwarded-For": f"10.0.{i}.1"},
            ).status_code
            for i in range(9)
        ]
        assert codes[8] == 429
