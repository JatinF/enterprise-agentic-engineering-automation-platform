"""API v1 routes for enterprise-agentic-engineering-automation-platform."""

from fastapi import APIRouter, Depends, HTTPException, status
from typing import List

from ...config import settings

router = APIRouter(prefix="/api/v1", tags=["v1"])


@router.get("/health", include_in_schema=False)
async def api_health():
    """Health check endpoint."""
    return {"status": "healthy", "service": "enterprise-agentic-platform"}


@router.get("/ready", include_in_schema=False)
async def api_ready():
    """Readiness check endpoint."""
    return {"status": "ready", "service": "enterprise-agentic-platform"}