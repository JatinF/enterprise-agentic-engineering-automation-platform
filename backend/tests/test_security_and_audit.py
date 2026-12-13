"""Security & governance tests: API keys, HS256 JWT, RBAC enforcement, rate limiting, and audit persistence."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings, get_settings
from backend.app.main import app
from backend.app.security import (
    AuditLogger,
    SlidingWindowRateLimiter,
    create_jwt_token,
    reset_audit_logger,
    reset_rate_limiter,
    verify_jwt_token,
)


def test_jwt_create_verify_and_tamper_rejection():
    token = create_jwt_token(
        subject="alice",
        role="approver",
        tenant_id="fab-west",
        secret_key="super-secret-signing-key-for-tests-32chars",
        audience="siliconforge-api",
        ttl_seconds=300,
    )
    principal = verify_jwt_token(
        token,
        secret_key="super-secret-signing-key-for-tests-32chars",
        audience="siliconforge-api",
    )
    assert principal.subject == "alice"
    assert principal.role == "approver"
    assert principal.tenant_id == "fab-west"

    # Tampered signature fails verification
    tampered = token[:-4] + "AAAA"
    with pytest.raises(ValueError):
        verify_jwt_token(
            tampered,
            secret_key="super-secret-signing-key-for-tests-32chars",
            audience="siliconforge-api",
        )


def test_api_key_authentication_and_rbac_enforcement():
    test_cfg = Settings(
        environment="test",
        api_keys="eng-key:alice:engineer:acme,appr-key:bob:approver:acme,view-key:carol:viewer:acme",
        secret_key="test-secret-key-at-least-thirty-two-chars",
    )
    app.dependency_overrides[get_settings] = lambda: test_cfg
    reset_audit_logger()
    reset_rate_limiter()
    client = TestClient(app)
    try:
        # 1. Missing credentials -> 401
        r_unauth = client.post(
            "/api/v1/workflows/execute",
            json={"workflow": "hw", "task": "check fleet"},
        )
        assert r_unauth.status_code == 401

        # 2. Viewer role cannot execute workflows -> 403
        r_forbid = client.post(
            "/api/v1/workflows/execute",
            headers={"X-API-Key": "view-key"},
            json={"workflow": "hw", "task": "check fleet"},
        )
        assert r_forbid.status_code == 403

        # 3. Engineer can execute workflow with approval gate -> 200 interrupted
        r_exec = client.post(
            "/api/v1/workflows/execute",
            headers={"X-API-Key": "eng-key"},
            json={"workflow": "hw", "task": "check fleet", "require_approval": True, "tenant_id": "acme"},
        )
        assert r_exec.status_code == 200
        exec_id = r_exec.json()["execution_id"]

        # 4. Engineer cannot approve/resume -> 403
        r_eng_resume = client.post(
            f"/api/v1/workflows/{exec_id}/resume",
            headers={"X-API-Key": "eng-key"},
            json={"approved": True, "approver": "alice"},
        )
        assert r_eng_resume.status_code == 403

        # 5. Approver exchanges API key for JWT and approves -> 200 completed
        r_tok = client.post(
            "/api/v1/auth/token",
            headers={"X-API-Key": "appr-key"},
            json={"ttl_seconds": 600},
        )
        assert r_tok.status_code == 200
        jwt_token = r_tok.json()["access_token"]

        r_appr_resume = client.post(
            f"/api/v1/workflows/{exec_id}/resume",
            headers={"Authorization": f"Bearer {jwt_token}"},
            json={"approved": True, "approver": "bob"},
        )
        assert r_appr_resume.status_code == 200
        assert r_appr_resume.json()["status"] == "completed"

        # 6. Audit trail captured execute, token issuance, and resume
        r_audit = client.get("/api/v1/audit", headers={"X-API-Key": "eng-key"})
        assert r_audit.status_code == 200
        actions = {e["action"] for e in r_audit.json()["entries"]}
        assert {"workflow.execute", "auth.issue_token", "workflow.resume"} <= actions
    finally:
        app.dependency_overrides.clear()


def test_sliding_window_rate_limiter_enforces_limit():
    limiter = SlidingWindowRateLimiter(limit_per_minute=2, window_seconds=60.0)
    ok1, rem1, _ = limiter.check("client-a")
    ok2, rem2, _ = limiter.check("client-a")
    ok3, rem3, retry = limiter.check("client-a")
    assert ok1 is True and rem1 == 1
    assert ok2 is True and rem2 == 0
    assert ok3 is False and rem3 == 0 and retry > 0


def test_sqlite_audit_logger_persists_across_reopen(tmp_path):
    db_path = str(tmp_path / "audit.db")
    logger1 = AuditLogger(db_path)
    logger1.record(actor="alice", action="workflow.execute", resource="exec_1", tenant_id="t1")
    logger1.close()

    logger2 = AuditLogger(db_path)
    entries = logger2.list_entries(tenant_id="t1")
    logger2.close()
    assert len(entries) == 1
    assert entries[0].actor == "alice"
    assert entries[0].resource == "exec_1"
