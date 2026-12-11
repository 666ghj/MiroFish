"""Simple in-process rate limiting for expensive API routes.

The limiter keeps a fixed-window counter per bucket and client. It is meant
for the single-process setup this project uses (``run.py`` and the Docker
image). A deployment with several workers limits each worker separately.
"""

import math
import threading
import time
from functools import wraps

from flask import current_app, jsonify, request

from .locale import t

MAX_ENTRIES = 10000


class FixedWindowLimiter:
    """Count requests per bucket and client in a fixed time window."""

    def __init__(self, limits: dict[str, int], window_seconds: int = 60,
                 clock=time.monotonic):
        self._limits = dict(limits)
        self._window_seconds = window_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: dict[tuple[str, str], tuple[float, int]] = {}

    def check(self, bucket: str, client: str) -> float | None:
        """Return None when allowed, or the seconds to wait before a retry."""
        limit = self._limits.get(bucket)
        if not limit or limit <= 0:
            return None

        now = self._clock()
        key = (bucket, client)
        with self._lock:
            start, count = self._entries.get(key, (now, 0))
            if now - start >= self._window_seconds:
                start, count = now, 0
            if count >= limit:
                return max(self._window_seconds - (now - start), 0.0)
            if len(self._entries) > MAX_ENTRIES:
                self._prune(now, key)
            self._entries[key] = (start, count + 1)
            return None

    def _prune(self, now: float, keep: tuple[str, str]) -> None:
        """Drop windows that already ended, so the store cannot grow forever."""
        expired = [
            key
            for key, (start, _count) in self._entries.items()
            if key != keep and now - start >= self._window_seconds
        ]
        for key in expired:
            del self._entries[key]


def rate_limit(bucket: str):
    """Reject a request with 429 when its bucket is over the limit.

    The limiter lives in ``app.extensions``. An app without one (tests that
    build a bare Flask app) lets every request through.
    """

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            limiter = current_app.extensions.get("rate_limiter")
            if limiter is not None:
                wait = limiter.check(bucket, request.remote_addr or "unknown")
                if wait is not None:
                    response = jsonify({
                        "success": False,
                        "error": t("api.rateLimited"),
                    })
                    response.headers["Retry-After"] = str(max(1, math.ceil(wait)))
                    return response, 429
            return view(*args, **kwargs)

        return wrapped

    return decorator
