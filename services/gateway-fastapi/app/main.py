"""FastAPI gateway application with Redis read-through caching and .NET integration."""

from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from typing import Any

import httpx
import redis.asyncio as aioredis
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse

from app.cache_and_ratelimit import (
    InMemoryAsyncRedis,
    MetricsTracker,
    RedisCacheManager,
    TokenBucketRateLimiter,
)
from app.config import Settings, settings

GATEWAY_EXPLORER_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Cloud-Native Gateway &amp; Cache Explorer</title>
  <style>
    :root { --bg:#0f172a; --card:#1e293b; --text:#f8fafc; --muted:#94a3b8; --accent:#38bdf8; --ok:#22c55e; --warn:#f59e0b; --border:#334155; }
    * { box-sizing: border-box; }
    body { margin:0; font-family: system-ui, -apple-system, sans-serif; background:var(--bg); color:var(--text); line-height:1.5; }
    .wrap { max-width: 1020px; margin: 0 auto; padding: 2rem 1.25rem; }
    h1 { margin:0; font-size:1.75rem; }
    .sub { color:var(--muted); margin:0.35rem 0 1.5rem; }
    .grid { display:grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap:1rem; margin-bottom:1.5rem; }
    .card { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:1rem; }
    .label { font-size:0.78rem; text-transform:uppercase; color:var(--muted); font-weight:700; }
    .val { font-size:1.45rem; font-weight:700; margin-top:0.25rem; }
    .actions { display:flex; flex-wrap:wrap; gap:0.75rem; margin-bottom:1.25rem; }
    button, a.btn { background:#0284c7; color:#fff; border:none; border-radius:8px; padding:0.6rem 1rem; font-weight:600; cursor:pointer; text-decoration:none; font-size:0.9rem; }
    button:hover, a.btn:hover { background:#0369a1; }
    button.sec, a.sec { background:#334155; }
    .badge { display:inline-block; padding:0.2rem 0.6rem; border-radius:999px; font-weight:700; font-size:0.8rem; }
    .hit { background:#14532d; color:#86efac; }
    .miss { background:#78350f; color:#fde68a; }
    pre { background:#020617; border:1px solid var(--border); border-radius:8px; padding:1rem; overflow-x:auto; font-size:0.85rem; }
    .bar-wrap { background:#020617; border-radius:6px; height:12px; margin-top:0.5rem; overflow:hidden; }
    .bar { height:100%; background:var(--accent); transition: width 0.25s ease; }
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Cloud-Native Polyglot Microservices Gateway</h1>
    <p class="sub">Python 3.12 FastAPI Edge Gateway + Redis Read-Through Cache + C# .NET 8 Orders API + AWS/Azure Terraform IaC</p>

    <div class="grid">
      <div class="card"><div class="label">Gateway Health</div><div class="val" id="health-status">Checking...</div></div>
      <div class="card"><div class="label">Cache Hit Ratio</div><div class="val" id="hit-ratio">0%</div></div>
      <div class="card"><div class="label">Cache Hits / Misses</div><div class="val" id="hit-miss">0 / 0</div></div>
      <div class="card"><div class="label">Last X-Cache &amp; Latency</div><div class="val" id="last-cache">—</div></div>
    </div>

    <div class="actions">
      <button onclick="fetchOrder('ORD-1001')">Fetch ORD-1001</button>
      <button onclick="fetchOrder('ORD-1002')">Fetch ORD-1002</button>
      <button onclick="fetchOrder('ORD-1003')">Fetch ORD-1003</button>
      <button class="sec" onclick="refreshStatus()">Refresh Telemetry</button>
      <a class="btn sec" href="/docs" target="_blank">Open Swagger UI (/docs)</a>
    </div>

    <div class="card" style="margin-bottom:1.25rem;">
      <div class="label">Cache Latency Comparison (Click the same Order ID twice to watch MISS -> HIT)</div>
      <div id="latency-note" style="margin-top:0.4rem;color:var(--muted);">Waiting for request...</div>
      <div class="bar-wrap"><div id="latency-bar" class="bar" style="width:0%"></div></div>
    </div>

    <div class="card">
      <div class="label">Live JSON Payload</div>
      <pre id="payload-out">Click any "Fetch ORD-..." button above to inspect the downstream .NET + Redis response.</pre>
    </div>
  </div>
  <script>
    async function refreshStatus() {
      const [h, m] = await Promise.all([
        fetch('/health').then(r => r.json()),
        fetch('/api/v1/system/metrics').then(r => r.json())
      ]);
      document.getElementById('health-status').textContent = `${h.status.toUpperCase()} (Redis: ${h.dependencies.redis}, .NET: ${h.dependencies.orders_dotnet})`;
      document.getElementById('hit-ratio').textContent = `${(m.cache_hit_ratio * 100).toFixed(1)}%`;
      document.getElementById('hit-miss').textContent = `${m.cache_hits} / ${m.cache_misses}`;
    }
    async function fetchOrder(id) {
      const res = await fetch(`/api/v1/orders/${id}`);
      const xCache = res.headers.get('X-Cache') || 'N/A';
      const ms = parseFloat(res.headers.get('X-Response-Time-Ms') || '0');
      const data = await res.json();
      const cls = xCache === 'HIT' ? 'hit' : 'miss';
      document.getElementById('last-cache').innerHTML = `<span class="badge ${cls}">X-Cache: ${xCache}</span> ${ms} ms`;
      document.getElementById('latency-note').textContent = `${id} served as ${xCache} in ${ms} ms`;
      document.getElementById('latency-bar').style.width = `${Math.min(100, Math.max(4, (ms / 200) * 100))}%`;
      document.getElementById('payload-out').textContent = JSON.stringify(data, null, 2);
      refreshStatus();
    }
    refreshStatus();
  </script>
</body>
</html>"""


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

        if redis_client is not None:
            r_client = redis_client
        elif cfg.redis_url.strip():
            r_client = aioredis.from_url(cfg.redis_url.strip(), decode_responses=True)
        else:
            r_client = InMemoryAsyncRedis()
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

    @app_instance.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def explorer_ui() -> HTMLResponse:
        return HTMLResponse(GATEWAY_EXPLORER_HTML)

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
