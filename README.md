# Cloud-Native Multi-Cloud Microservices & IaC

[![Live Gateway Explorer](https://img.shields.io/badge/Live%20Gateway%20UI-Render-46E3B7?style=for-the-badge&logo=render&logoColor=white)](https://ms-gateway-fastapi.onrender.com)
[![Swagger Docs](https://img.shields.io/badge/Swagger%20API%20Docs-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://ms-gateway-fastapi.onrender.com/docs)
[![CI/CD](https://img.shields.io/github/actions/workflow/status/LeoLakshman/cloud-native-microservices-iac/ci-cd.yml?branch=main&style=for-the-badge&label=CI%2FCD)](https://github.com/LeoLakshman/cloud-native-microservices-iac/actions)
[![Terraform](https://img.shields.io/badge/Terraform-AWS%206.x%20%7C%20Azure%205.x-7B42BC?style=for-the-badge&logo=terraform&logoColor=white)](infra/)
[![.NET 8](https://img.shields.io/badge/.NET%208-Minimal%20API-512BD4?style=for-the-badge&logo=dotnet&logoColor=white)](services/orders-dotnet/)

A production-grade portfolio repository demonstrating **multi-cloud Terraform Infrastructure-as-Code** (AWS & Azure), **containerized polyglot microservices** (**Python FastAPI** + **C# .NET 8 Minimal API**), **Redis read-through caching & token-bucket rate limiting**, and an automated **GitHub Actions CI/CD pipeline**.

---

## Live Interactive Demo

| Service | Live URL | What to Try |
| :--- | :--- | :--- |
| **Gateway & Cache Explorer UI** | https://ms-gateway-fastapi.onrender.com | Click **Fetch ORD-1001** twice to watch `X-Cache: MISS` (~150ms from downstream `.NET` API) drop to `X-Cache: HIT` (<5ms) with live hit-ratio metrics |
| **Interactive Swagger UI** | https://ms-gateway-fastapi.onrender.com/docs | Test `/health`, `/api/v1/orders/{order_id}`, and `/api/v1/system/metrics` directly |
| **Downstream .NET 8 Orders API** | https://ms-orders-dotnet.onrender.com/healthz | Direct health probe for the C# Minimal API microservice |

> **Note:** Hosted on Render Free Tier — if idle for 15+ minutes, the first request takes ~30–60s to wake up both containers.

---

## Architecture

### Multi-Cloud Terraform Topology & Container Flow

```
  +-----------------------------------------------------------------------------------+
  |                           MULTI-CLOUD INFRASTRUCTURE (Terraform)                  |
  |                                                                                   |
  |   AWS (infra/aws - hashicorp/aws ~> 6.0)       Azure (infra/azure - azurerm ~> 5.0)|
  |   +-------------------------------------+     +---------------------------------+ |
  |   | VPC (10.20.0.0/16)                  |     | Resource Group & VNet           | |
  |   |  |- Public Subnets (AZ a/b)         |     |  |- Delegated CAE Subnet (/23)  | |
  |   |  |- Private Subnets (AZ a/b)        |     |  |- Storage Account (TLS 1.2)   | |
  |   |  |- Least-Privilege IAM Role/Policy |     |  |- Key Vault (RBAC + PurgeProt)| |
  |   |  |- Encrypted S3 Bucket (AES256)    |     |  |- Log Analytics Workspace     | |
  |   |  |- IMDSv2 EC2 Host + ECS Cluster   |     |  |- Azure Container Apps Env    | |
  |   +-------------------------------------+     +---------------------------------+ |
  +-----------------------------------------------------------------------------------+
                                            |
                                            v
  +-----------------------------------------------------------------------------------+
  |                      RUNTIME MICROSERVICES (Docker Bridge Network)                |
  |                                                                                   |
  |   Client ---> [ gateway-fastapi :8000 ] --(1. Cache Lookup)--> [ redis :6379 ]    |
  |                (Python 3.12 + httpx)   <--(HIT: X-Cache:HIT)-- (or in-mem fallback)|
  |                        |                                                          |
  |             (MISS: async HTTP + retry/backoff)                                    |
  |                        v                                                          |
  |               [ orders-dotnet :8080 ]                                             |
  |               (C# .NET 8 Minimal API + JSON structured logs)                      |
  +-----------------------------------------------------------------------------------+
```

---

## Repository Structure

```text
cloud-native-microservices-iac/
├── infra/
│   ├── aws/                            # Modular AWS Terraform (hashicorp/aws ~> 6.0)
│   │   ├── versions.tf
│   │   ├── variables.tf
│   │   ├── main.tf
│   │   ├── outputs.tf
│   │   └── scripts/user_data.sh
│   └── azure/                          # Modular Azure Terraform (hashicorp/azurerm ~> 5.0)
│       ├── versions.tf
│       ├── variables.tf
│       ├── main.tf
│       └── outputs.tf
├── services/
│   ├── gateway-fastapi/                # Python 3.12 FastAPI edge gateway + Explorer UI + Cache
│   │   ├── Dockerfile                  # Multi-stage non-root image
│   │   ├── requirements.txt
│   │   └── app/
│   │       ├── config.py
│   │       ├── cache_and_ratelimit.py  # Redis + In-Memory cache & token-bucket rate limiter
│   │       └── main.py                 # /, /health, /api/v1/orders/{id}, /api/v1/system/metrics
│   ├── orders-dotnet/                  # C# .NET 8 Minimal API orders service
│   │   ├── Dockerfile                  # Multi-stage non-root image
│   │   ├── OrdersApi.csproj
│   │   └── Program.cs                  # /healthz, /api/orders/{id} + JSON console logging
│   └── orders-dotnet.Tests/            # xUnit integration tests (WebApplicationFactory)
│       ├── OrdersApi.Tests.csproj
│       └── OrderEndpointsTests.cs
├── tests/
│   └── test_gateway_integration.py     # Pytest suite (Gateway, Redis, retries, HCL syntax)
├── .github/workflows/ci-cd.yml         # 3-stage CI/CD (IaC, Polyglot Tests, Compose Smoke Test)
├── render.yaml                         # Render Blueprint deployment
├── docker-compose.yml                  # Redis + orders-dotnet + gateway-fastapi stack
├── pyproject.toml
└── requirements-dev.txt
```

---

## Local Quickstart

### 1. Start the Full Stack with Docker Compose

```bash
docker compose up --build -d
```

Open http://localhost:8000 for the interactive Gateway & Cache Explorer UI, or test via `curl`:

```bash
curl -s http://localhost:8000/health | python3 -m json.tool
curl -i -s http://localhost:8000/api/v1/orders/ORD-1001   # X-Cache: MISS
curl -i -s http://localhost:8000/api/v1/orders/ORD-1001   # X-Cache: HIT
curl -s http://localhost:8000/api/v1/system/metrics | python3 -m json.tool
docker compose down -v
```

### 2. Run Offline Terraform Validation (AWS & Azure)

```bash
for dir in infra/aws infra/azure; do
  (cd "$dir" && terraform init -backend=false && terraform fmt -check -recursive && terraform validate)
done
```

### 3. Run Unit & Integration Test Suites

```bash
# C# .NET xUnit suite
dotnet test services/orders-dotnet.Tests/OrdersApi.Tests.csproj

# Python FastAPI + Redis + IaC HCL pytest suite
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest --cov=app --cov-report=term-missing
```

---

## CI/CD Pipeline Breakdown (`.github/workflows/ci-cd.yml`)

| Stage | Job ID | Actions & Checks |
| :--- | :--- | :--- |
| **1. IaC Validation** | `iac-validate` | Matrix over `infra/aws` and `infra/azure` running `terraform fmt -check -recursive`, `terraform init -backend=false`, and `terraform validate` |
| **2. Polyglot Tests** | `service-tests` | Spins up `redis:7-alpine` service container; runs `dotnet test` for C# Minimal API and `pytest` with coverage for FastAPI gateway & HCL specs |
| **3. Container Smoke Test** | `container-smoke-test` | Runs `docker compose up --build -d`, polls `/health`, verifies `X-Cache: MISS` → `X-Cache: HIT` latency reduction, validates `/api/v1/system/metrics`, and tears down cleanly |

---

## Systems & Cloud Engineer Interview Talking Points

1. **Multi-Cloud Security Baseline:** AWS enforces IMDSv2 (`http_tokens = "required"`), encrypted EBS (`gp3`), AES-256 S3 SSE with full public access block, and least-privilege IAM policies scoped to the specific bucket/log group ARN. Azure enforces TLS 1.2 on Storage, RBAC + purge protection on Key Vault, and private VNet delegation for Container Apps.
2. **Cache-Aside / Read-Through Performance & Observability:** The FastAPI gateway surfaces `X-Cache`, `X-Response-Time-Ms`, and `X-RateLimit-*` headers on every request while exposing live cache hit ratios and downstream error counters on `/api/v1/system/metrics` (with automatic in-memory fallback when `REDIS_URL` is unset).
3. **Resilience & Non-Root Containers:** Downstream `.NET` calls use bounded `httpx` timeouts with exponential-backoff retries on transient `5xx`/network errors, propagating `404`s cleanly. Both Dockerfiles use multi-stage builds running as unprivileged non-root users.
4. **Offline-Testable CI/CD:** Both Terraform stacks validate cleanly without cloud credentials (`-backend=false`), and the CI pipeline verifies both microservices independently before booting the full Compose stack for end-to-end smoke testing.
