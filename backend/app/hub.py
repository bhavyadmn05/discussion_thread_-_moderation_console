"""Live-update fan-out to WebSocket viewers.

Ordering guarantee: `publish` is synchronous and is called right after a
transaction commits, with no `await` in between. The event loop is single
threaded, so events land in every viewer's outbox in commit order. Each
viewer has its own outbox and writer task, so one slow viewer can't delay
the others."""

import asyncio
from dataclasses import dataclass, field

OUTBOX_LIMIT = 1000


@dataclass(eq=False)
class Viewer:
    thread_id: str
    outbox: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=OUTBOX_LIMIT))
    overflowed: bool = False

    def push(self, message: dict) -> None:
        if self.overflowed:
            return
        try:
            self.outbox.put_nowait(message)
        except asyncio.QueueFull:
            # Too far behind. Drop the connection; the client reconnects and
            # catches up from its last event ID (or reloads if too far behind).
            self.overflowed = True
            while not self.outbox.empty():
                self.outbox.get_nowait()
            self.outbox.put_nowait({"type": "_close"})


class Hub:
    def __init__(self):
        self._viewers: dict[str, set[Viewer]] = {}

    def add(self, viewer: Viewer) -> None:
        self._viewers.setdefault(viewer.thread_id, set()).add(viewer)

    def remove(self, viewer: Viewer) -> None:
        viewers = self._viewers.get(viewer.thread_id)
        if viewers is not None:
            viewers.discard(viewer)
            if not viewers:
                del self._viewers[viewer.thread_id]

    def publish(self, events: list[dict]) -> None:
        for event in events:
            for viewer in list(self._viewers.get(event["thread_id"], ())):
                viewer.push(event)

    def viewer_count(self, thread_id: str) -> int:
        return len(self._viewers.get(thread_id, ()))
