"""Small stdlib security helpers for HTTP hardening.

The rate limiter is in-memory. It is enough for the single-instance demo
deployment; a multi-instance deployment should move counters to Redis or the
edge proxy.
"""

from __future__ import annotations

import ipaddress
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
        self._last_sweep = float("-inf")

    def _sweep(self, now: float) -> None:
        cutoff = now - self.window_seconds
        stale: list[str] = []
        for key, events in self._events.items():
            while events and events[0] <= cutoff:
                events.popleft()
            if not events:
                stale.append(key)
        for key in stale:
            self._events.pop(key, None)
        self._last_sweep = now

    def check(self, key: str) -> tuple[bool, int]:
        """Record one event and return ``(allowed, retry_after_seconds)``."""
        now = self._clock()
        cutoff = now - self.window_seconds
        with self._lock:
            # Expire keys that are never revisited so one-off clients cannot
            # grow memory forever, even behind rotating forwarded addresses.
            if now - self._last_sweep >= self.window_seconds or len(self._events) > 5000:
                self._sweep(now)
            events = self._events.setdefault(key, deque())
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= self.limit:
                retry = max(1, int(self.window_seconds - (now - events[0])) + 1)
                return False, retry
            events.append(now)
            return True, 0


def _is_internal_peer(peer: str) -> bool:
    try:
        address = ipaddress.ip_address(peer)
    except ValueError:
        return False
    return address.is_loopback or address.is_private or address.is_link_local


def client_ip(request) -> str:  # request: starlette Request (kept loose for tests)
    """Best-effort client IP without letting untrusted peers spoof the key.

    Forwarded headers are used only when the direct peer is a loopback or
    private-network proxy (Next.js rewrite, cloudflared, Render edge). The
    rightmost public address is the one added by the nearest trusted proxy;
    attacker-supplied leftmost values are ignored.
    """
    peer = request.client.host if request.client else "unknown"
    if not _is_internal_peer(peer):
        return peer
    forwarded = request.headers.get("x-forwarded-for", "")
    valid: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for part in forwarded.split(","):
        candidate = part.strip()
        if not candidate:
            continue
        try:
            address = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if address.is_unspecified or address.is_multicast:
            continue
        valid.append(address)
    public = [
        str(address)
        for address in valid
        if not (address.is_private or address.is_loopback or address.is_link_local or address.is_reserved)
    ]
    if public:
        return public[-1]
    if valid:
        return str(valid[-1])
    return peer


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
