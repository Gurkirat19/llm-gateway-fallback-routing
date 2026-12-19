"""Per-provider circuit breaker: CLOSED -> OPEN after N consecutive
failures -> HALF_OPEN single trial probe after a cooldown -> CLOSED on
success (or back to OPEN on probe failure).

Half-open admits exactly ONE probe: allow() atomically claims the probe
slot, so a recovering provider is not hit by a thundering herd of every
queued request at once. The caller must record_success/record_failure
(or release_probe if it never actually called the provider)."""
from __future__ import annotations

import threading
import time
from enum import Enum


class State(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 3, reset_timeout_s: float = 30.0):
        self.failure_threshold = failure_threshold
        self.reset_timeout_s = reset_timeout_s
        self._failures = 0
        self._opened_at: float | None = None
        self._probe_in_flight = False
        self._lock = threading.Lock()

    @property
    def state(self) -> State:
        with self._lock:
            return self._state_locked()

    def _state_locked(self) -> State:
        if self._opened_at is None:
            return State.CLOSED
        if time.monotonic() - self._opened_at >= self.reset_timeout_s:
            return State.HALF_OPEN
        return State.OPEN

    def allow(self) -> bool:
        """CLOSED admits; OPEN rejects fast; HALF_OPEN admits one probe."""
        with self._lock:
            state = self._state_locked()
            if state is State.CLOSED:
                return True
            if state is State.OPEN:
                return False
            if self._probe_in_flight:
                return False
            self._probe_in_flight = True
            return True

    def release_probe(self) -> None:
        """Free the half-open probe slot without recording an outcome
        (e.g. the caller bailed before calling the provider)."""
        with self._lock:
            self._probe_in_flight = False

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None
            self._probe_in_flight = False

    def record_failure(self) -> None:
        with self._lock:
            self._probe_in_flight = False
            self._failures += 1
            if (self._state_locked() is State.HALF_OPEN
                    or self._failures >= self.failure_threshold):
                self._opened_at = time.monotonic()

    def snapshot(self) -> dict:
        with self._lock:
            return {"state": self._state_locked().value,
                    "consecutive_failures": self._failures,
                    "failure_threshold": self.failure_threshold,
                    "reset_timeout_s": self.reset_timeout_s}
