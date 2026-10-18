import threading
import time
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest

from pmem.concurrency import (AdaptiveRequestGate, RateLimitWaitExceeded,
                              RequestCancelled, RequestPacer, retry_after_seconds)


def test_adaptive_gate_grows_gradually_and_halves_on_429():
    gate = AdaptiveRequestGate(ceiling=4)
    assert gate.window == 1
    for expected in (2, 3, 4):
        for _ in range(gate.window):
            gate.acquire()
            gate.observe(200)
        assert gate.window == expected

    gate.acquire()
    gate.observe(429, retry_after="0")
    snapshot = gate.snapshot()
    assert snapshot["window"] == 2
    assert snapshot["ceiling"] == 4
    assert snapshot["rate_limits"] == 1


def test_cooldown_successes_do_not_regrow_window_and_recovery_is_paced(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr("pmem.concurrency.time.monotonic", lambda: clock[0])
    gate = AdaptiveRequestGate(ceiling=4, initial=4)
    for _ in range(4):
        gate.acquire()
    gate.observe(429, retry_after="2")
    for _ in range(3):
        gate.observe(200)
    assert gate.window == 2
    assert gate.snapshot()["start_interval_seconds"] == 0.1
    clock[0] = 103.0
    gate.acquire()
    gate.observe(200)
    # First successful recovery request does not admit a burst behind it.
    clock[0] = 103.01
    waits = []
    def wait_for_capacity(delay):
        waits.append(delay)
        clock[0] += delay
    monkeypatch.setattr(gate._condition, "wait", wait_for_capacity)
    gate.acquire()
    assert waits
    assert clock[0] >= 103.1
    gate.observe(200)
    assert gate.window == 3
    assert gate.snapshot()["start_interval_seconds"] < 0.1


def test_request_gate_enforces_combined_inflight_ceiling():
    gate = AdaptiveRequestGate(ceiling=2, initial=2)
    lock = threading.Lock()
    active = peak = 0

    def request():
        nonlocal active, peak
        gate.acquire()
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.01)
        with lock:
            active -= 1
        gate.observe(None)

    threads = [threading.Thread(target=request) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert peak == 2


def test_retry_after_parses_seconds_and_http_date():
    now = datetime.now(timezone.utc)
    future = format_datetime(now + timedelta(seconds=5), usegmt=True)
    assert retry_after_seconds("2.5", now=now.timestamp()) == 2.5
    assert retry_after_seconds(future, now=now.timestamp()) == pytest.approx(5, abs=1)
    assert retry_after_seconds("not-a-delay") is None


def test_rate_limit_wait_is_bounded_and_cancellable():
    gate = AdaptiveRequestGate(ceiling=1, max_rate_limit_wait_s=0.02)
    gate.acquire()
    gate.observe(429)
    with pytest.raises(RateLimitWaitExceeded):
        gate.acquire(deadline=time.monotonic() + 0.02)

    held = AdaptiveRequestGate(ceiling=1)
    held.acquire()
    errors = []

    def blocked():
        try:
            held.acquire()
        except Exception as exc:
            errors.append(exc)

    thread = threading.Thread(target=blocked)
    thread.start()
    time.sleep(0.01)
    held.cancel()
    thread.join(timeout=0.2)
    assert not thread.is_alive()
    assert len(errors) == 1 and isinstance(errors[0], RequestCancelled)


def test_pacer_does_not_bank_slots_when_a_waiter_wakes_late(monkeypatch):
    clock = [100.0]
    sleeps = []
    monkeypatch.setattr("pmem.concurrency.time.monotonic", lambda: clock[0])

    def late_sleep(delay):
        sleeps.append(delay)
        clock[0] += delay + (1.0 if len(sleeps) == 1 else 0.0)

    monkeypatch.setattr("pmem.concurrency.time.sleep", late_sleep)
    pacer = RequestPacer(2)
    starts = []
    for _ in range(3):
        pacer.wait()
        starts.append(clock[0])
    assert all(b - a >= 0.5 for a, b in zip(starts, starts[1:]))
