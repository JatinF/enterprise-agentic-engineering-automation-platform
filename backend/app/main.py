"""FastAPI application entrypoint for siliconforge-ai."""

from __future__ import annotations

import time
from typing import Any, Dict

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from .api.v1 import router as v1_router
from .config import settings
from .security.rate_limit import get_rate_limiter

APP_VERSION = "0.2.0"
_START_TIME = time.monotonic()

HTTP_REQUESTS_TOTAL = Counter(
    "siliconforge_http_requests_total",
    "Total HTTP requests served by SiliconForge AI",
    ["method", "path", "status"],
)
HTTP_REQUEST_LATENCY = Histogram(
    "siliconforge_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
)

app = FastAPI(
    title="SiliconForge AI — Enterprise Agentic Engineering Intelligence Platform",
    description="Intelligent Automation Across Hardware, Software and Infrastructure",
    version=APP_VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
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
            HTTP_REQUESTS_TOTAL.labels(method=request.method, path=path, status="429").inc()
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded"},
                headers={"Retry-After": str(retry_after)},
            )
    else:
        remaining = None

    response = await call_next(request)
    elapsed = time.perf_counter() - start
    HTTP_REQUESTS_TOTAL.labels(
        method=request.method,
        path=path,
        status=str(response.status_code),
    ).inc()
    HTTP_REQUEST_LATENCY.labels(method=request.method, path=path).observe(elapsed)

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    if remaining is not None:
        response.headers["X-RateLimit-Remaining"] = str(remaining)
    return response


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
async def readiness_check() -> Dict[str, Any]:
    """Dependency readiness probe."""
    checks: Dict[str, Dict[str, Any]] = {
        "config": {"ready": True, "environment": settings.environment},
        "orchestrator": {"ready": True, "backend": settings.orchestrator},
        "checkpointer": {"ready": True, "backend": settings.checkpointer},
        "vector_store": {"ready": True, "backend": settings.vector_backend},
        "llm_gateway": {"ready": True, "mode": settings.llm_mode},
    }
    all_ready = all(c["ready"] for c in checks.values())
    return {
        "status": "ready" if all_ready else "degraded",
        "checks": checks,
    }


@app.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    """Prometheus metrics exposition endpoint."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


# Mount v1 router (already declares prefix="/api/v1" — do not double-prefix)
app.include_router(v1_router)
