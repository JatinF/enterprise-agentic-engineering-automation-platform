"""Phase 3 tests: CrewAI orchestration adapter, framework independence, and comparative benchmark."""

from __future__ import annotations

import asyncio

import pytest

from backend.app.orchestration import create_orchestrator, get_orchestrator_capabilities
from backend.app.orchestration.benchmarks import run_framework_comparison
from backend.app.orchestration.crewai_adapter import CrewAIOrchestrator

run = asyncio.run


def test_runtime_orchestrator_factory_and_capability_differences():
    lg = create_orchestrator("langgraph")
    crew = create_orchestrator("crewai")

    lg_caps = lg.capabilities()
    crew_caps = crew.capabilities()

    assert lg_caps.framework == "langgraph"
    assert crew_caps.framework == "crewai"
    assert lg_caps.supports_durable_checkpoints is True
    assert crew_caps.supports_durable_checkpoints is False
    assert lg_caps.supports_human_interrupts is True
    assert crew_caps.supports_human_interrupts is False
    assert crew_caps.supports_hierarchical_process is True

    all_caps = get_orchestrator_capabilities()
    assert set(all_caps.keys()) == {"langgraph", "crewai"}


def test_crewai_sequential_and_hierarchical_execution():
    orch = CrewAIOrchestrator()
    ctx = {
        "task": "Assess hardware fleet health and compliance posture",
        "agents": ["hardware-engineering-agent", "compliance-agent"],
        "tenant_id": "crew-tenant",
    }

    seq_res = run(orch.execute("fleet_audit", {**ctx, "process": "sequential"}))
    assert seq_res["status"] == "completed"
    assert seq_res["process"] == "sequential"
    assert seq_res["completed_agents"] == ["hardware-engineering-agent", "compliance-agent"]

    hier_res = run(orch.execute("fleet_audit", {**ctx, "process": "hierarchical"}))
    assert hier_res["status"] == "completed"
    assert hier_res["process"] == "hierarchical"
    assert any(ev.get("event") == "manager_delegated" for ev in hier_res["trace_events"])


def test_crewai_explicitly_reports_unsupported_resume():
    orch = CrewAIOrchestrator()
    with pytest.raises(NotImplementedError):
        run(orch.resume("crew_nonexistent"))


def test_equivalent_workflow_comparison_across_langgraph_and_crewai():
    report = run(run_framework_comparison())
    assert report["results"]["langgraph"]["status"] == "completed"
    assert report["results"]["crewai_sequential"]["status"] == "completed"
    assert report["results"]["crewai_hierarchical"]["status"] == "completed"
    assert report["results"]["langgraph"]["latency_ms"] >= 0.0
    assert report["results"]["crewai_sequential"]["latency_ms"] >= 0.0
