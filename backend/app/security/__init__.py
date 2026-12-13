"""Security subsystem: API key & JWT authentication, RBAC, rate limiting, and persistent audit logging."""

from .audit import AuditEntry, AuditLogger, get_audit_logger, reset_audit_logger
from .auth import (
    Principal,
    create_jwt_token,
    get_current_principal,
    parse_api_keys,
    require_roles,
    verify_jwt_token,
)
from .rate_limit import SlidingWindowRateLimiter, get_rate_limiter, reset_rate_limiter

__all__ = [
    "AuditEntry",
    "AuditLogger",
    "Principal",
    "SlidingWindowRateLimiter",
    "create_jwt_token",
    "get_audit_logger",
    "get_current_principal",
    "get_rate_limiter",
    "parse_api_keys",
    "require_roles",
    "reset_audit_logger",
    "reset_rate_limiter",
    "verify_jwt_token",
]
