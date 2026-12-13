"""API key and HMAC-SHA256 JWT authentication + RBAC dependencies for FastAPI."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Callable, Dict, List, Optional

from fastapi import Depends, Header, HTTPException, status
from pydantic import BaseModel, Field

from ..config import Settings, get_settings


class Principal(BaseModel):
    """Authenticated caller identity with role and tenant isolation context."""

    subject: str
    role: str
    tenant_id: str = "default"
    auth_method: str = "anonymous_dev"
    roles: List[str] = Field(default_factory=list)

    def effective_roles(self) -> List[str]:
        return sorted(set([self.role, *self.roles]))


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def create_jwt_token(
    subject: str,
    role: str,
    tenant_id: str = "default",
    secret_key: Optional[str] = None,
    audience: Optional[str] = None,
    ttl_seconds: int = 3600,
) -> str:
    """Issue a signed HS256 JWT token using Python standard library primitives."""
    cfg = get_settings()
    key = (secret_key or cfg.secret_key).encode("utf-8")
    aud = audience or cfg.jwt_audience
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": subject,
        "role": role,
        "tenant_id": tenant_id,
        "aud": aud,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    h_seg = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_seg = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_seg}.{p_seg}".encode("ascii")
    sig = hmac.new(key, signing_input, hashlib.sha256).digest()
    return f"{h_seg}.{p_seg}.{_b64url_encode(sig)}"


def verify_jwt_token(
    token: str,
    secret_key: Optional[str] = None,
    audience: Optional[str] = None,
) -> Principal:
    """Verify an HS256 JWT token signature, expiration, and audience."""
    cfg = get_settings()
    key = (secret_key or cfg.secret_key).encode("utf-8")
    expected_aud = audience or cfg.jwt_audience
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Malformed JWT token")
    h_seg, p_seg, s_seg = parts
    signing_input = f"{h_seg}.{p_seg}".encode("ascii")
    expected_sig = hmac.new(key, signing_input, hashlib.sha256).digest()
    actual_sig = _b64url_decode(s_seg)
    if not hmac.compare_digest(expected_sig, actual_sig):
        raise ValueError("Invalid JWT signature")

    payload = json.loads(_b64url_decode(p_seg).decode("utf-8"))
    if payload.get("exp", 0) < int(time.time()):
        raise ValueError("JWT token expired")
    if expected_aud and payload.get("aud") != expected_aud:
        raise ValueError("JWT audience mismatch")

    role = str(payload.get("role", "viewer"))
    return Principal(
        subject=str(payload["sub"]),
        role=role,
        tenant_id=str(payload.get("tenant_id", "default")),
        auth_method="jwt",
        roles=[role],
    )


def parse_api_keys(raw: str) -> Dict[str, Principal]:
    """Parse API_KEYS env string formatted as 'key:subject:role:tenant,...'."""
    out: Dict[str, Principal] = {}
    for entry in (raw or "").split(","):
        entry = entry.strip()
        if not entry:
            continue
        parts = entry.split(":")
        if len(parts) < 3:
            continue
        api_key, subject, role = parts[0].strip(), parts[1].strip(), parts[2].strip()
        tenant = parts[3].strip() if len(parts) >= 4 and parts[3].strip() else "default"
        if api_key:
            out[api_key] = Principal(
                subject=subject,
                role=role,
                tenant_id=tenant,
                auth_method="api_key",
                roles=[role],
            )
    return out


async def get_current_principal(
    authorization: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None),
    cfg: Settings = Depends(get_settings),
) -> Principal:
    """Authenticate caller via X-API-Key or Bearer JWT.

    In development/test with no API_KEYS configured and no credentials sent,
    returns a local engineer principal so local workflows remain frictionless.
    Whenever API_KEYS is configured or environment=='production', valid credentials
    are strictly required.
    """
    configured_keys = parse_api_keys(cfg.api_keys)

    if x_api_key:
        for stored_key, principal in configured_keys.items():
            if hmac.compare_digest(x_api_key, stored_key):
                return principal
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
        )

    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        try:
            return verify_jwt_token(token, secret_key=cfg.secret_key, audience=cfg.jwt_audience)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid bearer token: {exc}",
            ) from exc

    if configured_keys or cfg.environment == "production":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required (provide X-API-Key or Bearer JWT)",
        )

    return Principal(
        subject="local-dev",
        role="admin",
        tenant_id="default",
        auth_method="anonymous_dev",
        roles=["admin", "engineer", "approver"],
    )


def require_roles(*allowed_roles: str) -> Callable[..., Principal]:
    """FastAPI dependency enforcing role-based access control."""

    async def _guard(principal: Principal = Depends(get_current_principal)) -> Principal:
        effective = set(principal.effective_roles())
        if "admin" in effective or (effective & set(allowed_roles)):
            return principal
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{principal.role}' is not authorized; requires one of {sorted(allowed_roles)}",
        )

    return _guard
