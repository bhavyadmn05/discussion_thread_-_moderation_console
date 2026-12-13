import pytest
from fastapi.testclient import TestClient

import seed
from app.main import create_app
from conftest import MOD


def test_seed_fills_every_ui_state_and_refuses_to_run_twice(settings, checker):
    seed.seed(settings.db_path, "general")
    with pytest.raises(SystemExit):
        seed.seed(settings.db_path, "general")

    with TestClient(create_app(settings, checker=checker)) as c:
        top = c.get("/api/threads/general/comments").json()
        assert top["next_cursor"] is not None  # "Load more comments" shows
        statuses = {x["status"] for x in top["items"]}
        assert {"visible", "removed", "pending_review"} <= statuses

        queue = c.get("/api/moderation/queue", headers=MOD).json()["items"]
        assert len(queue) == 2  # one AI flag, one user report

    # Seeded comments are already checked, so startup sent nothing to the AI.
    assert checker.calls == 0


def test_seed_on_start_fills_an_empty_thread_once(settings, checker):
    settings.seed_on_start = True
    for _ in range(2):  # the second start must not add anything
        with TestClient(create_app(settings, checker=checker)) as c:
            top = c.get("/api/threads/general/comments", params={"limit": 50, "preview": 0}).json()
            assert len(top["items"]) == 16
