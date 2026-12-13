"""Runtime settings, read from environment variables (and an optional .env file)."""

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


def _env(name: str, default: str) -> str:
    return os.getenv(name, default)


@dataclass
class Settings:
    db_path: str = field(default_factory=lambda: _env("DB_PATH", "data.db"))

    # AI check. Without a key the app falls back to a small local heuristic
    # so it still runs end to end in development.
    gemini_api_key: str = field(default_factory=lambda: _env("GEMINI_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: _env("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    ai_flag_threshold: float = field(default_factory=lambda: float(_env("AI_FLAG_THRESHOLD", "0.7")))
    ai_timeout_seconds: float = field(default_factory=lambda: float(_env("AI_TIMEOUT_SECONDS", "12")))
    ai_max_attempts: int = field(default_factory=lambda: int(_env("AI_MAX_ATTEMPTS", "3")))
    ai_max_concurrency: int = field(default_factory=lambda: int(_env("AI_MAX_CONCURRENCY", "3")))

    # Rate limits: a strict per-client limit plus a looser per-IP limit.
    rate_client_limit: int = field(default_factory=lambda: int(_env("RATE_CLIENT_LIMIT", "5")))
    rate_client_window: float = field(default_factory=lambda: float(_env("RATE_CLIENT_WINDOW", "60")))
    rate_ip_limit: int = field(default_factory=lambda: int(_env("RATE_IP_LIMIT", "20")))
    rate_ip_window: float = field(default_factory=lambda: float(_env("RATE_IP_WINDOW", "60")))
    report_client_limit: int = field(default_factory=lambda: int(_env("REPORT_CLIENT_LIMIT", "10")))
    report_client_window: float = field(default_factory=lambda: float(_env("REPORT_CLIENT_WINDOW", "60")))

    # Only enable behind a reverse proxy you control, otherwise clients can
    # spoof X-Forwarded-For and dodge the IP limit. With one trusted proxy in
    # front, the last X-Forwarded-For entry is the real client address.
    trust_proxy: bool = field(default_factory=lambda: _env("TRUST_PROXY", "false").lower() == "true")

    # Fill an empty "general" thread with sample comments at startup (for demos
    # on hosts without a shell). Does nothing if the thread already has comments.
    seed_on_start: bool = field(default_factory=lambda: _env("SEED_ON_START", "false").lower() == "true")

    cors_origins: list[str] = field(
        default_factory=lambda: [o.strip() for o in _env("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
    )

    # Max events replayed to a reconnecting client before we ask it to reload instead.
    max_replay_events: int = field(default_factory=lambda: int(_env("MAX_REPLAY_EVENTS", "500")))
