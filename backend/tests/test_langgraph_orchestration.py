"""Phase 2 tests: native LangGraph StateGraph orchestration, parallel execution, interrupts, SQLite resume, retries & failure semantics."""

from __future__ import annotations

import asyncio
import time
from typing import Any, Dict

import pytest

from backend.app.agents.base import AgentCapabilitySpec, ManagedAgentAdapter
from backend.app.agents.registry import AgentRegistry
from backend.app.orchestration.langgraph_adapter import LangGraphOrchestrator
from backend.app.orchestration.langgraph_adapter.supervisor.supervisor_agent import SupervisorAgent

run = asyncio.run


class SlowAgent:
    def __init__(self, delay: float = 0.08):
        self.delay = delay
        self.calls = 0

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        self.calls += 1
        await asyncio.sleep(self.delay)
        return {"status": "completed", "calls": self.calls}


class FlakyAgent:
    def __init__(self, fail_times: int = 1):
        self.fail_times = fail_times
        self.attempts = 0

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        self.attempts += 1
        if self.attempts <= self.fail_times:
            raise RuntimeError(f"transient failure #{self.attempts}")
        return {"status": "completed", "attempts": self.attempts}


class AlwaysFailsAgent:
    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        raise RuntimeError("hard hardware collector failure")


def test_langgraph_parallel_execution_runs_concurrently():
    reg = AgentRegistry()
    a1, a2 = SlowAgent(0.10), SlowAgent(0.10)
    for name, obj in (("slow-a", a1), ("slow-b", a2)):
        reg._agents[name] = ManagedAgentAdapter(
            obj,
            AgentCapabilitySpec(
                agent_name=name,
                display_name=name,
                domain="test",
                description="test",
                supported_operations=["execute"],
            ),
        )

    orch = LangGraphOrchestrator(registry=reg, checkpointer_backend="memory")
    t0 = time.perf_counter()
    res = run(orch.execute("parallel_test", {"task": "run two slow agents", "agents": ["slow-a", "slow-b"]}))
    elapsed = time.perf_counter() - t0

    assert res["status"] == "completed"
    assert res["parallel"] is True
    assert set(res["completed_agents"]) == {"slow-a", "slow-b"}
    # Parallel execution should finish well under sequential 0.20s
    assert elapsed < 0.19


def test_langgraph_sqlite_checkpoint_survives_orchestrator_restart(tmp_path):
    db_file = str(tmp_path / "checkpoints.db")
    orch1 = LangGraphOrchestrator(checkpointer_backend="sqlite", sqlite_path=db_file)
    try:
        res1 = run(
            orch1.execute(
                "change_approval",
                {
                    "task": "Upgrade GPU VBIOS on rack R01",
                    "agents": ["hardware-engineering-agent"],
                    "tenant_id": "tenant-alpha",
                    "require_human_approval": True,
                },
            )
        )
        assert res1["status"] == "interrupted"
        assert res1["interrupt"] is not None
        exec_id = res1["execution_id"]
    finally:
        orch1.close()

    # Simulate process restart with a brand-new orchestrator instance against the same SQLite DB
    orch2 = LangGraphOrchestrator(checkpointer_backend="sqlite", sqlite_path=db_file)
    try:
        res2 = run(orch2.resume(exec_id, approval={"approved": True, "approver": "lead", "tenant_id": "tenant-alpha"}))
        assert res2["status"] == "completed"
        assert "hardware-engineering-agent" in res2["completed_agents"]
    finally:
        orch2.close()


def test_langgraph_human_approval_rejection():
    orch = LangGraphOrchestrator(checkpointer_backend="memory")
    res1 = run(
        orch.execute(
            "change_approval",
            {
                "task": "Drain production node",
                "agents": ["hardware-engineering-agent"],
                "require_human_approval": True,
            },
        )
    )
    assert res1["status"] == "interrupted"

    res2 = run(orch.resume(res1["execution_id"], approval={"approved": False, "approver": "sec-lead"}))
    assert res2["status"] == "rejected"
    assert res2["completed_agents"] == []


def test_langgraph_required_agent_failure_fails_workflow():
    sup = SupervisorAgent(agents={"broken-agent": AlwaysFailsAgent()}, agent_max_retries=0)
    res = run(
        sup.execute(
            "critical_check",
            {
                "task": "Run critical check",
                "agents": ["broken-agent"],
                "required_agents": ["broken-agent"],
            },
        )
    )
    assert res["status"] == "failed"
    assert "broken-agent" in res["failed_agents"]
    assert "broken-agent" in (res["error"] or "")


def test_langgraph_retry_recovers_from_transient_failure():
    flaky = FlakyAgent(fail_times=1)
    sup = SupervisorAgent(agents={"flaky-agent": flaky}, agent_max_retries=2)
    res = run(sup.execute("retry_test", {"task": "retry flaky", "agents": ["flaky-agent"]}))
    assert res["status"] == "completed"
    assert flaky.attempts == 2


def test_langgraph_streaming_and_cancellation():
    orch = LangGraphOrchestrator(checkpointer_backend="memory")

    async def collect_stream():
        events = []
        async for ev in orch.stream(
            "stream_test",
            {"task": "Check hardware fleet", "agents": ["hardware-engineering-agent"]},
        ):
            events.append(ev)
        return events

    events = run(collect_stream())
    assert events[0]["event"] == "workflow_start"
    assert any(e["event"] == "node_update" for e in events)
    assert events[-1]["event"] == "workflow_end"

    # Cancellation of an interrupted workflow prevents resume
    intr = run(
        orch.execute(
            "cancel_test",
            {"task": "Cancel me", "agents": ["hardware-engineering-agent"], "require_human_approval": True},
        )
    )
    assert run(orch.cancel(intr["execution_id"])) is True
    with pytest.raises(RuntimeError):
        run(orch.resume(intr["execution_id"], approval={"approved": True}))
