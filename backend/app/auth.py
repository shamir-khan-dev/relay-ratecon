"""Signed-cookie session helpers for the demo workspace."""

from __future__ import annotations

import hashlib
import hmac
import time

SESSION_COOKIE = "relay_session"
SESSION_TTL_SECONDS = 7 * 24 * 60 * 60


def sign_session(user_id: str, secret: str, ttl_seconds: int = SESSION_TTL_SECONDS, now: int | None = None) -> str:
    exp = int(now if now is not None else time.time()) + ttl_seconds
    payload = f"{user_id}.{exp}"
    signature = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def verify_session(token: str | None, secret: str, now: int | None = None) -> str | None:
    if not token or not secret:
        return None
    parts = token.split(".")
    if len(parts) != 3:
        return None
    user_id, exp_text, signature = parts
    try:
        exp = int(exp_text)
    except ValueError:
        return None
    current = int(now if now is not None else time.time())
    if exp < current:
        return None
    payload = f"{user_id}.{exp_text}"
    expected = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return None
    return user_id
