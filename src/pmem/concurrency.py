"""Per-provider request pacing and adaptive admission for concurrent LLM calls."""

from __future__ import annotations

import time
from datetime import timezone
from email.utils import parsedate_to_datetime
from threading import Condition, Lock


class RequestPacer:
    """Space one provider's request starts; disabled when requests_per_second is None."""

    def __init__(self, requests_per_second: float | None = None) -> None:
        if requests_per_second is not None and requests_per_second <= 0:
            raise ValueError("requests_per_second must be positive")
        self._interval = 1 / requests_per_second if requests_per_second else 0.0
        self._next_start = 0.0
        self._lock = Lock()

    def wait(self) -> None:
        if not self._interval:
            return
        with self._lock:
            delay = self._next_start - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            # Pace actual departures, not reservations that can expire in a queue.
            self._next_start = time.monotonic() + self._interval


class RequestCancelled(RuntimeError):
    """A request was cancelled while waiting for provider admission."""


class RateLimitWaitExceeded(RuntimeError):
    """A request exceeded its configured cumulative 429 recovery window."""


def retry_after_seconds(value: str | None, *, now: float | None = None) -> float | None:
    """Parse Retry-After delta-seconds or an HTTP date into a nonnegative delay."""
    if value is None:
        return None
    try:
        return max(0.0, float(value.strip()))
    except ValueError:
        pass
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    wall_now = time.time() if now is None else now
    return max(0.0, parsed.timestamp() - wall_now)


class AdaptiveRequestGate:
    """Provider-shared additive-increase/multiplicative-decrease request gate."""

    def __init__(self, *, ceiling: int, initial: int = 1,
                 max_rate_limit_wait_s: float = 300.0) -> None:
        if ceiling < 1 or not 1 <= initial <= ceiling:
            raise ValueError("request gate limits must satisfy 1 <= initial <= ceiling")
        if max_rate_limit_wait_s <= 0:
            raise ValueError("max_rate_limit_wait_s must be positive")
        self.ceiling = ceiling
        self.max_rate_limit_wait_s = max_rate_limit_wait_s
        self._window = initial
        self._active = 0
        self._success_credit = 0
        self._consecutive_429 = 0
        self._rate_limits = 0
        self._wait_seconds = 0.0
        self._cooldown_until = 0.0
        self._start_interval = 0.0
        self._next_start = 0.0
        self._cancelled = False
        self._condition = Condition()

    @property
    def window(self) -> int:
        with self._condition:
            return self._window

    def acquire(self, *, deadline: float | None = None) -> None:
        with self._condition:
            while True:
                if self._cancelled:
                    raise RequestCancelled("request cancelled while waiting for provider capacity")
                now = time.monotonic()
                if deadline is not None and now >= deadline:
                    raise RateLimitWaitExceeded("maximum rate-limit wait exceeded")
                if now >= max(self._cooldown_until, self._next_start) and self._active < self._window:
                    self._active += 1
                    self._next_start = now + self._start_interval
                    return
                delays = [0.1]
                if self._cooldown_until > now:
                    delays.append(self._cooldown_until - now)
                if deadline is not None:
                    delays.append(max(0.0, deadline - now))
                started = time.monotonic()
                self._condition.wait(min(delays))
                self._wait_seconds += time.monotonic() - started

    def observe(self, status: int | None, *, retry_after: str | None = None) -> None:
        with self._condition:
            if self._active < 1:
                raise RuntimeError("request gate observed a response without an active request")
            self._active -= 1
            if status == 429:
                self._rate_limits += 1
                self._consecutive_429 += 1
                self._success_credit = 0
                self._window = max(1, self._window // 2)
                self._start_interval = min(30.0, max(0.1, self._start_interval * 2))
                fallback = min(2 ** min(self._consecutive_429 - 1, 5), 30.0)
                delay = max(fallback, retry_after_seconds(retry_after) or 0.0)
                self._cooldown_until = max(self._cooldown_until, time.monotonic() + delay)
            elif status == 200 and time.monotonic() >= self._cooldown_until:
                self._consecutive_429 = 0
                self._success_credit += 1
                if self._success_credit >= self._window:
                    self._window = min(self.ceiling, self._window + 1)
                    self._success_credit = 0
                    self._start_interval *= 0.9
            self._condition.notify_all()

    def cancel(self) -> None:
        with self._condition:
            self._cancelled = True
            self._condition.notify_all()

    def snapshot(self) -> dict:
        with self._condition:
            return {
                "window": self._window,
                "ceiling": self.ceiling,
                "active": self._active,
                "rate_limits": self._rate_limits,
                "wait_seconds": self._wait_seconds,
                "start_interval_seconds": self._start_interval,
                "cooldown_remaining_seconds": max(0.0, self._cooldown_until - time.monotonic()),
            }
