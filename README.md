# Discussion Threads & Moderation Console

A threaded discussion app. People post comments, reply at any depth and report bad content. Every new comment is checked by AI in the background, and moderators work through one review queue of reported and AI-flagged comments. Everything updates live, and a viewer who loses the connection or sees the server restart catches up on what they missed.

- Backend: Python 3.11+, FastAPI, SQLite, WebSockets
- Frontend: React 19 and Vite
- AI check: Google Gemini (the free tier is enough), with a local fallback when no key is set

## Configuration

All settings live in `backend/.env` (see `backend/.env.example`) and all are optional.

| Variable                                       | Default                 | What it does                                                                 |
| ---------------------------------------------- | ----------------------- | ---------------------------------------------------------------------------- |
| `DB_PATH`                                      | `data.db`               | SQLite file path                                                             |
| `CORS_ORIGINS`                                 | `http://localhost:5173` | Comma-separated browser origins allowed to call the API                      |

## API

Every request sends `X-Client-Id`, a random ID the browser keeps.

| Method | Path                                                            | Notes                                                                                                                                          |
| ------ | --------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| GET    | `/api/threads/{thread}/comments?parent_id&cursor&limit&preview` | One level of the tree. Returns `items`, `next_cursor` and `last_event_id`                                                                      |
| POST   | `/api/threads/{thread}/comments`                                | Body `{body, parent_id?, author_name?}`. Returns 201, 404 for an unknown parent, 409 when the parent is removed or held |
