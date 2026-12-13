# Decisions

The key technical decisions I made, why I chose them, the alternatives I considered, and the trade-offs involved. Sections 1 to 4 answer the four decisions in the brief. Section 5 covers smaller choices, and the last section says how I built it.

## 1. Removing a comment that has replies

Removal is a status change, not a delete. The comment becomes `[removed] This comment was removed by a moderator.` with the author hidden. Its replies stay and still load beneath it, and nobody can reply to a removed comment (409).

I rejected the alternatives. Deleting the replies with the parent punishes people who did nothing wrong, and one bad comment could wipe out a whole conversation. Leaving the replies orphaned shows readers answers to a question that is no longer there, with no sign that anything was taken down, and the orphans need a new place in the tree. The placeholder keeps the tree's shape, keeps the replies readable and shows that a moderator acted. I wrote "[removed]" and not "[deleted]" because the author did not delete it.

The original text stays in the database for the audit trail, but `public_view()` in `store.py` blanks the body unless the status is `visible` and hides the author once a comment is removed. Every public endpoint and live event goes through that one function, so removed text cannot leak.

Cost: removed text is kept. A real product would need a retention policy and a hard-delete path.

## 2. Rate limiting

With no login, I check two keys. A client ID, created once by the browser in `localStorage` and sent as `X-Client-Id`, is the closest thing to "one person". The IP address is the backstop, because a client ID is easy to reset.

The limits are 5 posts per 60 seconds per client ID and 20 per 60 seconds per IP, as sliding windows. The IP limit is looser because a school, office or mobile network can put many real people behind one address. Reports have their own limit of 10 per minute per client.

Going over returns `429` with a `Retry-After` header and `{message, retry_after}`. The Post button becomes a countdown ("Wait 22s") and the draft is kept. It is a short cooldown with no escalating blocks, because 5 a minute is already well above normal human pace.

- A fixed window would allow 5 posts at 0:59 and 5 more at 1:00. The sliding window does not, and a test covers it.
- Only successful posts count, so a failed post does not use up the allowance. In `post_comment()` the order is `retry_after()`, then `create_comment()`, then `record()` once the insert has succeeded.
- Those three steps are synchronous with no `await` between them, so on one event loop parallel requests cannot interleave. Ten parallel posts from one client let exactly 5 through, and a test fires 10 at once.
- `X-Forwarded-For` is ignored unless `TRUST_PROXY=true`, so a fake header cannot skip the IP limit. When it is on, only the last entry is used, because that is the one our own proxy appended. Entries before it come from the client and can be forged. Without the setting, a host that puts every user behind one proxy address would make all visitors share one limit.
- IPs stay in memory and are never written to the database.

Cost: the counters live in the process. A restart resets them and two servers would not share them, which would mean moving to Redis. The limiter is one small class, so that swap is contained. Someone who rotates both IPs and client IDs gets past it, and stopping that needs accounts.

## 3. Live updates

The server keeps one WebSocket per open thread and pushes `comment_created`, `comment_updated` (removal, AI hold, approval) and `queue_changed` to everyone viewing it.

Polling is either slow or wasteful, and it still has to work out what changed. Server-sent events would also have worked, since updates only flow one way. I chose WebSocket because FastAPI supports it directly and it uses the same proxy setup. The main advantage of SSE is its built-in `Last-Event-ID` resume, so I built the equivalent myself.

**A viewer disconnected for 30 seconds catches up in order, without a page reload.**

1. Every change writes an event row to `thread_events` in the same transaction as the change. A change never exists without its event, and event IDs only increase.
2. The first page load returns `last_event_id`, and the browser opens the socket with `?since=<that id>`.
3. When the connection drops the badge shows "Reconnecting", and the browser retries after 1, 2, 4 and 8 seconds, then every 10.
4. On reconnect it sends the last event ID it applied. The server replays everything after it, sends `ready`, and carries on live.

The same path works after a server restart, because the events are in the database. Tests cover both cases, and I also checked it by stopping and restarting the backend.

**No gaps.** The server registers the new socket and reads the backlog with no `await` between them, so every earlier event is replayed and every later one is pushed live.

**No duplicates.** The browser ignores any event ID it has already applied, and the thread state skips any comment it already has.

**Too far behind.** A viewer more than 500 events behind gets `resync` and reloads the first page, which is faster than replaying.

**Slow viewer.** Each socket has its own outbound queue. A viewer that cannot keep up is disconnected on its own and catches up on reconnect, so it cannot stall the others.

