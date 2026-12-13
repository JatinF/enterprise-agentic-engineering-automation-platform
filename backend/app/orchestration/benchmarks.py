"""Comparative benchmark executing equivalent workflows across LangGraph and CrewAI."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Dict

from .crewai_adapter import CrewAIOrchestrator
from .langgraph_adapter import LangGraphOrchestrator


async def run_framework_comparison() -> Dict[str, Any]:
    """Execute identical multi-agent engineering workflows on both orchestrators and measure results."""
    workflow = "engineering_triage"
    context = {
        "task": "Check hardware fleet health, compliance policy status, and change impact for GPU rack R01",
        "agents": [
            "hardware-engineering-agent",
            "compliance-agent",
            "change-management-agent",
        ],
        "tenant_id": "benchmark-tenant",
    }

    lg = LangGraphOrchestrator(checkpointer_backend="memory")
    crew_seq = CrewAIOrchestrator(default_process="sequential")
    crew_hier = CrewAIOrchestrator(default_process="hierarchical")

    t0 = time.perf_counter()
    lg_res = await lg.execute(workflow, context)
    lg_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    t1 = time.perf_counter()
    crew_seq_res = await crew_seq.execute(workflow, {**context, "process": "sequential"})
    crew_seq_ms = round((time.perf_counter() - t1) * 1000.0, 2)

    t2 = time.perf_counter()
    crew_hier_res = await crew_hier.execute(workflow, {**context, "process": "hierarchical"})
    crew_hier_ms = round((time.perf_counter() - t2) * 1000.0, 2)

    return {
        "workflow": workflow,
        "agents": context["agents"],
        "results": {
            "langgraph": {
                "status": lg_res["status"],
                "latency_ms": lg_ms,
                "parallel": lg_res["parallel"],
                "completed_agents": lg_res["completed_agents"],
                "capabilities": lg.capabilities().model_dump(),
            },
            "crewai_sequential": {
                "status": crew_seq_res["status"],
                "latency_ms": crew_seq_ms,
                "process": crew_seq_res["process"],
                "completed_agents": crew_seq_res["completed_agents"],
                "capabilities": crew_seq.capabilities().model_dump(),
            },
            "crewai_hierarchical": {
                "status": crew_hier_res["status"],
                "latency_ms": crew_hier_ms,
                "process": crew_hier_res["process"],
                "completed_agents": crew_hier_res["completed_agents"],
            },
        },
    }


if __name__ == "__main__":
    report = asyncio.run(run_framework_comparison())
    print(json.dumps(report, indent=2))
