# Decisions

Running notes on the design calls I made while building: what I chose, why, what I rejected and what it costs.

## 5. Smaller decisions

- **Data model.** One `comments` table with a `parent_id` (an adjacency list), so replies nest to any depth. Each row holds its status, AI result and queue state. Reports have their own table with a unique constraint on (comment, reporter), so the database blocks duplicates and not only the UI. I did not use a materialised path or nested sets, because they speed up reading a whole subtree, which the app never does, and make inserts harder.
- **Pagination.** Cursors on `(created_at, id)`, one level at a time, oldest first, with the first 3 replies sent alongside each top-level comment. Offset pagination breaks on a live thread because a new comment shifts every later page, and a test checks that cursors do not. Cost: a very deep chain takes one request per level.
