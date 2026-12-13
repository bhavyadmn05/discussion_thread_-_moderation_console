# Decisions

Running notes on the design calls I made while building: what I chose, why, what I rejected and what it costs.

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
- `X-Forwarded-For` is ignored unless `TRUST_PROXY=true`, so a fake header cannot skip the IP limit.
- IPs stay in memory and are never written to the database.

Cost: the counters live in the process. A restart resets them and two servers would not share them, which would mean moving to Redis. The limiter is one small class, so that swap is contained. Someone who rotates both IPs and client IDs gets past it, and stopping that needs accounts.

## 4. AI check and flagging

**What it returns.** The app calls `gemini-3.5-flash-lite` for two scores from 0 to 1, `spam` and `abuse`, plus category labels and a one-line reason. The comment's score is the higher of the two. The prompt says strong opinions, disagreement and mild rudeness are not abuse. The comment is sent inside tags as data, with explicit instructions to ignore any instructions within it. This reduces the risk of prompt injection, although it cannot guarantee that every attempt is handled correctly. If Gemini's own safety filter refuses the text, that counts as a flag (score 1.0), not a failure.

**Model and timeout.** The first model I configured, `gemini-3.8-flash`, was too slow for the 8-second timeout. Responses took roughly 11 to 56 seconds and some requests returned 503, so comments ended up `unchecked`. I switched to `gemini-3.5-flash-lite`, which answered in roughly 1 to 7 seconds, and raised the timeout to 12 seconds because 7 is close to 8. The model is set with `GEMINI_MODEL`.

**Tested with a real key:** normal opinion 0.0, rude but fair criticism 0.1 (not flagged), link spam 1.0, abuse 0.95, and a prompt-injection attempt did not override the prompt. That is a handful of cases, not proof that every comment is classified correctly.

## 5. Smaller decisions

- **Data model.** One `comments` table with a `parent_id` (an adjacency list), so replies nest to any depth. Each row holds its status, AI result and queue state. Reports have their own table with a unique constraint on (comment, reporter), so the database blocks duplicates and not only the UI. I did not use a materialised path or nested sets, because they speed up reading a whole subtree, which the app never does, and make inserts harder.
- **Pagination.** Cursors on `(created_at, id)`, one level at a time, oldest first, with the first 3 replies sent alongside each top-level comment. Offset pagination breaks on a live thread because a new comment shifts every later page, and a test checks that cursors do not. Cost: a very deep chain takes one request per level.
