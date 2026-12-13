import time

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.store import AIResult


class FakeChecker:
    """Scores comments by keyword, or fails on demand."""

    name = "fake"

    def __init__(self):
        self.fail = False
        self.calls = 0

    async def check(self, text: str) -> AIResult:
        self.calls += 1
        if self.fail:
            raise RuntimeError("provider down")
        if "spam" in text.lower():
            return AIResult(0.95, ["spam"], "looks like spam", self.name)
        return AIResult(0.05, [], "fine", self.name)


@pytest.fixture
def checker():
    return FakeChecker()


@pytest.fixture
def settings(tmp_path):
    s = Settings()
    s.db_path = str(tmp_path / "test.db")
    s.gemini_api_key = ""
    s.rate_client_limit = 5
    s.rate_ip_limit = 8
    s.ai_max_attempts = 2
    s.ai_timeout_seconds = 2
    return s


@pytest.fixture
def client(settings, checker):
    app = create_app(settings, checker=checker)
    with TestClient(app) as c:
        yield c


_counter = iter(range(10**6))


def new_client_id() -> str:
    return f"client-{next(_counter):06d}"


def post(client, body, parent_id=None, client_id=None, thread="general", name=None):
    payload = {"body": body, "parent_id": parent_id}
    if name:
        payload["author_name"] = name
    return client.post(
        f"/api/threads/{thread}/comments",
        json=payload,
        headers={"X-Client-Id": client_id or new_client_id()},
    )


def wait_for(predicate, timeout=6.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


MOD = {"X-Role": "moderator"}
