"""Phase 5 tests: all 12 engineering agents, capability registry, authorization, tracing, and typed execution."""

from __future__ import annotations

import asyncio

from backend.app.agents.base import AgentExecutionInput
from backend.app.agents.registry import AgentRegistry

run = asyncio.run

EXPECTED_12_AGENTS = {
    "supervisor-agent",
    "hardware-engineering-agent",
    "semiconductor-eda-agent",
    "software-engineering-agent",
    "cicd-agent",
    "infrastructure-agent",
    "knowledge-agent",
    "incident-agent",
    "compliance-agent",
    "change-management-agent",
    "evaluation-agent",
    "model-routing-agent",
}


def test_registry_contains_all_twelve_agents_with_complete_metadata():
    reg = AgentRegistry()
    assert set(reg.list_agents()) == EXPECTED_12_AGENTS

    for cap in reg.list_capabilities():
        assert cap.display_name
        assert cap.domain
        assert len(cap.supported_operations) >= 1
        assert len(cap.tools) >= 1
        assert len(cap.required_roles) >= 1
        assert len(cap.limitations) >= 1


def test_agent_authorization_and_trace_id_enforcement():
    reg = AgentRegistry()
    hw = reg.get("hardware-engineering-agent")
    assert hw is not None

    denied = run(
        hw.invoke(
            AgentExecutionInput(
                operation="fleet_summary",
                actor="guest",
                actor_roles=["unprivileged_guest"],
            )
        )
    )
    assert denied.status == "unauthorized"

    allowed = run(
        hw.invoke(
            AgentExecutionInput(
                operation="fleet_summary",
                actor="jatin",
                actor_roles=["engineer"],
                use_llm_reasoning=True,
            )
        )
    )
    assert allowed.status == "completed"
    assert allowed.trace_id.startswith("trc_")
    assert allowed.llm_assisted is True
    assert allowed.result["llm_reasoning"]["execution_mode"] == "offline_deterministic"


def test_supervisor_domain_agent_decomposes_multidomain_task():
    reg = AgentRegistry()
    sup = reg.get("supervisor-agent")
    assert sup is not None
    res = run(
        sup.execute(
            {
                "operation": "decompose",
                "task": "Investigate GPU overheating incident and check timing closure RTL report",
                "use_llm_planning": True,
            }
        )
    )
    assert res["status"] == "completed"
    assert "hardware-engineering-agent" in res["selected_agents"]
    assert "incident-agent" in res["selected_agents"]
    assert "semiconductor-eda-agent" in res["selected_agents"]
    assert res["llm_plan"]["execution_mode"] == "offline_deterministic"
