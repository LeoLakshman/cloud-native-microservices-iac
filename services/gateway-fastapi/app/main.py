"""FastAPI gateway application with Redis read-through caching and .NET integration."""

from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from typing import Any

import httpx
import redis.asyncio as aioredis
from fastapi import FastAPI, HTTPException, Request, Response

from app.cache_and_ratelimit import MetricsTracker, RedisCacheManager, TokenBucketRateLimiter
from app.config import Settings, settings


async def _fetch_order_with_retry(
    http_client: httpx.AsyncClient,
    base_url: str,
    order_id: str,
    max_retries: int,
    metrics: MetricsTracker,
) -> tuple[int, dict[str, Any]]:
    url = f"{base_url.rstrip('/')}/api/orders/{order_id}"
    last_exc: Exception | None = None

    for attempt in range(max_retries + 1):
        metrics.downstream_calls += 1
        try:
            resp = await http_client.get(url)
            if resp.status_code == 404:
                return 404, resp.json()
            if resp.status_code >= 500:
                metrics.downstream_errors += 1
                last_exc = HTTPException(status_code=502, detail=f"Downstream returned {resp.status_code}")
                if attempt < max_retries:
                    await asyncio.sleep(0.05 * (2**attempt))
                    continue
                raise last_exc
            resp.raise_for_status()
            return resp.status_code, resp.json()
        except httpx.HTTPError as exc:
            metrics.downstream_errors += 1
            last_exc = exc
            if attempt < max_retries:
                await asyncio.sleep(0.05 * (2**attempt))
                continue

    raise HTTPException(
        status_code=503,
        detail=f"Downstream orders service unavailable after retries: {last_exc}",
    )


def create_app(
    app_settings: Settings | None = None,
    *,
    redis_client: Any | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> FastAPI:
    """Application factory supporting dependency injection for integration tests."""
    cfg = app_settings or settings

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        own_redis = redis_client is None
        own_http = http_client is None

        r_client = redis_client or aioredis.from_url(cfg.redis_url, decode_responses=True)
        h_client = http_client or httpx.AsyncClient(timeout=cfg.downstream_timeout_seconds)

        app_instance.state.settings = cfg
        app_instance.state.redis = r_client
        app_instance.state.http_client = h_client
        app_instance.state.metrics = MetricsTracker()
        app_instance.state.cache = RedisCacheManager(r_client, ttl_seconds=cfg.cache_ttl_seconds)
        app_instance.state.rate_limiter = TokenBucketRateLimiter(
            capacity=cfg.rate_limit_capacity,
            refill_per_sec=cfg.rate_limit_refill_per_sec,
            redis_client=r_client,
        )

        try:
            yield
        finally:
            if own_http:
                await h_client.aclose()
            if own_redis and hasattr(r_client, "aclose"):
                await r_client.aclose()

    app_instance = FastAPI(
        title="Cloud-Native Edge API Gateway",
        version="1.0.0",
        lifespan=lifespan,
    )

    @app_instance.get("/health")
    async def health(request: Request) -> dict[str, Any]:
        cache_mgr: RedisCacheManager = request.app.state.cache
        h_client: httpx.AsyncClient = request.app.state.http_client
        redis_ok = await cache_mgr.ping()

        downstream_ok = False
        try:
            resp = await h_client.get(f"{cfg.orders_service_url.rstrip('/')}/healthz")
            downstream_ok = resp.status_code == 200
        except httpx.HTTPError:
            downstream_ok = False

        overall = "healthy" if (redis_ok and downstream_ok) else "degraded"
        return {
            "status": overall,
            "service": cfg.service_name,
            "dependencies": {
                "redis": "up" if redis_ok else "down",
                "orders_dotnet": "up" if downstream_ok else "down",
            },
        }

    @app_instance.get("/api/v1/orders/{order_id}")
    async def get_order(order_id: str, request: Request, response: Response) -> dict[str, Any]:
        start = time.perf_counter()
        metrics: MetricsTracker = request.app.state.metrics
        cache_mgr: RedisCacheManager = request.app.state.cache
        limiter: TokenBucketRateLimiter = request.app.state.rate_limiter
        h_client: httpx.AsyncClient = request.app.state.http_client

        client_ip = request.client.host if request.client else "anonymous"
        rl = await limiter.consume(client_ip)
        response.headers["X-RateLimit-Limit"] = str(rl.limit)
        response.headers["X-RateLimit-Remaining"] = str(rl.remaining)

        if not rl.allowed:
            metrics.rate_limited_requests += 1
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded",
                headers={"Retry-After": str(rl.retry_after_seconds)},
            )

        cached = await cache_mgr.get_order(order_id)
        if cached is not None:
            metrics.cache_hits += 1
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            response.headers["X-Cache"] = "HIT"
            response.headers["X-Response-Time-Ms"] = str(elapsed_ms)
            return {**cached, "gateway_meta": {"cache": "HIT", "latency_ms": elapsed_ms}}

        metrics.cache_misses += 1
        status_code, payload = await _fetch_order_with_retry(
            h_client,
            cfg.orders_service_url,
            order_id,
            cfg.downstream_max_retries,
            metrics,
        )
        if status_code == 404:
            raise HTTPException(status_code=404, detail=payload.get("error", f"Order {order_id} not found"))

        await cache_mgr.set_order(order_id, payload)
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        response.headers["X-Cache"] = "MISS"
        response.headers["X-Response-Time-Ms"] = str(elapsed_ms)
        return {**payload, "gateway_meta": {"cache": "MISS", "latency_ms": elapsed_ms}}

    @app_instance.get("/api/v1/system/metrics")
    async def system_metrics(request: Request) -> dict[str, Any]:
        metrics: MetricsTracker = request.app.state.metrics
        cache_mgr: RedisCacheManager = request.app.state.cache
        return {
            "service": cfg.service_name,
            "redis_connected": await cache_mgr.ping(),
            **metrics.snapshot(),
        }

    return app_instance


app = create_app()
