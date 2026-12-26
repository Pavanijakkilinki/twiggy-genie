"""Lightweight in-memory sliding-window rate limiter (zero extra dependencies)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict

from app.utils.exceptions import AppError


class SlidingWindowRateLimiter:
    """Thread-safe sliding-window rate limiter keyed by IP / identifier."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, dq: Deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while dq and dq[0] <= cutoff:
            dq.popleft()

    def check_and_record(self, key: str, message: str = "Too many requests. Please try again later.") -> None:
        now = time.monotonic()
        with self._lock:
            dq = self._hits[key]
            self._prune(dq, now)
            if len(dq) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - dq[0])) + 1)
                raise AppError(
                    message=message,
                    status_code=429,
                    code="RATE_LIMITED",
                    details={"retry_after_seconds": retry_after},
                )
            dq.append(now)

    def assert_not_limited(self, key: str, message: str = "Too many failed attempts. Please try again later.") -> None:
        now = time.monotonic()
        with self._lock:
            dq = self._hits[key]
            self._prune(dq, now)
            if len(dq) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - dq[0])) + 1)
                raise AppError(
                    message=message,
                    status_code=429,
                    code="RATE_LIMITED",
                    details={"retry_after_seconds": retry_after},
                )

    def record_failure(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            dq = self._hits[key]
            self._prune(dq, now)
            dq.append(now)

    def reset_key(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


# Shared limiters for Restaurant Owner authentication endpoints
owner_login_ip_limiter = SlidingWindowRateLimiter(max_requests=12, window_seconds=900)
owner_register_ip_limiter = SlidingWindowRateLimiter(max_requests=8, window_seconds=900)
owner_verify_ip_limiter = SlidingWindowRateLimiter(max_requests=15, window_seconds=900)
owner_forgot_ip_limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=900)
owner_forgot_email_limiter = SlidingWindowRateLimiter(max_requests=3, window_seconds=900)
owner_reset_ip_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=900)
admin_login_ip_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=900)