**Cost.** Delivery happens in the process, so this runs on one server. More than one would need Redis pub/sub or Postgres `LISTEN/NOTIFY`. The event table and catch-up logic would stay the same.

## 4. AI check and flagging

**What it returns.** The app calls `gemini-3.5-flash-lite` for two scores from 0 to 1, `spam` and `abuse`, plus category labels and a one-line reason. The comment's score is the higher of the two. The prompt says strong opinions, disagreement and mild rudeness are not abuse. The comment is sent inside tags as data, with explicit instructions to ignore any instructions within it. This reduces the risk of prompt injection, although it cannot guarantee that every attempt is handled correctly. If Gemini's own safety filter refuses the text, that counts as a flag (score 1.0), not a failure.

**Model and timeout.** The first model I configured, `gemini-3.8-flash`, was too slow for the 8-second timeout. Responses took roughly 11 to 56 seconds and some requests returned 503, so comments ended up `unchecked`. I switched to `gemini-3.5-flash-lite`, which answered in roughly 1 to 7 seconds, and raised the timeout to 12 seconds because 7 is close to 8. The model is set with `GEMINI_MODEL`.

**Tested with a real key:** normal opinion 0.0, rude but fair criticism 0.1 (not flagged), link spam 1.0, abuse 0.95, and a prompt-injection attempt did not override the prompt. That is a handful of cases, not proof that every comment is classified correctly.

**Threshold.** A comment is flagged at 0.7 or more (`AI_FLAG_THRESHOLD`). A false flag costs a moderator a few seconds, while a missed one stays visible, so it leans toward flagging. It is still high enough that borderline cases do not fill the queue.

**Visible or hidden.** While the check runs, a new comment is visible. Once flagged, it is hidden: the status becomes `pending_review`, readers see "held for review by a moderator", and replies are refused. It enters the queue with its score, categories and reason. Keep it makes it visible again and Remove it makes it a `[removed]` placeholder. The AI result is a signal, and the moderator decides.

**Slow or failing check.** The comment is visible straight away and checked in the background. Each attempt times out after 12 seconds, there are up to 3 attempts with backoff, and at most 3 checks run at once. If all fail, the comment stays visible, is marked `unchecked` and goes to the queue. A failed check is never treated as clean. Comments still `pending` after a restart are checked again on startup.

I did not hold every comment until the AI answers, because posting would feel broken whenever Gemini is slow and would stop when it is down. The price is a few seconds when a bad comment is visible. For a general discussion site I think that is right. For a children's platform I would hold first.

**With moderation.** AI flags and user reports share one queue with one entry per comment, listing every reason. After a moderator acts, a late AI result is recorded but cannot change the outcome. Reports alone never hide a comment, so a few people cannot take one down without a moderator. With no `GEMINI_API_KEY`, a keyword and link-count heuristic stands in so the app runs end to end, and `GET /api/health` shows which checker is active. It is not real moderation.

## 5. Smaller decisions

- **Data model.** One `comments` table with a `parent_id` (an adjacency list), so replies nest to any depth. Each row holds its status, AI result and queue state. Reports have their own table with a unique constraint on (comment, reporter), so the database blocks duplicates and not only the UI. I did not use a materialised path or nested sets, because they speed up reading a whole subtree, which the app never does, and make inserts harder.
- **Pagination.** Cursors on `(created_at, id)`, one level at a time, oldest first, with the first 3 replies sent alongside each top-level comment. Offset pagination breaks on a live thread because a new comment shifts every later page, and a test checks that cursors do not. Cost: a very deep chain takes one request per level.
- **SQLite in async handlers.** The `sqlite3` calls are synchronous and briefly block the event loop. I accepted that because each query is a short indexed read or single-row write on a local file, and one loop with `BEGIN IMMEDIATE` is what keeps "commit, then publish" in order. It stops being acceptable with a large database, a slow disk or heavy traffic, and the sign would be rising response times everywhere, including the WebSocket. Then I would move to Postgres with an async driver, plus Redis.

## How I built it

I used Anthropic's Claude Sonnet 5.5 through its regular chat interface on the free plan as an AI assistant. It generated much of the code and the initial drafts of these documents based on my instructions. I defined the project scope in `PLAN.md`, made the design decisions recorded here `DECISIONS.md`, reviewed the generated code, ran the automated tests, and manually tested the application using two browser windows. I also verified the Gemini integration using a real API key.

One issue occurred during development and was subsequently fixed. The initial Gemini model was too slow and frequently overloaded, causing comments to time out and be marked as `unchecked`. I investigated the latency, switched to a more suitable model and increased the timeout (Section 4).
