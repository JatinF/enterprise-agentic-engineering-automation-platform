"""Phase 1 tests: startup, packaging, FastAPI routes, OpenAPI schema, and Prometheus metrics."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def test_health_ready_and_prometheus_metrics():
    h = client.get("/health")
    assert h.status_code == 200
    body = h.json()
    assert body["status"] == "healthy"
    assert body["service"] == "siliconforge-ai"
    assert "uptime_seconds" in body

    r = client.get("/ready")
    assert r.status_code == 200
    rbody = r.json()
    assert rbody["status"] == "ready"
    assert rbody["checks"]["orchestrator"]["ready"] is True

    m = client.get("/metrics")
    assert m.status_code == 200
    assert "siliconforge_http_requests_total" in m.text


def test_openapi_has_v1_routes_and_no_double_prefix():
    schema = client.get("/openapi.json").json()
    paths = list(schema["paths"].keys())
    assert any(p.startswith("/api/v1/") for p in paths)
    assert not any(p.startswith("/api/v1/api/v1") for p in paths)


def test_api_v1_agents_capabilities_and_hardware_summary():
    agents_resp = client.get("/api/v1/agents")
    assert agents_resp.status_code == 200
    assert agents_resp.json()["count"] == 12

    caps_resp = client.get("/api/v1/orchestration/capabilities")
    assert caps_resp.status_code == 200
    frameworks = caps_resp.json()["frameworks"]
    assert frameworks["langgraph"]["supports_durable_checkpoints"] is True
    assert frameworks["crewai"]["supports_durable_checkpoints"] is False

    hw_resp = client.get("/api/v1/hardware/fleet/summary")
    assert hw_resp.status_code == 200
    summary = hw_resp.json()["summary"]
    assert summary["total_assets"] == 8
    assert summary["critical_anomalies"] >= 2


def test_api_v1_workflow_execute_interrupt_and_resume():
    exec_resp = client.post(
        "/api/v1/workflows/execute",
        json={
            "workflow": "hardware_diagnostics",
            "task": "Check hardware fleet health on rack R01",
            "orchestrator": "langgraph",
            "tenant_id": "api-test-tenant",
            "require_approval": True,
        },
    )
    assert exec_resp.status_code == 200
    data = exec_resp.json()
    assert data["status"] == "interrupted"
    exec_id = data["execution_id"]

    resume_resp = client.post(
        f"/api/v1/workflows/{exec_id}/resume",
        json={"approved": True, "approver": "principal-eng", "orchestrator": "langgraph"},
    )
    assert resume_resp.status_code == 200
    assert resume_resp.json()["status"] == "completed"


def test_api_v1_llm_generate_and_models():
    gen = client.post(
        "/api/v1/llm/generate",
        json={"prompt": "Summarize thermal telemetry on gpu-02-0"},
    )
    assert gen.status_code == 200
    body = gen.json()
    assert body["execution_mode"] == "offline_deterministic"

    models = client.get("/api/v1/llm/models")
    assert models.status_code == 200
    assert len(models.json()["models"]) >= 5
