# Discussion Threads & Moderation Console

[![tests](https://github.com/bhavyadmn05/discussion_thread_and_moderation_console/actions/workflows/tests.yml/badge.svg)](https://github.com/bhavyadmn05/discussion_thread_and_moderation_console/actions/workflows/tests.yml)

A threaded discussion app. People post comments, reply at any depth and report bad content. Every new comment is checked by AI in the background, and moderators work through one review queue of reported and AI-flagged comments. Everything updates live, and a viewer who loses the connection or sees the server restart catches up on what they missed.

- Backend: Python 3.11+, FastAPI, SQLite, WebSockets
- Frontend: React 19 and Vite
- AI check: Google Gemini (the free tier is enough), with a local fallback when no key is set

Other documents in this repository:

- [PLAN.md](PLAN.md) is the plan I wrote before building.
- [DECISIONS.md](DECISIONS.md) explains the design calls and their trade-offs. Start here if you want my reasoning.
- [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md) is a file-by-file technical tour.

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

### Single-server mode

Build the frontend once and let the backend serve it:

```bash
cd frontend && npm install && npm run build
cd ../backend && uvicorn app.main:app --port 8000
```

Open http://localhost:8000.

### Using Gemini

1. Go to https://aistudio.google.com/apikey and sign in with a Google account.
2. Click Create API key and copy it.
3. Put it in `backend/.env` as `GEMINI_API_KEY=...` and restart the backend.

`GET /api/health` reports which checker is running, `gemini` or `heuristic`. `.env` is already in `.gitignore`, so the key is never committed.

If the AI checks log `404 Not Found`, Google has retired the configured model for your key. Set `GEMINI_MODEL` in `backend/.env` to a current name from https://ai.google.dev/gemini-api/docs/models and restart.

## Try it

1. Post a comment, then reply to the reply, and keep going. Nesting has no depth limit.
2. Open a second browser window on the same page. New posts, removals and AI holds appear there without a refresh.
3. Post 6 comments within a minute. The 6th is refused and the button counts down until you can post again.
4. Post something with three or more links, or real abuse if Gemini is on. It appears straight away, then a few seconds later the AI check hides it until a moderator decides.
5. Set Viewing as to Moderator, open Review queue, and keep or remove what is there. A removed comment shows `[removed]` and its replies stay.
6. Stop the backend for a few seconds and start it again. The status badge goes from Reconnecting to Live and anything you missed fills in.

## Assumptions

- There is no login, as the brief allows. "Viewing as: Regular user / Moderator" is a switch, not security, and anyone can use it.
- Posting is anonymous, with an optional display name that is not verified.
- Each browser gets a random client ID, stored in `localStorage`, for rate limiting and report de-duplication. Clearing storage gives a new ID, which is why there is also a per-IP limit.
- One thread is shown at a time, chosen by the URL hash: `/#general` by default, or `/#any-name`. A thread exists once someone posts to it.
- The app runs as a single backend process (see DECISIONS.md, sections 2, 3 and 5).
- Moderators see the text of held or removed comments only in the review queue, not inline in the thread.
- "Approve" means "keep it visible". It also clears an AI hold.
- Without a Gemini key, the keyword checker stands in so the app works end to end. It is not real moderation.

## Tests

```bash
cd backend
pytest

cd frontend
npm test
```

The 31 backend tests cover:

- nesting and pagination, including no gaps or duplicates while new comments arrive
- both rate limits, the sliding window, and a burst of 10 parallel posts of which exactly 5 succeed
- removal placeholders, report de-duplication and the single queue entry per comment
- the AI flag and AI failure paths, and a late AI result not overriding a moderator
- live replay after a reconnect and after a server restart
- the sample data script

AI calls are replaced with a fake checker, so the tests need no key and no network.

The 8 frontend tests (Vitest) cover the thread state reducer in `threadState.js`, the trickiest frontend logic: reply previews, no duplicates when pages overlap, live comments held back while older pages are unloaded, your own post shown at once, a reply counted once when it arrives twice, and moderation updates applied in place. The components were checked by hand.

A GitHub Action (`.github/workflows/tests.yml`) runs the backend tests on Python 3.11 and 3.12, then the frontend tests and build on Node 22, on every push.

## Known limitations

- Rate limits and live connections are held in memory, so run exactly one backend worker. They reset when the server restarts.
- The `thread_events` table is never pruned, and removed comment text has no retention or hard-delete path.
- The role switch is a header, not authentication.
- The keyword fallback checker is for development only.

DECISIONS.md covers the in-memory limits and the removed-text retention. The role switch is out of scope for the brief, and pruning `thread_events` is not needed at this scale.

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
| `TRUST_PROXY`                                  | `false`                 | Read the client IP from the last `X-Forwarded-For` entry. Enable it behind a hosting proxy (Render, Railway, ...), otherwise every visitor shares the proxy's IP and its limit |
| `CORS_ORIGINS`                                 | `http://localhost:5173` | Comma-separated browser origins allowed to call the API                      |
| `SEED_ON_START`                                | `false`                 | Add the sample comments to an empty `general` thread at startup. For demos on hosts with no shell |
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

## Key files

```
backend/
  app/
    main.py        routes, WebSocket, background AI checks
    store.py       all SQL: comments, pagination, reports, queue, events
    db.py          schema and transactions
    ratelimit.py   sliding-window limiter
    hub.py         live event fan-out
    ai.py          Gemini checker and local fallback
    config.py      settings from environment
  tests/           pytest suite
  seed.py          sample data
  .env.example     backend settings (copy to .env)
frontend/
  src/
    App.jsx, main.jsx, api.js, styles.css
    components/
      ThreadView.jsx       loading, live events, pagination
      Comment.jsx          one comment and its replies (recursive)
      Composer.jsx         post and reply form with rate-limit countdown
      ModerationView.jsx   review queue
    hooks/
      useThreadSocket.js   WebSocket with catch-up on reconnect
      useCooldown.js       countdown after a 429
    state/
      threadState.js       normalised thread state
      threadState.test.js  reducer tests (Vitest)

WALKTHROUGH.md           file-by-file technical tour
.github/workflows/         CI: backend and frontend tests
PLAN.md                    the plan written before building
DECISIONS.md               design calls and trade-offs
```

## Deployment

Deployment is outside the brief, so only the essentials are listed here. The app is built to run as one backend process that also serves the built frontend (see "Single-server mode" above).

- Run exactly one worker, for example `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1`.
- Put the database on a persistent disk and point `DB_PATH` at it, or it resets on every deploy.
- Set `GEMINI_API_KEY`. Set `TRUST_PROXY=true` when running behind a hosting proxy (one proxy hop), otherwise all visitors share one IP address and one rate limit. Leave it `false` when the app is reachable directly.
- A reverse proxy must pass WebSocket upgrades through, and keep long-lived connections open.
- If the frontend is hosted on a different domain, set `VITE_API_BASE` to the backend URL before building and add the frontend's URL to `CORS_ORIGINS`.
