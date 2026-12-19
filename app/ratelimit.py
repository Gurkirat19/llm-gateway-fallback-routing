"""Token-bucket rate limiting.

Default: in-process bucket per team (correct for a single instance).
Optional: if REDIS_URL is set *and* the `redis` package is installed, the
same bucket runs in Redis via an atomic Lua script so multiple gateway
replicas share one limit. Any Redis problem falls back to in-memory and is
reported in /health — rate limiting never takes the gateway down.
"""
from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger("gateway.ratelimit")

_LUA = """
local key = KEYS[1]
local capacity = tonumber(ARGV[1]); local refill = tonumber(ARGV[2])
local now = tonumber(ARGV[3]); local cost = tonumber(ARGV[4])
local data = redis.call('HMGET', key, 'tokens', 'ts')
local tokens = tonumber(data[1]) or capacity
local ts = tonumber(data[2]) or now
tokens = math.min(capacity, tokens + (now - ts) * refill)
if tokens >= cost then
  tokens = tokens - cost
  redis.call('HMSET', key, 'tokens', tokens, 'ts', now)
  redis.call('EXPIRE', key, 3600)
  return {1, tokens, 0}
end
local retry = (cost - tokens) / refill
redis.call('HMSET', key, 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', key, 3600)
return {0, tokens, retry}
"""


class InMemoryTokenBucket:
    backend = "in-memory"

    def __init__(self) -> None:
        self._state: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def try_acquire(self, key: str, capacity: float, refill_per_sec: float,
                    cost: float = 1.0) -> tuple[bool, float, float]:
        """Returns (allowed, tokens_remaining, retry_after_seconds)."""
        now = time.monotonic()
        with self._lock:
            tokens, ts = self._state.get(key, (capacity, now))
            tokens = min(capacity, tokens + (now - ts) * refill_per_sec)
            if tokens >= cost:
                tokens -= cost
                self._state[key] = (tokens, now)
                return True, tokens, 0.0
            self._state[key] = (tokens, now)
            retry = (cost - tokens) / refill_per_sec if refill_per_sec else 60.0
            return False, tokens, retry

    def peek(self, key: str, capacity: float, refill_per_sec: float) -> float:
        now = time.monotonic()
        with self._lock:
            tokens, ts = self._state.get(key, (capacity, now))
            return min(capacity, tokens + (now - ts) * refill_per_sec)


class RedisTokenBucket:
    backend = "redis"

    def __init__(self, url: str):
        import redis  # optional dependency, imported lazily

        self._client = redis.Redis.from_url(url, socket_timeout=2)
        self._client.ping()
        self._script = self._client.register_script(_LUA)
        self._fallback = InMemoryTokenBucket()

    def try_acquire(self, key, capacity, refill_per_sec, cost=1.0):
        try:
            allowed, remaining, retry = self._script(
                keys=[f"gw:bucket:{key}"],
                args=[capacity, refill_per_sec, time.time(), cost])
            return bool(allowed), float(remaining), float(retry)
        except Exception as exc:  # degrade, never fail open silently in logs
            log.warning("Redis rate-limit failed (%s); using in-memory", type(exc).__name__)
            return self._fallback.try_acquire(key, capacity, refill_per_sec, cost)

    def peek(self, key, capacity, refill_per_sec):
        try:
            tokens, ts = self._client.hmget(f"gw:bucket:{key}", "tokens", "ts")
            if tokens is None:
                return capacity
            elapsed = time.time() - float(ts or time.time())
            return min(capacity, float(tokens) + elapsed * refill_per_sec)
        except Exception:
            return self._fallback.peek(key, capacity, refill_per_sec)


def make_rate_limiter(redis_url: str | None):
    if redis_url:
        try:
            return RedisTokenBucket(redis_url)
        except Exception as exc:
            # Type only: the exception text can embed the Redis URL
            # (including its password) — never log credentials.
            log.warning("REDIS_URL set but Redis unavailable (%s); "
                        "falling back to in-memory token bucket",
                        type(exc).__name__)
    return InMemoryTokenBucket()
