import asyncio

import pytest

from backend.app.agents.change_management.agent import ChangeManagementAgent
from backend.app.agents.cicd.agent import CICDAgent, CICDPipeline, PipelineStage
from backend.app.agents.compliance.agent import ComplianceAgent
from backend.app.agents.evaluation.agent import (citation_validity, groundedness, retrieval_metrics,
                                                 tool_call_correctness)
from backend.app.agents.incident.agent import IncidentResponseAgent
from backend.app.agents.knowledge.agent import KnowledgeAgent
from backend.app.agents.model_routing.agent import ModelRoutingAgent
from backend.app.rag.ingestion.chunker import chunk_document
from backend.app.rag.retrieval.bm25 import BM25Index
from backend.app.rag.retrieval.fusion import reciprocal_rank_fusion
from backend.app.vectorstores.adapters.milvus_store import to_milvus_expr
from backend.app.vectorstores.factory import create_vector_store

run = asyncio.run

DOCS = {
    "gpu-runbook": "GPU node overheating runbook. When GPU temperature exceeds 85C, check fan RPM and "
                   "airflow. Throttling begins at 90C. Replace failed fans and reseat the heatsink.",
    "timing-guide": "Setup timing violations occur when negative slack appears on critical paths. "
                    "Fix by pipelining the datapath, upsizing cells or relaxing the clock constraint.",
    "k8s-oom": "Pods killed with OOMKilled exit code 137 need higher memory limits or a leak fix.",
}


def test_chunker_respects_limits_and_overlap():
    text = " ".join(f"Sentence number {i} about signal clk_{i}." for i in range(100))
    chunks = chunk_document(text, "doc", max_words=40, overlap_words=8)
    assert len(chunks) > 1
    assert all(len(c.text.split()) <= 40 for c in chunks)
    assert len({c.id for c in chunks}) == len(chunks)


def test_bm25_exact_term_and_remove():
    idx = BM25Index()
    for k, v in DOCS.items():
        idx.add(k, v)
    assert idx.search("OOMKilled 137")[0][0] == "k8s-oom"
    idx.remove("k8s-oom")
    assert all(d != "k8s-oom" for d, _ in idx.search("OOMKilled 137"))


def test_rrf_rewards_agreement():
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["b", "a", "d"]])
    assert {fused[0][0], fused[1][0]} == {"a", "b"}
    assert fused[-1][0] in {"c", "d"}


def test_knowledge_agent_grounded_cited_answer_and_refusal():
    agent = KnowledgeAgent()
    for src, text in DOCS.items():
        run(agent.execute({"operation": "ingest", "text": text, "source": src}))
    res = run(agent.execute({"operation": "answer", "query": "GPU temperature fan overheating"}))
    assert res["status"] == "completed"
    assert res["citations"][0]["source"] == "gpu-runbook"
    g = groundedness(res["answer"], [c["snippet"] for c in res["citations"]])
    assert g["score"] >= 0.8
    assert citation_validity(res["answer"], len(res["citations"]))["valid"]
    miss = run(agent.execute({"operation": "answer", "query": "zzqx unrelated quokka"}))
    assert miss["status"] == "insufficient_context"


def test_metadata_filter_in_memory_store():
    agent = KnowledgeAgent()
    run(agent.execute({"operation": "ingest", "text": DOCS["gpu-runbook"], "source": "a", "metadata": {"team": "hw"}}))
    run(agent.execute({"operation": "ingest", "text": DOCS["gpu-runbook"], "source": "b", "metadata": {"team": "sw"}}))
    res = run(agent.execute({"operation": "retrieve", "query": "GPU fan", "filter": {"team": "sw"}}))
    assert {c["source"] for c in res["citations"]} == {"b"}


def test_milvus_filter_expression():
    assert to_milvus_expr({"team": "hw", "sev": [1, 2]}) == 'metadata["team"] == "hw" and metadata["sev"] in [1, 2]'


def test_factory_rejects_unknown_backend():
    with pytest.raises(ValueError):
        create_vector_store("faiss", "c", 8)


def test_retrieval_metrics():
    m = retrieval_metrics(["x", "a", "y"], ["a"], k=3)
    assert m["recall@3"] == 1.0 and m["mrr"] == 0.5


def test_tool_call_correctness():
    exp = [{"tool": "get_telemetry", "args": {"node": "gpu-7"}}]
    assert tool_call_correctness(exp, [{"tool": "get_telemetry", "args": {"node": "gpu-7", "x": 1}}])["score"] == 1.0
    assert tool_call_correctness(exp, [{"tool": "get_telemetry", "args": {"node": "gpu-8"}}])["score"] == 0.0


def test_incident_triage_correlates_precursor():
    res = run(IncidentResponseAgent().execute({
        "operation": "triage",
        "description": "GPU node shutdown after overheating, fan failure suspected",
        "incident_time": "2026-01-01T10:00:00",
        "events": [{"timestamp": "2026-01-01T09:42:00", "type": "fan_rpm_low", "source": "gpu-7"},
                   {"timestamp": "2026-01-01T07:00:00", "type": "unrelated", "source": "x"}],
    }))
    assert res["classification"]["category"] == "thermal"
    assert res["requires_human_approval"] is True
    assert res["correlation"]["earliest_signal"]["type"] == "fan_rpm_low"
    assert len(res["correlation"]["related_events"]) == 1


def test_compliance_flags_violations():
    agent = ComplianceAgent()
    bad = agent.validate({"name": "svc", "environment": "production", "runs_as_root": True, "config": {"password": "x"}})
    ids = {v["policy_id"] for v in bad["violations"]}
    assert {"SEC-001", "SEC-002", "SEC-003", "OPS-001"} <= ids
    good = agent.validate({"name": "svc", "environment": "production", "approved_by": "lead", "owner": "team"})
    assert good["compliant"]


def test_change_management_impact_and_separation_of_duties():
    agent = ChangeManagementAgent({"db": ["api"], "api": ["web", "worker"]})
    cr = agent.create("upgrade db", ["db"], requester="alice")
    assert cr["impact"]["downstream"] == ["api", "web", "worker"]
    agent.transition(cr["id"], "submitted", "alice")
    with pytest.raises(PermissionError):
        agent.transition(cr["id"], "approved", "alice")
    assert agent.transition(cr["id"], "approved", "bob")["state"] == "approved"
    with pytest.raises(ValueError):
        agent.transition(cr["id"], "submitted", "bob")


def test_model_routing():
    r = ModelRoutingAgent()
    assert r.route("summarize this log line")["model"] in ("local-small", "fast-hosted")
    hard = r.route("find the root cause and design a timing closure plan", tool_count=3)
    assert hard["model"] == "frontier-reasoning"
    assert r.route("root cause why", max_latency_ms=500)["degraded"] is True
    assert r.route("x", data_must_stay_local=True, requires_tools=True)["model"] is None


def test_cicd_timeout_diagnosis():
    agent = CICDAgent()
    agent.analyzed_pipelines["p1"] = CICDPipeline(
        pipeline_id="p1", name="ci", status="failed",
        stages=[PipelineStage(stage_id="build", name="build", status="failed", exit_code=124)])
    res = run(agent.execute({"operation": "diagnose_pipeline", "pipeline_id": "p1"}))
    assert res["analysis"]["failure_type"] == "timeout"
