# Discussion Threads & Moderation Console

A threaded discussion app. People post comments, reply at any depth and report bad content. Every new comment is checked by AI in the background, and moderators work through one review queue of reported and AI-flagged comments. Everything updates live, and a viewer who loses the connection or sees the server restart catches up on what they missed.

- Backend: Python 3.11+, FastAPI, SQLite, WebSockets
- Frontend: React 19 and Vite
- AI check: Google Gemini (the free tier is enough), with a local fallback when no key is set
