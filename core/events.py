"""
core/events.py — a thread-safe event bus.

Anything that happens (status change, a message said or heard) is published
here; any number of listeners subscribe (the web UI today, a phone app or a
log file later) without the publishers knowing about them.

Event shapes:
    {"type": "status",  "status": "idle" | "listening" | "thinking" | "speaking"}
    {"type": "message", "role": "user" | "jarvis", "text": "..."}
"""

import logging
import threading
from collections import deque
from typing import Callable

log = logging.getLogger(__name__)

Event = dict
Subscriber = Callable[[Event], None]


class EventBus:
    def __init__(self, history_size: int = 50):
        self._subscribers: list[Subscriber] = []
        self._lock = threading.Lock()
        self._messages: deque[Event] = deque(maxlen=history_size)
        self._status = "initializing"

    def subscribe(self, fn: Subscriber) -> Callable[[], None]:
        """Register a listener. Returns a function that unsubscribes it."""
        with self._lock:
            self._subscribers.append(fn)

        def unsubscribe():
            with self._lock:
                if fn in self._subscribers:
                    self._subscribers.remove(fn)
        return unsubscribe

    def publish(self, event_type: str, **data):
        event = {"type": event_type, **data}
        with self._lock:
            if event_type == "message":
                self._messages.append(event)
            elif event_type == "status":
                self._status = data.get("status", self._status)
            subscribers = list(self._subscribers)
        for fn in subscribers:
            try:
                fn(event)
            except Exception as e:
                log.warning(f"⚠️  Event subscriber failed: {e}", exc_info=True)

    def snapshot(self) -> list[Event]:
        """Recent messages plus the current status, for a client that just connected."""
        with self._lock:
            return [*self._messages, {"type": "status", "status": self._status}]


bus = EventBus()
