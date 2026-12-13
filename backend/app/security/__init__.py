"""Security subsystem: API key & JWT authentication, key rotation, revocation, RBAC, sanitizers, rate limiting, and tamper-evident audit logging."""

from .audit import AuditEntry, AuditLogger, get_audit_logger, reset_audit_logger
from .auth import (
    JWT_ISSUER,
    Principal,
    TokenRevocationStore,
    create_jwt_token,
    get_current_principal,
    get_revocation_store,
    parse_api_keys,
    require_roles,
    verify_jwt_token,
)
from .rate_limit import SlidingWindowRateLimiter, get_rate_limiter, reset_rate_limiter
from .sanitizer import detect_prompt_injection, redact_sensitive_data, validate_safe_path

__all__ = [
    "JWT_ISSUER",
    "AuditEntry",
    "AuditLogger",
    "Principal",
    "SlidingWindowRateLimiter",
    "TokenRevocationStore",
    "create_jwt_token",
    "detect_prompt_injection",
    "get_audit_logger",
    "get_current_principal",
    "get_rate_limiter",
    "get_revocation_store",
    "parse_api_keys",
    "redact_sensitive_data",
    "require_roles",
    "reset_audit_logger",
    "reset_rate_limiter",
    "validate_safe_path",
    "verify_jwt_token",
]
