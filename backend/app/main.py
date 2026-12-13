"""FastAPI application entrypoint for enterprise-agentic-engineering-automation-platform."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from .config import settings

app = FastAPI(
    title="Enterprise Agentic Engineering Automation Platform",
    description="Full-stack agentic AI platform for hardware, semiconductor and software engineering automation",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Trusted host middleware
if settings.trusted_hosts:
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=settings.trusted_hosts,
    )

# Health check endpoints
@app.get("/health", include_in_schema=False)
async def health_check():
    return {"status": "healthy"}

@app.get("/ready", include_in_schema=False)
async def readiness_check():
    return {"status": "ready"}

@app.get("/metrics", include_in_schema=False)
async def metrics():
    return {"status": "metrics endpoint - Prometheus integration"}

# API v1 router will be included here
# from .api.v1 import router
# app.include_router(router, prefix="/api/v1")
