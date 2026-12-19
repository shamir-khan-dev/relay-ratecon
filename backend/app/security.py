"""Small stdlib security helpers for HTTP hardening.

The rate limiter is in-memory. It is enough for the single-instance demo
deployment; a multi-instance deployment should move counters to Redis or the
edge proxy.
"""

from __future__ import annotations

import time
from collections import deque
from threading import Lock

from app.config import Settings

DEFAULT_SESSION_SECRET = "dev-only-change-me"


class SlidingWindowLimiter:
    """Allow at most ``limit`` events per key inside ``window_seconds``."""

    def __init__(self, limit: int, window_seconds: float, clock=time.monotonic):
        self.limit = max(1, int(limit))
        self.window_seconds = float(window_seconds)
        self._clock = clock
        self._events: dict[str, deque[float]] = {}
        self._lock = Lock()

    def check(self, key: str) -> tuple[bool, int]:
        """Record one event and return ``(allowed, retry_after_seconds)``."""
        now = self._clock()
        cutoff = now - self.window_seconds
        with self._lock:
            events = self._events.setdefault(key, deque())
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= self.limit:
                retry = max(1, int(self.window_seconds - (now - events[0])) + 1)
                return False, retry
            events.append(now)
            # Prevent unbounded key growth from many one-off clients.
            if len(self._events) > 5000:
                for stale_key in [k for k, v in self._events.items() if not v]:
                    self._events.pop(stale_key, None)
            return True, 0


def validate_runtime_settings(settings: Settings) -> None:
    """Refuse unsafe production configuration before serving traffic."""
    if settings.app_env != "production":
        return
    secret = (settings.session_secret or "").strip()
    if secret == DEFAULT_SESSION_SECRET or len(secret) < 32:
        raise RuntimeError(
            "SESSION_SECRET must be a unique random value of at least 32 characters in production."
        )
    origin = (settings.frontend_origin or "").strip()
    if not origin.startswith("https://"):
        raise RuntimeError("FRONTEND_ORIGIN must be an https:// URL in production.")
