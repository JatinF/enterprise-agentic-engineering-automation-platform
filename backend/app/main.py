"""FastAPI application entrypoint with lifespan management, real readiness checks, and normalized Prometheus metrics."""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import Any, Dict

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from .api.v1 import router as v1_router
from .config import settings
from .observability import configure_tracing, traced_span
from .security.audit import get_audit_logger
from .security.rate_limit import get_rate_limiter

APP_VERSION = "0.3.0"
_START_TIME = time.monotonic()

HTTP_REQUESTS_TOTAL = Counter(
    "siliconforge_http_requests_total",
    "Total HTTP requests served by SiliconForge AI",
    ["method", "route", "status"],
)
HTTP_REQUEST_LATENCY = Histogram(
    "siliconforge_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "route"],
)


def _normalized_route(request: Request) -> str:
    """Return parameterized route template (e.g., '/api/v1/workflows/{execution_id}/status') to prevent label explosion."""
    route = request.scope.get("route")
    if route is not None and getattr(route, "path", None):
        return str(route.path)
    return "unmatched"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_tracing(settings.otel_service_name)
    get_audit_logger()
    yield
    # Graceful shutdown cleanup
    from .orchestration import _SHARED_ORCHESTRATORS

    for orch in list(_SHARED_ORCHESTRATORS.values()):
        if hasattr(orch, "close"):
            try:
                orch.close()
            except Exception:
                pass


app = FastAPI(
    title="SiliconForge AI — Enterprise Agentic Engineering Intelligence Platform",
    description="Intelligent Automation Across Hardware, Software and Infrastructure",
    version=APP_VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

if settings.trusted_hosts:
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=settings.trusted_hosts,
    )


@app.middleware("http")
async def security_and_metrics_middleware(request: Request, call_next):
    path = request.url.path
    start = time.perf_counter()

    if path.startswith("/api/v1/"):
        client_key = request.headers.get("x-api-key") or (request.client.host if request.client else "unknown")
        allowed, remaining, retry_after = get_rate_limiter().check(client_key)
        if not allowed:
            HTTP_REQUESTS_TOTAL.labels(method=request.method, route=_normalized_route(request), status="429").inc()
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded"},
                headers={"Retry-After": str(retry_after)},
            )
    else:
        remaining = None

    with traced_span(f"http.{request.method}", {"http.path": path}):
        response = await call_next(request)

    elapsed = time.perf_counter() - start
    route_label = _normalized_route(request)
    HTTP_REQUESTS_TOTAL.labels(
        method=request.method,
        route=route_label,
        status=str(response.status_code),
    ).inc()
    HTTP_REQUEST_LATENCY.labels(method=request.method, route=route_label).observe(elapsed)

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    if remaining is not None:
        response.headers["X-RateLimit-Remaining"] = str(remaining)
    return response


def evaluate_readiness() -> Dict[str, Any]:
    """Execute actual probe checks against local/configured dependencies."""
    checks: Dict[str, Dict[str, Any]] = {}

    # 1. Database repository & audit store probes
    try:
        from .db import get_repository

        checks["database"] = {"ready": get_repository().ping()}
    except Exception as exc:
        checks["database"] = {"ready": False, "error": str(exc)}

    try:
        ok, err = get_audit_logger().verify_chain()
        checks["audit_store"] = {"ready": ok, "error": err}
    except Exception as exc:
        checks["audit_store"] = {"ready": False, "error": str(exc)}

    # 2. Agent registry probe
    try:
        from .agents.registry import get_default_registry

        count = len(get_default_registry().list_agents())
        checks["agent_registry"] = {"ready": count == 12, "registered_agents": count}
    except Exception as exc:
        checks["agent_registry"] = {"ready": False, "error": str(exc)}

    # 3. Orchestrator probe
    try:
        from .orchestration import get_shared_orchestrator

        orch = get_shared_orchestrator(settings.orchestrator)
        checks["orchestrator"] = {"ready": orch is not None, "backend": settings.orchestrator}
    except Exception as exc:
        checks["orchestrator"] = {"ready": False, "error": str(exc)}

    # 4. Model gateway probe
    try:
        from .llm.gateway import get_default_gateway

        gw = get_default_gateway()
        avail = [k for k, v in gw.get_provider_health().items() if v.available]
        checks["llm_gateway"] = {"ready": len(avail) >= 1, "mode": settings.llm_mode, "available_providers": avail}
    except Exception as exc:
        checks["llm_gateway"] = {"ready": False, "error": str(exc)}

    all_ready = all(c["ready"] for c in checks.values())
    return {"status": "ready" if all_ready else "degraded", "checks": checks}


@app.get("/health", include_in_schema=False)
async def health_check() -> Dict[str, Any]:
    """Process liveness probe."""
    return {
        "status": "healthy",
        "service": "siliconforge-ai",
        "version": APP_VERSION,
        "environment": settings.environment,
        "uptime_seconds": round(time.monotonic() - _START_TIME, 2),
    }


@app.get("/ready", include_in_schema=False)
async def readiness_check():
    """Real dependency readiness probe returning HTTP 503 when mandatory dependencies fail."""
    report = evaluate_readiness()
    code = 200 if report["status"] == "ready" else 503
    return JSONResponse(status_code=code, content=report)


@app.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    """Prometheus metrics exposition endpoint."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


# Mount v1 router (already declares prefix="/api/v1" — do not double-prefix)
app.include_router(v1_router)
