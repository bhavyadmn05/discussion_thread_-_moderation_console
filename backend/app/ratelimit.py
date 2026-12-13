"""In-memory sliding-window rate limiting.

Single-process only: state lives in this process's memory. That is a
deliberate choice for this project (see DECISIONS.md); with several backend
instances this would move to Redis."""

import math
import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    """Allows at most `limit` hits per key in any rolling `window` seconds.

    A sliding log is exact (no burst at window edges like a fixed window) and
    cheap at our limits: at most `limit` timestamps are kept per key."""

    def __init__(self, limit: int, window: float, clock=time.monotonic):
        self.limit = limit
        self.window = window
        self.clock = clock
        self._hits: dict[str, deque] = defaultdict(deque)

    def _prune(self, key: str, now: float) -> deque:
        hits = self._hits[key]
        while hits and now - hits[0] >= self.window:
            hits.popleft()
        if not hits:
            del self._hits[key]  # don't keep empty entries for every visitor forever
            return deque()
        return hits

    def retry_after(self, key: str) -> float:
        """Seconds until the key may act again; 0 if allowed now."""
        now = self.clock()
        hits = self._prune(key, now)
        if len(hits) < self.limit:
            return 0.0
        return self.window - (now - hits[0])

    def record(self, key: str) -> None:
        self._hits[key].append(self.clock())


class PostLimiter:
    """Both limits must pass. The client limit is the real one; the IP limit is
    looser so people sharing one IP (office, college Wi-Fi) aren't blocked
    together, but clearing localStorage to get a fresh client ID doesn't give
    unlimited posting either."""

    def __init__(self, client: SlidingWindowLimiter, ip: SlidingWindowLimiter):
        self.client = client
        self.ip = ip

    def retry_after(self, client_id: str, ip: str) -> int:
        wait = max(self.client.retry_after(client_id), self.ip.retry_after(ip))
        return math.ceil(wait) if wait > 0 else 0

    def record(self, client_id: str, ip: str) -> None:
        self.client.record(client_id)
        self.ip.record(ip)
