"""HTTP + WebSocket API for the discussion threads and moderation console."""

import asyncio
import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import store
from .ai import GeminiChecker, HeuristicChecker
from .config import Settings
from .db import connect
from .hub import Hub, Viewer
from .ratelimit import PostLimiter, SlidingWindowLimiter

log = logging.getLogger("threads")

THREAD_ID_RE = re.compile(r"^[a-z0-9-]{1,64}$")
CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


# ---------------------------------------------------------------- request bodies


class NewComment(BaseModel):
    body: str = Field(max_length=2000)
    parent_id: int | None = None
    author_name: str | None = Field(default=None, max_length=40)

    @field_validator("body")
    @classmethod
    def body_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("comment can't be empty")
        return v

    @field_validator("author_name")
    @classmethod
    def clean_name(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return v or None


class NewReport(BaseModel):
    reason: str = Field(default="", max_length=300)


# ---------------------------------------------------------------- app factory


def create_app(settings: Settings | None = None, checker=None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.seed_on_start:
            _seed_if_empty(settings.db_path)
        app.state.conn = connect(settings.db_path)
        app.state.http = httpx.AsyncClient(timeout=settings.ai_timeout_seconds)
        if checker is not None:
            app.state.checker = checker
        elif settings.gemini_api_key:
            app.state.checker = GeminiChecker(settings.gemini_api_key, settings.gemini_model, app.state.http)
        else:
            log.warning("GEMINI_API_KEY not set: using the local heuristic checker")
            app.state.checker = HeuristicChecker()
        app.state.ai_slots = asyncio.Semaphore(settings.ai_max_concurrency)
        app.state.tasks = set()
        # Comments whose check was interrupted by a restart get checked again.
        for comment_id in store.pending_ai_ids(app.state.conn):
            schedule_ai_check(app, comment_id)
        try:
            yield
        finally:
            for task in list(app.state.tasks):
                task.cancel()
            await app.state.http.aclose()
            app.state.conn.close()

    app = FastAPI(title="Discussion Threads & Moderation Console", lifespan=lifespan)
    app.state.settings = settings
    app.state.hub = Hub()
    app.state.post_limiter = PostLimiter(
        SlidingWindowLimiter(settings.rate_client_limit, settings.rate_client_window),
        SlidingWindowLimiter(settings.rate_ip_limit, settings.rate_ip_window),
    )
    app.state.report_limiter = SlidingWindowLimiter(settings.report_client_limit, settings.report_client_window)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Client-Id", "X-Role"],
    )

    _register_routes(app)

    if FRONTEND_DIST.is_dir():  # serve the built frontend from the same origin in production
        app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
    return app


def _seed_if_empty(db_path: str) -> None:
    """Demo helper: add the sample comments once, never on top of real data."""
    try:
        import seed  # backend/seed.py; importable when the app runs from backend/
    except ImportError:
        log.warning("SEED_ON_START is set but seed.py was not found; skipping")
        return
    try:
        seed.seed(db_path, "general")
    except SystemExit:
        pass  # the thread already has comments


# ---------------------------------------------------------------- AI pipeline


def schedule_ai_check(app: FastAPI, comment_id: int) -> None:
    task = asyncio.create_task(run_ai_check(app, comment_id))
    app.state.tasks.add(task)  # keep a reference so it isn't garbage collected
    task.add_done_callback(app.state.tasks.discard)


async def run_ai_check(app: FastAPI, comment_id: int) -> None:
    """Runs after the comment is already published. Up to ai_max_attempts tries,
    each with a timeout and a growing back-off; if all fail the comment is
    marked 'unchecked' and queued for a human."""
    settings: Settings = app.state.settings
    conn = app.state.conn
    row = store.get_comment(conn, comment_id)
    if row is None:
        return

    result, attempts = None, 0
    async with app.state.ai_slots:  # stay inside the free-tier request rate
        for attempts in range(1, settings.ai_max_attempts + 1):
            try:
                result = await asyncio.wait_for(app.state.checker.check(row["body"]), settings.ai_timeout_seconds)
                break
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("AI check failed for comment %s (attempt %s): %r", comment_id, attempts, exc)
                if attempts < settings.ai_max_attempts:
                    await asyncio.sleep(2 ** (attempts - 1))  # 1s, 2s, ...

    events = store.apply_ai_result(conn, comment_id, result, settings.ai_flag_threshold, attempts)
    app.state.hub.publish(events)


# ---------------------------------------------------------------- dependencies


def client_id_header(x_client_id: str | None = Header(default=None)) -> str:
    if not x_client_id or not CLIENT_ID_RE.match(x_client_id):
        raise HTTPException(400, "missing or invalid X-Client-Id header")
    return x_client_id


def require_moderator(x_role: str | None = Header(default=None)) -> None:
    # Not security: authentication is out of scope. This only stops the
    # regular-user view from calling moderator endpoints by accident.
    if x_role != "moderator":
        raise HTTPException(403, "moderator view required")


def valid_thread(thread_id: str) -> str:
    if not THREAD_ID_RE.match(thread_id):
        raise HTTPException(400, "invalid thread id")
    return thread_id


def client_ip(request: Request) -> str:
    settings: Settings = request.app.state.settings
    if settings.trust_proxy:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            # A proxy appends the address it saw to the END of the list. Earlier
            # entries are whatever the client sent, so they can be forged; only
            # the last one (added by our own proxy) can be trusted.
            return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def _too_fast(retry_after: int, what: str) -> HTTPException:
    return HTTPException(
        429,
        detail={"message": f"You're {what} too fast. Try again in {retry_after}s.", "retry_after": retry_after},
        headers={"Retry-After": str(retry_after)},
    )


# ---------------------------------------------------------------- routes


def _register_routes(app: FastAPI) -> None:
    @app.get("/api/health")
    async def health():
        return {"ok": True, "ai_provider": app.state.checker.name}

    @app.get("/api/threads/{thread_id}/comments")
    async def list_comments(
        thread_id: str = Depends(valid_thread),
        parent_id: int | None = None,
        cursor: str | None = None,
        limit: int = Query(10, ge=1, le=50),
        preview: int = Query(3, ge=0, le=10),
    ):
        """A page of direct children of parent_id (top level if omitted). Each
        item carries a preview of its first `preview` replies; anything deeper
        is fetched on demand with "load more replies"."""
        conn = app.state.conn
        # Read the event ID first, in the same synchronous step as the page:
        # the client opens its WebSocket from here and misses nothing.
        last_event_id = store.latest_event_id(conn, thread_id)
        try:
            rows, next_cursor = store.list_page(conn, thread_id, parent_id, cursor, limit)
        except ValueError:
            raise HTTPException(400, "invalid cursor")
        items = []
        for row in rows:
            item = store.public_view(row)
            if preview and row["reply_count"]:
                replies, replies_cursor = store.list_page(conn, thread_id, row["id"], None, preview)
                item["replies"] = {"items": [store.public_view(r) for r in replies], "next_cursor": replies_cursor}
            else:
                item["replies"] = {"items": [], "next_cursor": None}
            items.append(item)
        return {"items": items, "next_cursor": next_cursor, "last_event_id": last_event_id}

    @app.post("/api/threads/{thread_id}/comments", status_code=201)
    async def post_comment(
        body: NewComment,
        request: Request,
        thread_id: str = Depends(valid_thread),
        client_id: str = Depends(client_id_header),
    ):
        ip = client_ip(request)
        limiter: PostLimiter = app.state.post_limiter
        wait = limiter.retry_after(client_id, ip)
        if wait:
            raise _too_fast(wait, "posting")
        try:
            row, events = store.create_comment(
                app.state.conn, thread_id, body.parent_id, client_id, body.author_name or "Anonymous", body.body
            )
        except store.NotFound as exc:
            raise HTTPException(404, str(exc))
        except store.Conflict as exc:
            raise HTTPException(409, str(exc))
        limiter.record(client_id, ip)  # only successful posts count
        app.state.hub.publish(events)
        schedule_ai_check(app, row["id"])
        return store.public_view(row)

    @app.post("/api/comments/{comment_id}/report", status_code=201)
    async def report_comment(comment_id: int, body: NewReport, client_id: str = Depends(client_id_header)):
        limiter: SlidingWindowLimiter = app.state.report_limiter
        wait = limiter.retry_after(client_id)
        if wait:
            raise _too_fast(int(wait) + 1, "reporting")
        try:
            events = store.add_report(app.state.conn, comment_id, client_id, body.reason.strip() or "No reason given")
        except store.NotFound as exc:
            raise HTTPException(404, str(exc))
        except store.Conflict as exc:
            raise HTTPException(409, str(exc))
        limiter.record(client_id)
        app.state.hub.publish(events)
        return {"ok": True}

    @app.get("/api/moderation/queue", dependencies=[Depends(require_moderator)])
    async def moderation_queue():
        return {"items": store.list_queue(app.state.conn)}

    @app.post("/api/moderation/comments/{comment_id}/{action}", dependencies=[Depends(require_moderator)])
    async def moderate(comment_id: int, action: str):
        if action not in ("approve", "remove"):
            raise HTTPException(404, "unknown action")
        try:
            row, events = store.moderate(app.state.conn, comment_id, action)
        except store.NotFound as exc:
            raise HTTPException(404, str(exc))
        except store.Conflict as exc:
            raise HTTPException(409, str(exc))
        app.state.hub.publish(events)
        return store.public_view(row)

    @app.websocket("/ws/threads/{thread_id}")
    async def thread_socket(websocket: WebSocket, thread_id: str, since: int = 0):
        if not THREAD_ID_RE.match(thread_id):
            await websocket.close(code=1008)
            return
        await websocket.accept()
        settings: Settings = app.state.settings
        hub: Hub = app.state.hub
        viewer = Viewer(thread_id)

        # No await between registering and queueing the replay: every event
        # committed before this point is in the replay, every later one is
        # published to the outbox after it. Nothing is missed or duplicated.
        hub.add(viewer)
        missed = store.events_since(app.state.conn, thread_id, since, settings.max_replay_events + 1)
        if len(missed) > settings.max_replay_events:
            viewer.push({"type": "resync", "last_event_id": store.latest_event_id(app.state.conn, thread_id)})
        else:
            for event in missed:
                viewer.push(event)
        viewer.push({"type": "ready", "last_event_id": store.latest_event_id(app.state.conn, thread_id)})

        async def writer():
            while True:
                message = await viewer.outbox.get()
                if message.get("type") == "_close":
                    await websocket.close(code=1013)
                    return
                await websocket.send_json(message)

        writer_task = asyncio.create_task(writer())
        try:
            while True:
                # Clients only send pings; reading also tells us when they leave.
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            hub.remove(viewer)
            writer_task.cancel()


app = create_app()
