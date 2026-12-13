import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def settings(tmp_path):
    s = Settings()
    s.db_path = str(tmp_path / "test.db")
    s.rate_client_limit = 5
    s.rate_ip_limit = 8
    return s


@pytest.fixture
def client(settings):
    app = create_app(settings)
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


MOD = {"X-Role": "moderator"}
