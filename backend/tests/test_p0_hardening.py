"""P0 regression tests: tenant-scoped chunk IDs, claim-level citation attribution (no fake [1]),
durable DB workflow ownership, fail-closed auth, mandatory server approval policy, 503 readiness, and CrewAI execution modes.
"""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from backend.app.agents.knowledge.agent import KnowledgeAgent
from backend.app.db import reset_repository
from backend.app.main import app
from backend.app.orchestration.crewai_adapter import CREWAI_SDK_AVAILABLE, CrewAIOrchestrator
from backend.app.rag.enterprise import attribute_claims
from backend.app.rag.pipeline import Citation

run = asyncio.run


def test_identical_doc_across_tenants_has_distinct_chunk_ids_and_isolated_deletion():
    ka = KnowledgeAgent(backend="memory")
    text = "H100 SXM5 thermal throttling begins at 90C; inspect fan RPM immediately."

    r_a = run(ka.execute({"operation": "ingest", "source": "runbook.md", "text": text, "tenant_id": "tenant-a"}))
    r_b = run(ka.execute({"operation": "ingest", "source": "runbook.md", "text": text, "tenant_id": "tenant-b"}))

    assert r_a["chunk_ids"] != r_b["chunk_ids"]
    assert all(cid.startswith("tenant-a:") for cid in r_a["chunk_ids"])
    assert all(cid.startswith("tenant-b:") for cid in r_b["chunk_ids"])

    # Deleting tenant-a's copy MUST NOT delete or corrupt tenant-b's copy
    del_a = run(ka.execute({"operation": "delete", "source": "runbook.md", "tenant_id": "tenant-a"}))
    assert del_a["deleted"] is True

    q_a = run(ka.execute({"operation": "answer", "query": "H100 thermal throttling fan", "tenant_id": "tenant-a"}))
    q_b = run(ka.execute({"operation": "answer", "query": "H100 thermal throttling fan", "tenant_id": "tenant-b"}))
    assert q_a["status"] == "insufficient_context"
    assert q_b["status"] == "completed"
    assert "[1]" in q_b["answer"]


def test_claim_attribution_rejects_unsupported_claims_without_fake_citation():
    contexts = [{"id": "c1", "text": "Fan RPM dropped below 1800 on gpu-02-0.", "source": "hw-log", "score": 0.9}]
    citations = [Citation(marker="1", chunk_id="c1", source="hw-log", snippet=contexts[0]["text"], score=0.9)]

    # Completely unsupported hallucinated claim MUST NOT receive a fake [1]
    bad = attribute_claims("Quantum solar flares melted the submarine fiber optic cable.", contexts, citations)
    assert bad["supported_claims"] == []
    assert len(bad["unsupported_claims"]) == 1
    assert bad["attributed_answer"] is None

    # Grounded claim receives verified citation [1]
    good = attribute_claims("Fan RPM dropped below 1800 on gpu-02-0.", contexts, citations)
    assert len(good["supported_claims"]) == 1
    assert good["support_ratio"] == 1.0
    assert "[1]" in (good["attributed_answer"] or "")


def test_durable_db_ownership_fail_closed_duplicate_rejection_and_mandatory_approval(tmp_path):
    db_url = f"sqlite:///{(tmp_path / 'ownership.db').as_posix()}"
    reset_repository(db_url)
    client = TestClient(app)
    try:
        # 1. Unknown execution_id MUST fail closed with 404
        assert client.get("/api/v1/workflows/nonexistent_exec_id/status").status_code == 404
        assert (
            client.post("/api/v1/workflows/nonexistent_exec_id/resume", json={"approved": True}).status_code == 404
        )

        # 2. Server-side mandatory approval policy cannot be bypassed by client require_approval=False
        r_mand = client.post(
            "/api/v1/workflows/execute",
            json={
                "workflow": "change_approval",
                "task": "Upgrade firmware on rack R01",
                "execution_id": "exec_fixed_001",
                "require_approval": False,
            },
        )
        assert r_mand.status_code == 200
        assert r_mand.json()["status"] == "interrupted"

        # 3. Duplicate execution_id reuse rejected with 409 Conflict
        r_dup = client.post(
            "/api/v1/workflows/execute",
            json={
                "workflow": "hardware_diagnostics",
                "task": "Reuse ID attempt",
                "execution_id": "exec_fixed_001",
            },
        )
        assert r_dup.status_code == 409

        # 4. Ownership survives repository reopen (simulating process restart)
        reopened = reset_repository(db_url)
        rec = reopened.get_workflow("exec_fixed_001")
        assert rec is not None
        assert rec["workflow"] == "change_approval"
    finally:
        reset_repository("sqlite:///:memory:")


def test_readiness_returns_503_consistently_on_both_root_and_v1_when_degraded(monkeypatch):
    import backend.app.main as main_mod

    monkeypatch.setattr(
        main_mod,
        "evaluate_readiness",
        lambda: {"status": "degraded", "checks": {"database": {"ready": False, "error": "connection refused"}}},
    )
    client = TestClient(app)
    assert client.get("/ready").status_code == 503
    assert client.get("/api/v1/ready").status_code == 503


def test_crewai_explicit_execution_mode_and_strict_native_sdk_guard():
    orch = CrewAIOrchestrator()
    res = run(
        orch.execute(
            "mode_check",
            {"task": "Check hardware fleet", "agents": ["hardware-engineering-agent"]},
        )
    )
    assert res["execution_mode"] == "compatibility_runtime"

    if not CREWAI_SDK_AVAILABLE:
        with pytest.raises(ImportError, match="crewai"):
            run(
                orch.execute(
                    "native_check",
                    {"task": "Check hardware fleet", "agents": ["hardware-engineering-agent"], "use_native_sdk": True},
                )
            )
