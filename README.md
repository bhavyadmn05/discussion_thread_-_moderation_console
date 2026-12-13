# Discussion Threads & Moderation Console

[![Tests](https://github.com/bhavyadmn05/discussion_thread_-_moderation_console/actions/workflows/tests.yml/badge.svg)](https://github.com/bhavyadmn05/discussion_thread_-_moderation_console/actions/workflows/tests.yml)

A threaded discussion app. People post comments, reply at any depth and report bad content. Every new comment is checked by AI in the background, and moderators work through one review queue of reported and AI-flagged comments. Everything updates live, and a viewer who loses the connection or sees the server restart catches up on what they missed.

- Backend: Python 3.11+, FastAPI, SQLite, WebSockets
- Frontend: React 19 and Vite
- AI check: Google Gemini (free tier is enough), with a local keyword fallback when no key is set

Other documents:

- [PLAN.md](PLAN.md): the plan written before building
- [DECISIONS.md](DECISIONS.md): design calls and trade-offs (start here for my reasoning)
- [WALKTHROUGH.md](WALKTHROUGH.md): file-by-file technical tour

## Quick start

You need Python 3.11+ and Node.js 22.12+. No Gemini key is required.

Backend:

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # optionally add GEMINI_API_KEY
uvicorn app.main:app --reload --port 8000
```

Frontend, in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Vite proxies `/api` and `/ws` to the backend. The SQLite file `data.db` is created on first start.

Optional: run `python seed.py` from `backend/` to fill `#general` with about 30 sample comments (deep replies, a removed comment, an AI-held one, a reported one). Reload any open tab afterwards.

### Using Gemini

Create a key at https://aistudio.google.com/apikey, put it in `backend/.env` as `GEMINI_API_KEY=...` and restart. `GET /api/health` shows which checker is running (`gemini` or `heuristic`).

## Try it

1. Post a comment and keep replying to replies. Nesting has no depth limit.
2. Open a second browser window on the same page. New posts, removals and AI holds appear without a refresh.
3. Post 6 comments within a minute. The 6th is refused and the button counts down.
4. Post something with three or more links. It appears at once, then the AI check hides it until a moderator decides.
5. Set Viewing as to Moderator, open Review queue, and keep or remove items. A removed comment shows `[removed]` and its replies stay.
6. Stop the backend for a few seconds and restart it. The badge goes from Reconnecting to Live and missed comments fill in.

## Assumptions

- No login. "Viewing as: Regular user / Moderator" is a switch, not security.
- Posting is anonymous, with an optional unverified display name.
- Each browser gets a random client ID (in `localStorage`) for rate limiting and report de-duplication, plus a per-IP limit.
- One thread is shown at a time, chosen by the URL hash (`/#general` by default). A thread exists once someone posts to it.
- Single backend process only; rate limits and live connections are in memory (see DECISIONS.md).
- "Approve" means "keep it visible" and also clears an AI hold.

## Tests

```bash
cd backend && pytest
cd frontend && npm test
```

Backend tests cover nesting and pagination, rate limits, removal and reports, AI flag and failure paths, and live replay after reconnect or restart. AI calls are faked, so no key or network is needed. Frontend tests (Vitest) cover the thread state reducer in `threadState.js`. A GitHub Action runs both on every push.

## Configuration

Settings live in `backend/.env` (see `backend/.env.example`) and are all optional. The main ones:

| Variable            | Default                 | What it does                                          |
| ------------------- | ----------------------- | ----------------------------------------------------- |
| `GEMINI_API_KEY`    | empty                   | Gemini key. Empty means the keyword checker is used   |
| `GEMINI_MODEL`      | `gemini-3.5-flash-lite` | Gemini model name (change it if the AI logs a 404)    |
| `AI_FLAG_THRESHOLD` | `0.7`                   | Score at which a comment is hidden for review         |
| `RATE_CLIENT_LIMIT` | `5` per `60`s           | Posts per client ID per window                        |
| `RATE_IP_LIMIT`     | `20` per `60`s          | Posts per IP per window                               |
| `DB_PATH`           | `data.db`               | SQLite file path                                      |

## API

Every request sends `X-Client-Id`. Moderator endpoints also need `X-Role: moderator`.

| Method | Path                                                 | Notes                                                       |
| ------ | ---------------------------------------------------- | ----------------------------------------------------------- |
| GET    | `/api/threads/{thread}/comments`                     | One level of the tree, paginated                            |
| POST   | `/api/threads/{thread}/comments`                     | Body `{body, parent_id?, author_name?}`. 429 when rate limited |
| POST   | `/api/comments/{id}/report`                          | Body `{reason?}`. 409 if already reported by you            |
| GET    | `/api/moderation/queue`                              | Open queue entries                                          |
| POST   | `/api/moderation/comments/{id}/approve` or `/remove` | Moderator decision                                          |
| WS     | `/ws/threads/{thread}?since={event_id}`              | Missed events, then live events                             |

## Key files

```
backend/
  app/        main.py (routes, WebSocket, AI checks), store.py (SQL),
              db.py, ratelimit.py, hub.py, ai.py, config.py
  tests/      pytest suite
  seed.py     sample data
frontend/
  src/        App.jsx, api.js, components/, hooks/, state/
```
