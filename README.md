# Cloud-Native Multi-Cloud Microservices & IaC

A production-grade portfolio repository demonstrating **multi-cloud Terraform Infrastructure-as-Code** (AWS & Azure), **containerized polyglot microservices** (**Python FastAPI** + **C# .NET 8 Minimal API**), **Redis read-through caching & token-bucket rate limiting**, and an automated **GitHub Actions CI/CD pipeline**.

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
  |                (Python 3.12 + httpx)   <--(HIT: X-Cache:HIT)--                    |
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
│   ├── gateway-fastapi/                # Python 3.12 FastAPI edge gateway + Redis cache
│   │   ├── Dockerfile                  # Multi-stage non-root image
│   │   ├── requirements.txt
│   │   └── app/
│   │       ├── config.py
│   │       ├── cache_and_ratelimit.py  # Read-through Redis cache & token bucket limiter
│   │       └── main.py                 # /health, /api/v1/orders/{id}, /api/v1/system/metrics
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

Verify health, cache miss -> hit speedup, and metrics:

```bash
curl -s http://localhost:8000/health | python3 -m json.tool

# First request: X-Cache: MISS (~120-160ms due to downstream simulated delay)
curl -i -s http://localhost:8000/api/v1/orders/ORD-1001

# Second request: X-Cache: HIT (~1-5ms served directly from Redis)
curl -i -s http://localhost:8000/api/v1/orders/ORD-1001

# Inspect hit/miss ratio & downstream telemetry
curl -s http://localhost:8000/api/v1/system/metrics | python3 -m json.tool
```

Tear down cleanly:

```bash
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

### 4. One-Click Deploy to Render (`render.yaml` Blueprint)

1. Connect this repository on the [Render Dashboard](https://dashboard.render.com/blueprints) and click **New Blueprint Instance**.
2. Render deploys three free-tier services (`ms-redis`, `ms-orders-dotnet`, and `ms-gateway-fastapi`) wired automatically over Render's private network.
3. Open the `ms-gateway-fastapi` URL to use the interactive **Gateway & Cache Explorer** (`/`) or Swagger UI (`/docs`) and watch `X-Cache: MISS` (~150ms) drop to `X-Cache: HIT` (<5ms).

---

## CI/CD Pipeline Breakdown (`.github/workflows/ci-cd.yml`)

| Stage | Job ID | Actions & Checks |
| :--- | :--- | :--- |
| **1. IaC Validation** | `iac-validate` | Matrix over `infra/aws` and `infra/azure` running `terraform fmt -check -recursive`, `terraform init -backend=false`, and `terraform validate` |
| **2. Polyglot Tests** | `service-tests` | Spins up `redis:7-alpine` service container; runs `dotnet test` for C# Minimal API and `pytest` with coverage for FastAPI gateway & HCL specs |
| **3. Container Smoke Test** | `container-smoke-test` | Runs `docker compose up --build -d`, polls `/health`, verifies `X-Cache: MISS` -> `X-Cache: HIT` latency reduction, validates `/api/v1/system/metrics`, and executes `docker compose down -v` |

---

## Systems & Cloud Engineer Interview Talking Points

1. **Multi-Cloud Security Baseline:** AWS enforces IMDSv2 (`http_tokens = "required"`), encrypted EBS (`gp3`), AES-256 S3 SSE with full public access block, and least-privilege IAM policies scoped to the specific bucket/log group ARN. Azure enforces TLS 1.2 on Storage, RBAC + purge protection on Key Vault, and private VNet delegation for Container Apps.
2. **Cache-Aside / Read-Through Performance & Observability:** The FastAPI gateway surfaces `X-Cache`, `X-Response-Time-Ms`, and `X-RateLimit-*` headers on every request while exposing live cache hit ratios and downstream error counters on `/api/v1/system/metrics`.
3. **Resilience & Non-Root Containers:** Downstream `.NET` calls use bounded `httpx` timeouts with exponential-backoff retries on transient `5xx`/network errors, propagating `404`s cleanly. Both Dockerfiles use multi-stage builds running as unprivileged non-root users.
4. **Offline-Testable CI/CD:** Both Terraform stacks validate cleanly without cloud credentials (`-backend=false`), and the test suite validates both microservices independently before booting the full Compose stack for end-to-end smoke verification.
