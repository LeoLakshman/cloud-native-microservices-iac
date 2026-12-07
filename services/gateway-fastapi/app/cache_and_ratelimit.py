"""Redis read-through cache, telemetry counters, and token-bucket rate limiter."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any


@dataclass
class RateLimitDecision:
    """Result of a token-bucket rate-limit check."""

    allowed: bool
    remaining: int
    limit: int
    retry_after_seconds: float


class InMemoryAsyncRedis:
    """Async in-memory Redis-compatible fallback when no external Redis server is configured."""

    def __init__(self) -> None:
        self._store: dict[str, tuple[str, float | None]] = {}

    async def ping(self) -> bool:
        return True

    async def get(self, key: str) -> str | None:
        entry = self._store.get(key)
        if entry is None:
            return None
        value, expires_at = entry
        if expires_at is not None and time.monotonic() >= expires_at:
            self._store.pop(key, None)
            return None
        return value

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        expires_at = (time.monotonic() + ex) if ex is not None else None
        self._store[key] = (value, expires_at)
        return True

    async def aclose(self) -> None:
        return None


class MetricsTracker:
    """In-process telemetry counters exposed via /api/v1/system/metrics."""

    def __init__(self) -> None:
        self.cache_hits: int = 0
        self.cache_misses: int = 0
        self.downstream_calls: int = 0
        self.downstream_errors: int = 0
        self.rate_limited_requests: int = 0

    @property
    def hit_ratio(self) -> float:
        total = self.cache_hits + self.cache_misses
        return round(self.cache_hits / total, 4) if total > 0 else 0.0

    def snapshot(self) -> dict[str, Any]:
        return {
            "cache_hits": self.cache_hits,
            "cache_misses": self.cache_misses,
            "cache_hit_ratio": self.hit_ratio,
            "downstream_calls": self.downstream_calls,
            "downstream_errors": self.downstream_errors,
            "rate_limited_requests": self.rate_limited_requests,
        }


class RedisCacheManager:
    """Asynchronous read-through cache wrapper around redis.asyncio."""

    def __init__(self, redis_client: Any, ttl_seconds: int = 60) -> None:
        self.redis = redis_client
        self.ttl_seconds = ttl_seconds

    async def ping(self) -> bool:
        if self.redis is None:
            return False
        try:
            return bool(await self.redis.ping())
        except Exception:  # noqa: BLE001
            return False

    async def get_order(self, order_id: str) -> dict[str, Any] | None:
        if self.redis is None:
            return None
        try:
            raw = await self.redis.get(f"order:{order_id}")
            if raw is None:
                return None
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8")
            return json.loads(raw)
        except Exception:  # noqa: BLE001
            return None

    async def set_order(self, order_id: str, payload: dict[str, Any]) -> None:
        if self.redis is None:
            return
        try:
            await self.redis.set(f"order:{order_id}", json.dumps(payload), ex=self.ttl_seconds)
        except Exception:  # noqa: BLE001
            return


class TokenBucketRateLimiter:
    """Token-bucket rate limiter with Redis state and local in-memory fallback."""

    def __init__(
        self,
        capacity: int = 30,
        refill_per_sec: float = 5.0,
        redis_client: Any | None = None,
    ) -> None:
        self.capacity = capacity
        self.refill_per_sec = refill_per_sec
        self.redis = redis_client
        self._local_buckets: dict[str, tuple[float, float]] = {}

    async def consume(self, client_key: str) -> RateLimitDecision:
        now = time.monotonic()
        if self.redis is not None:
            try:
                return await self._consume_redis(client_key)
            except Exception:  # noqa: BLE001
                pass
        return self._consume_local(client_key, now)

    async def _consume_redis(self, client_key: str) -> RateLimitDecision:
        key = f"ratelimit:{client_key}"
        now = time.time()
        raw = await self.redis.get(key)
        if raw is None:
            tokens = float(self.capacity)
            last_ts = now
        else:
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8")
            state = json.loads(raw)
            tokens = float(state["tokens"])
            last_ts = float(state["ts"])

        elapsed = max(0.0, now - last_ts)
        tokens = min(float(self.capacity), tokens + elapsed * self.refill_per_sec)
        if tokens >= 1.0:
            tokens -= 1.0
            allowed = True
            retry_after = 0.0
        else:
            allowed = False
            retry_after = round((1.0 - tokens) / max(self.refill_per_sec, 0.01), 2)

        await self.redis.set(key, json.dumps({"tokens": tokens, "ts": now}), ex=120)
        return RateLimitDecision(
            allowed=allowed,
            remaining=int(tokens),
            limit=self.capacity,
            retry_after_seconds=retry_after,
        )

    def _consume_local(self, client_key: str, now: float) -> RateLimitDecision:
        tokens, last_ts = self._local_buckets.get(client_key, (float(self.capacity), now))
        elapsed = max(0.0, now - last_ts)
        tokens = min(float(self.capacity), tokens + elapsed * self.refill_per_sec)

        if tokens >= 1.0:
            tokens -= 1.0
            allowed = True
            retry_after = 0.0
        else:
            allowed = False
            retry_after = round((1.0 - tokens) / max(self.refill_per_sec, 0.01), 2)

        self._local_buckets[client_key] = (tokens, now)
        return RateLimitDecision(
            allowed=allowed,
            remaining=int(tokens),
            limit=self.capacity,
            retry_after_seconds=retry_after,
        )
