# Plan: Discussion Threads & Moderation Console

A threaded discussion platform with nested comments, reporting, AI-assisted moderation, and live updates. Includes a simple User/Moderator role switch instead of full authentication.

**Stack:** React + Vite, Python + FastAPI, SQLite, WebSockets, Google Gemini.

## Approach

- **Data model:** Use `parent_id` for nested comments, with separate tables for reports and thread events.
- **Pagination:** Use cursor-based pagination for top-level comments and load replies on demand.
- **Comment removal:** Show a `[removed]` placeholder while preserving replies.
- **Rate limiting:** Use sliding-window limits with browser client IDs and IP-based protection.
- **Reporting and moderation:** Combine user reports and AI-flagged comments in one queue for moderator review.
- **AI moderation:** Check new comments for spam and abuse using Google Gemini in the background.
- **Live updates:** Use WebSockets for comment and moderation updates, with reconnection support.
- **Testing:** Cover pagination, rate limits, moderation and live updates with automated tests.

<p align="center">
  <img src="docs/build-order.png" alt="Build order: database and comments API, rate limiting, reports and moderation, AI check, WebSockets, then testing, with the React interface built alongside each step" width="500">
</p>

## Deliberately left out

Authentication, multi-server deployment, comment editing, voting, notifications and advanced AI moderation features.
