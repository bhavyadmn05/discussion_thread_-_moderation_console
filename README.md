# Discussion Threads & Moderation Console

[![tests](https://github.com/bhavyadmn05/discussion_thread_and_moderation_console/actions/workflows/tests.yml/badge.svg)](https://github.com/bhavyadmn05/discussion_thread_and_moderation_console/actions/workflows/tests.yml)

A threaded discussion app. People post comments, reply at any depth and report bad content. Every new comment is checked by AI in the background, and moderators work through one review queue of reported and AI-flagged comments. Everything updates live, and a viewer who loses the connection or sees the server restart catches up on what they missed.

- Backend: Python 3.11+, FastAPI, SQLite, WebSockets
- Frontend: React 19 and Vite
- AI check: Google Gemini (the free tier is enough), with a local fallback when no key is set

## Quick start

You need Python 3.11 or newer and Node.js 22.12 or newer. The app runs without a Gemini key, using a simple keyword checker, so you can try it with no accounts.

Check `python --version` first. Older Python versions fail with a `TypeError` (for example `'type' object is not subscriptable` on 3.8). The backend tests pass on 3.11 and 3.12.

Backend:

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then add your GEMINI_API_KEY (optional)
uvicorn app.main:app --reload --port 8000
```

Frontend, in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Vite proxies `/api` and `/ws` to the backend on port 8000. The SQLite file `data.db` is created on first start.

To start with a populated thread instead of an empty one, run this once from `backend/`, with the backend stopped or running:

```bash
python seed.py
```

It adds about 30 sample comments to `#general`: replies five levels deep, a long reply list, a removed comment, one held by the AI check and one reported, so both the thread and the review queue have something in them. It refuses to touch a thread that already has comments, and the sample comments are marked as checked, so they are not sent to Gemini. Reload any open tab afterwards, because the script does not send live updates.

### Using Gemini

1. Go to https://aistudio.google.com/apikey and sign in with a Google account.
2. Click Create API key and copy it.
3. Put it in `backend/.env` as `GEMINI_API_KEY=...` and restart the backend.

`GET /api/health` reports which checker is running, `gemini` or `heuristic`. `.env` is already in `.gitignore`, so the key is never committed.

If the AI checks log `404 Not Found`, Google has retired the configured model for your key. Set `GEMINI_MODEL` in `backend/.env` to a current name from https://ai.google.dev/gemini-api/docs/models and restart.

## Configuration

All settings live in `backend/.env` (see `backend/.env.example`) and all are optional.

| Variable                                       | Default                 | What it does                                                                 |
| ---------------------------------------------- | ----------------------- | ---------------------------------------------------------------------------- |
| `DB_PATH`                                      | `data.db`               | SQLite file path                                                             |
| `GEMINI_API_KEY`                               | empty                   | Gemini key. Empty means the built-in heuristic is used                       |
| `GEMINI_MODEL`                                 | `gemini-3.5-flash-lite` | Gemini model name                                                            |
| `AI_FLAG_THRESHOLD`                            | `0.7`                   | Score at which a comment is hidden for review                                |
| `AI_TIMEOUT_SECONDS`                           | `12`                    | Timeout per AI attempt                                                       |
| `AI_MAX_ATTEMPTS`                              | `3`                     | Attempts before a comment is marked `unchecked`                              |
| `AI_MAX_CONCURRENCY`                           | `3`                     | AI checks running at the same time                                           |
| `RATE_CLIENT_LIMIT` / `RATE_CLIENT_WINDOW`     | `5` / `60`              | Posts per client ID per window, in seconds                                   |
| `RATE_IP_LIMIT` / `RATE_IP_WINDOW`             | `20` / `60`             | Posts per IP per window, in seconds                                          |
| `REPORT_CLIENT_LIMIT` / `REPORT_CLIENT_WINDOW` | `10` / `60`             | Reports per client ID per window                                             |
| `TRUST_PROXY`                                  | `false`                 | Read the client IP from `X-Forwarded-For`. Enable only behind your own proxy |
| `CORS_ORIGINS`                                 | `http://localhost:5173` | Comma-separated browser origins allowed to call the API                      |
| `MAX_REPLAY_EVENTS`                            | `500`                   | A reconnecting client further behind than this reloads instead of replaying  |

The frontend has one optional setting in `frontend/.env`: `VITE_API_BASE`, the API's URL. Set it only when the frontend is hosted on a different domain from the backend.

## API

Every request sends `X-Client-Id`, a random ID the browser keeps. Moderator endpoints also need `X-Role: moderator`.

| Method | Path                                                            | Notes                                                                                                                                          |
| ------ | --------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| GET    | `/api/threads/{thread}/comments?parent_id&cursor&limit&preview` | One level of the tree. Returns `items`, `next_cursor` and `last_event_id`                                                                      |
| POST   | `/api/threads/{thread}/comments`                                | Body `{body, parent_id?, author_name?}`. Returns 201, 404 for an unknown parent, 409 when the parent is removed or held, 429 when rate limited |
| POST   | `/api/comments/{id}/report`                                     | Body `{reason?}`. Returns 409 if you already reported it                                                                                       |
| GET    | `/api/moderation/queue`                                         | Open queue entries with AI results and reports                                                                                                 |
| POST   | `/api/moderation/comments/{id}/approve` or `/remove`            | Moderator decision                                                                                                                             |
| WS     | `/ws/threads/{thread}?since={event_id}`                         | Missed events, then `ready`, then live events: `comment_created`, `comment_updated`, `queue_changed`, or `resync`                              |
