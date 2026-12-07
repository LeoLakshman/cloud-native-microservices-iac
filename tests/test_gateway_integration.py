"""Integration tests for FastAPI gateway, Redis caching/rate-limiting, .NET resilience, and Terraform HCL."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import hcl2
import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


class FakeAsyncRedis:
    """In-memory async Redis stub matching redis.asyncio methods used by the gateway."""

    def __init__(self, *, healthy: bool = True) -> None:
        self.healthy = healthy
        self.store: dict[str, str] = {}

    async def ping(self) -> bool:
        if not self.healthy:
            raise ConnectionError("Redis unavailable")
        return True

    async def get(self, key: str) -> str | None:
        if not self.healthy:
            raise ConnectionError("Redis unavailable")
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        if not self.healthy:
            raise ConnectionError("Redis unavailable")
        self.store[key] = value
        return True

    async def aclose(self) -> None:
        return None


def _build_mock_transport(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), timeout=2.0)


def test_explorer_ui_and_hostport_normalization():
    cfg = Settings(orders_service_url="ms-orders-dotnet:10000", redis_url="")
    assert cfg.orders_service_url == "http://ms-orders-dotnet:10000"

    app = create_app(
        cfg,
        http_client=_build_mock_transport(lambda req: httpx.Response(200, json={"status": "healthy"})),
    )
    with TestClient(app) as client:
        resp = client.get("/")
        assert resp.status_code == 200
        assert "Cloud-Native Polyglot Microservices Gateway" in resp.text
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["dependencies"]["redis"] == "up"


def test_health_endpoint_healthy_and_degraded():
    async def ok_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/healthz":
            return httpx.Response(200, json={"status": "healthy"})
        return httpx.Response(404, json={"error": "not found"})

    app_ok = create_app(
        Settings(orders_service_url="http://orders-dotnet:8080"),
        redis_client=FakeAsyncRedis(healthy=True),
        http_client=_build_mock_transport(ok_handler),
    )
    with TestClient(app_ok) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "healthy"
        assert body["dependencies"] == {"redis": "up", "orders_dotnet": "up"}

    async def down_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    app_deg = create_app(
        Settings(orders_service_url="http://orders-dotnet:8080"),
        redis_client=FakeAsyncRedis(healthy=False),
        http_client=_build_mock_transport(down_handler),
    )
    with TestClient(app_deg) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "degraded"
        assert body["dependencies"] == {"redis": "down", "orders_dotnet": "down"}


def test_redis_read_through_cache_miss_then_hit_and_metrics():
    downstream_calls = {"count": 0}

    async def order_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/orders/ORD-1001":
            downstream_calls["count"] += 1
            return httpx.Response(
                200,
                json={
                    "order_id": "ORD-1001",
                    "customer_name": "McKesson Specialty Health",
                    "net_amount": 65040.0,
                    "source_service": "orders-dotnet",
                },
            )
        return httpx.Response(404, json={"error": "missing"})

    redis_stub = FakeAsyncRedis(healthy=True)
    app = create_app(
        Settings(orders_service_url="http://orders-dotnet:8080", cache_ttl_seconds=60),
        redis_client=redis_stub,
        http_client=_build_mock_transport(order_handler),
    )

    with TestClient(app) as client:
        # 1st call -> MISS (hits downstream)
        r1 = client.get("/api/v1/orders/ORD-1001")
        assert r1.status_code == 200
        assert r1.headers["X-Cache"] == "MISS"
        assert "X-Response-Time-Ms" in r1.headers
        assert downstream_calls["count"] == 1

        # 2nd call -> HIT (served from Redis without calling downstream)
        r2 = client.get("/api/v1/orders/ORD-1001")
        assert r2.status_code == 200
        assert r2.headers["X-Cache"] == "HIT"
        assert downstream_calls["count"] == 1

        # Metrics check
        rm = client.get("/api/v1/system/metrics")
        assert rm.status_code == 200
        metrics = rm.json()
        assert metrics["cache_misses"] == 1
        assert metrics["cache_hits"] == 1
        assert metrics["cache_hit_ratio"] == 0.5
        assert metrics["redis_connected"] is True


def test_token_bucket_rate_limiting_enforces_429():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"order_id": "ORD-1002", "net_amount": 1000.0})

    app = create_app(
        Settings(
            orders_service_url="http://orders-dotnet:8080",
            rate_limit_capacity=2,
            rate_limit_refill_per_sec=0.0,
        ),
        redis_client=FakeAsyncRedis(healthy=True),
        http_client=_build_mock_transport(handler),
    )

    with TestClient(app) as client:
        assert client.get("/api/v1/orders/ORD-1002").status_code == 200
        second = client.get("/api/v1/orders/ORD-1002")
        assert second.status_code == 200
        assert second.headers["X-RateLimit-Remaining"] == "0"

        third = client.get("/api/v1/orders/ORD-1002")
        assert third.status_code == 429
        assert "Retry-After" in third.headers

        metrics = client.get("/api/v1/system/metrics").json()
        assert metrics["rate_limited_requests"] == 1


def test_downstream_retry_resilience_and_404_propagation():
    attempts = {"count": 0}

    async def flaky_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/orders/ORD-RETRY":
            attempts["count"] += 1
            if attempts["count"] < 2:
                return httpx.Response(503, json={"error": "transient error"})
            return httpx.Response(200, json={"order_id": "ORD-RETRY", "net_amount": 500.0})
        if request.url.path == "/api/orders/MISSING-1":
            return httpx.Response(404, json={"error": "Order 'MISSING-1' not found"})
        raise httpx.ConnectError("Connection refused", request=request)

    app = create_app(
        Settings(orders_service_url="http://orders-dotnet:8080", downstream_max_retries=2),
        redis_client=FakeAsyncRedis(healthy=True),
        http_client=_build_mock_transport(flaky_handler),
    )

    with TestClient(app) as client:
        # Transient 503 recovers on retry
        ok_resp = client.get("/api/v1/orders/ORD-RETRY")
        assert ok_resp.status_code == 200
        assert attempts["count"] == 2

        # 404 propagates directly without retrying
        not_found = client.get("/api/v1/orders/MISSING-1")
        assert not_found.status_code == 404

        # Persistent failure returns 503
        down_resp = client.get("/api/v1/orders/ORD-DOWN")
        assert down_resp.status_code == 503


@pytest.mark.parametrize(
    "stack_dir,expected_provider,expected_version,expected_resources",
    [
        (
            "infra/aws",
            "aws",
            "~> 6.0",
            {"aws_vpc", "aws_s3_bucket", "aws_iam_role", "aws_security_group", "aws_instance", "aws_ecs_cluster"},
        ),
        (
            "infra/azure",
            "azurerm",
            "~> 5.0",
            {
                "azurerm_resource_group",
                "azurerm_virtual_network",
                "azurerm_storage_account",
                "azurerm_key_vault",
                "azurerm_container_app_environment",
                "azurerm_container_app",
            },
        ),
    ],
)
def test_terraform_hcl_syntax_and_required_resources(
    stack_dir: str,
    expected_provider: str,
    expected_version: str,
    expected_resources: set[str],
):
    repo_root = Path(__file__).resolve().parent.parent
    tf_dir = repo_root / stack_dir
    tf_files = sorted(tf_dir.glob("*.tf"))
    assert len(tf_files) == 4  # versions.tf, variables.tf, main.tf, outputs.tf

    parsed_resources: set[str] = set()
    found_provider_version: str | None = None

    for tf_file in tf_files:
        content = tf_file.read_text(encoding="utf-8")
        assert "\t" not in content, f"Tabs found in {tf_file}"
        parsed = hcl2.loads(content)

        for tf_block in parsed.get("terraform", []):
            for req_prov in tf_block.get("required_providers", []):
                if expected_provider in req_prov:
                    found_provider_version = str(req_prov[expected_provider]["version"]).strip('"')

        for res_block in parsed.get("resource", []):
            parsed_resources.update(str(k).strip('"') for k in res_block.keys())

    assert found_provider_version == expected_version
    assert expected_resources.issubset(parsed_resources)
