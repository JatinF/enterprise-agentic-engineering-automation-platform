"""Native LangGraph StateGraph orchestrator with parallel fan-out, checkpoints, interrupts & streaming."""

from __future__ import annotations

import asyncio
import hashlib
import json
import operator
import time
import uuid
from datetime import datetime, timezone
from typing import Annotated, Any, AsyncIterator, Dict, List, Optional, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from ...agents.registry import AgentRegistry, get_default_registry
from ...config import settings
from ...llm.gateway import ModelGateway, get_default_gateway
from ...llm.models import estimate_tokens
from .. import (
    AgentOrchestrator,
    BaseOrchestrator,
    ExecutionRecord,
    OrchestrationError,
    OrchestratorCapabilities,
)
from .checkpointer import create_checkpointer


def _merge_dicts(left: Dict[str, Any], right: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(left)
    merged.update(right)
    return merged


class WorkflowState(TypedDict, total=False):
    """Typed shared state for the native LangGraph StateGraph."""

    execution_id: str
    thread_id: str
    workflow: str
    tenant_id: str
    task: str
    context: Dict[str, Any]
    assigned_agents: List[str]
    required_agents: List[str]
    parallel: bool
    require_human_approval: bool
    approval_decision: Optional[Dict[str, Any]]
    completed_agents: List[str]
    failed_agents: List[str]
    results: Annotated[Dict[str, Any], _merge_dicts]
    trace_events: Annotated[List[Dict[str, Any]], operator.add]
    token_budget: int
    tokens_used: int
    iteration: int
    max_iterations: int
    status: str
    error: Optional[str]


class LangGraphOrchestrator(BaseOrchestrator, AgentOrchestrator):
    """Production-grade native LangGraph StateGraph orchestrator.

    Features:
    - Native StateGraph with conditional routing and domain subgraphs
    - Parallel execution of independent specialist agents via asyncio.gather
    - Durable checkpointing (MemorySaver, SqliteSaver, PostgresSaver)
    - Human-in-the-loop approval via native LangGraph interrupt() and Command(resume=...)
    - Per-agent timeouts, retries, idempotency cache, token budgeting, and context compaction
    - Strict failure semantics: a failed required agent fails the workflow
    """

    def __init__(
        self,
        name: str = "langgraph-orchestrator",
        registry: Optional[AgentRegistry] = None,
        gateway: Optional[ModelGateway] = None,
        checkpointer: Optional[Any] = None,
        checkpointer_backend: Optional[str] = None,
        sqlite_path: Optional[str] = None,
        postgres_url: Optional[str] = None,
        agent_timeout_seconds: Optional[float] = None,
        agent_max_retries: Optional[int] = None,
    ) -> None:
        super().__init__(name)
        self.registry = registry or get_default_registry()
        self.gateway = gateway or get_default_gateway()
        self.agent_timeout_seconds = (
            settings.agent_timeout_seconds if agent_timeout_seconds is None else agent_timeout_seconds
        )
        self.agent_max_retries = (
            settings.agent_max_retries if agent_max_retries is None else agent_max_retries
        )
        self.checkpointer_backend = checkpointer_backend or settings.checkpointer
        self._closable: Optional[Any] = None
        if checkpointer is not None:
            self.checkpointer = checkpointer
        else:
            self.checkpointer, self._closable = create_checkpointer(
                backend=self.checkpointer_backend,
                sqlite_path=sqlite_path or settings.checkpoint_sqlite_path,
                postgres_url=postgres_url or settings.checkpoint_postgres_url,
            )

        self.workflow_registry: Dict[str, Dict[str, Any]] = {
            "engineering_triage": {
                "description": "Multi-domain triage across hardware, incident, and knowledge agents",
                "default_agents": ["hardware-engineering-agent", "knowledge-agent"],
            },
            "hardware_diagnostics": {
                "description": "Fleet health, firmware/driver compatibility, and dependency mapping",
                "default_agents": ["hardware-engineering-agent"],
            },
            "change_approval": {
                "description": "Change impact analysis and compliance validation with human approval",
                "default_agents": ["compliance-agent", "change-management-agent"],
                "require_human_approval": True,
            },
            "eda_timing_closure": {
                "description": "Semiconductor synthesis/timing analysis paired with RAG runbooks",
                "default_agents": ["semiconductor-eda-agent", "knowledge-agent"],
            },
        }
        self._idempotency_cache: Dict[str, Dict[str, Any]] = {}
        self._agent_memory: Dict[str, List[Dict[str, Any]]] = {}
        self._cancelled_threads: set[str] = set()
        self._running_tasks: Dict[str, asyncio.Task[Any]] = {}
        self.graph = self._build_graph()
        self.compiled_graph = self.graph.compile(checkpointer=self.checkpointer)

    def close(self) -> None:
        if self._closable is not None:
            try:
                self._closable.close()
            except Exception:
                pass
            self._closable = None

    def capabilities(self) -> OrchestratorCapabilities:
        return OrchestratorCapabilities(
            framework="langgraph",
            native_state_graph=True,
            supports_parallel_execution=True,
            supports_conditional_routing=True,
            supports_durable_checkpoints=True,
            supports_human_interrupts=True,
            supports_resume_after_restart=self.checkpointer_backend in ("sqlite", "postgres"),
            supports_streaming=True,
            supports_cancellation=True,
            supports_hierarchical_process=True,
            supports_sequential_process=True,
            checkpoint_backends=["memory", "sqlite", "postgres"],
            sdk_installed=True,
            notes=[
                "Built on native langgraph.graph.StateGraph with interrupt()/Command(resume=...).",
                f"Active checkpointer backend: {self.checkpointer_backend}.",
            ],
        )

    def register_workflow(self, name: str, spec: Dict[str, Any]) -> None:
        self.workflow_registry[name] = spec

    def get_tenant_memory(self, tenant_id: str) -> List[Dict[str, Any]]:
        return list(self._agent_memory.get(tenant_id, []))

    # ------------------------------------------------------------------
    # Native StateGraph Construction
    # ------------------------------------------------------------------

    def _build_graph(self) -> StateGraph:
        builder: StateGraph = StateGraph(WorkflowState)
        builder.add_node("decompose", self._node_decompose)
        builder.add_node("human_approval", self._node_human_approval)
        builder.add_node("dispatch_agents", self._node_dispatch_agents)
        builder.add_node("aggregate", self._node_aggregate)

        builder.add_edge(START, "decompose")
        builder.add_conditional_edges(
            "decompose",
            self._route_after_decompose,
            {
                "human_approval": "human_approval",
                "dispatch_agents": "dispatch_agents",
                "aggregate": "aggregate",
            },
        )
        builder.add_conditional_edges(
            "human_approval",
            self._route_after_approval,
            {
                "dispatch_agents": "dispatch_agents",
                "aggregate": "aggregate",
            },
        )
        builder.add_edge("dispatch_agents", "aggregate")
        builder.add_edge("aggregate", END)
        return builder

    async def _node_decompose(self, state: WorkflowState) -> Dict[str, Any]:
        task = state.get("task", "")
        ctx = dict(state.get("context", {}))
        workflow = state.get("workflow", "default")
        token_budget = int(state.get("token_budget", 16_000))

        # Context compaction if oversized
        task_tokens = estimate_tokens(task)
        if task_tokens > token_budget // 2:
            max_chars = max(256, (token_budget // 2) * 4)
            task = task[:max_chars] + "...[compacted]"
            task_tokens = estimate_tokens(task)

        explicit_agents = ctx.get("agents")
        if explicit_agents:
            assigned = list(explicit_agents)
        elif workflow in self.workflow_registry and not task:
            assigned = list(self.workflow_registry[workflow].get("default_agents", []))
        else:
            supervisor = self.registry.get("supervisor-agent")
            assert supervisor is not None
            dec = await supervisor.execute(
                {
                    "operation": "decompose",
                    "task": task or workflow,
                    "use_llm_planning": bool(ctx.get("use_llm_planning", settings.llm_planning)),
                    "trace_id": state.get("execution_id"),
                }
            )
            assigned = dec.get("selected_agents", ["knowledge-agent"])

        required = list(ctx.get("required_agents", assigned))
        require_approval = bool(
            ctx.get(
                "require_human_approval",
                self.workflow_registry.get(workflow, {}).get("require_human_approval", False),
            )
        )

        event = {
            "node": "decompose",
            "timestamp": self._get_timestamp(),
            "assigned_agents": assigned,
            "required_agents": required,
            "require_human_approval": require_approval,
        }
        return {
            "task": task,
            "assigned_agents": assigned,
            "required_agents": required,
            "parallel": len(assigned) > 1,
            "require_human_approval": require_approval,
            "tokens_used": state.get("tokens_used", 0) + task_tokens,
            "iteration": state.get("iteration", 0) + 1,
            "status": "running",
            "trace_events": [event],
        }

    @staticmethod
    def _route_after_decompose(state: WorkflowState) -> str:
        if state.get("iteration", 0) > state.get("max_iterations", 10):
            return "aggregate"
        if state.get("require_human_approval"):
            return "human_approval"
        return "dispatch_agents"

    async def _node_human_approval(self, state: WorkflowState) -> Dict[str, Any]:
        # Native LangGraph interrupt pauses graph execution and persists checkpoint
        decision = interrupt(
            {
                "type": "human_approval_required",
                "execution_id": state["execution_id"],
                "workflow": state["workflow"],
                "task": state["task"],
                "assigned_agents": state.get("assigned_agents", []),
            }
        )
        approved = bool(decision.get("approved", False)) if isinstance(decision, dict) else bool(decision)
        event = {
            "node": "human_approval",
            "timestamp": self._get_timestamp(),
            "approved": approved,
            "decision": decision,
        }
        return {
            "approval_decision": decision if isinstance(decision, dict) else {"approved": approved},
            "status": "running" if approved else "rejected",
            "trace_events": [event],
        }

    @staticmethod
    def _route_after_approval(state: WorkflowState) -> str:
        decision = state.get("approval_decision") or {}
        if decision.get("approved"):
            return "dispatch_agents"
        return "aggregate"

    async def _run_single_agent(
        self,
        execution_id: str,
        tenant_id: str,
        agent_name: str,
        agent_payload: Dict[str, Any],
    ) -> tuple[str, Dict[str, Any], bool]:
        """Run one agent with retry, timeout, and idempotency support."""
        if execution_id in self._cancelled_threads:
            return agent_name, {"status": "cancelled", "error": "Execution cancelled"}, False

        key_raw = json.dumps({"exec": execution_id, "agent": agent_name, "payload": agent_payload}, sort_keys=True, default=str)
        idem_key = hashlib.sha256(key_raw.encode("utf-8")).hexdigest()
        if idem_key in self._idempotency_cache:
            cached = dict(self._idempotency_cache[idem_key])
            cached["idempotent_replay"] = True
            return agent_name, cached, cached.get("status") not in ("failed", "error", "timeout", "unauthorized")

        agent = self.registry.get(agent_name)
        if agent is None:
            return (
                agent_name,
                {"status": "failed", "error": f"Agent {agent_name!r} is not registered"},
                False,
            )

        last_err: Optional[str] = None
        for attempt in range(self.agent_max_retries + 1):
            try:
                res = await asyncio.wait_for(
                    agent.execute(
                        {
                            **agent_payload,
                            "trace_id": execution_id,
                            "tenant_id": tenant_id,
                            "timeout_seconds": self.agent_timeout_seconds,
                        }
                    ),
                    timeout=self.agent_timeout_seconds + 0.5,
                )
                ok = res.get("status") not in ("failed", "error", "timeout", "unauthorized")
                if ok:
                    self._idempotency_cache[idem_key] = dict(res)
                    return agent_name, res, True
                last_err = str(res.get("error", f"Agent returned status={res.get('status')}"))
            except Exception as exc:
                last_err = str(exc)
            if attempt < self.agent_max_retries:
                await asyncio.sleep(0.02 * (attempt + 1))

        return (
            agent_name,
            {"status": "failed", "agent": agent_name, "error": last_err or "Unknown agent failure"},
            False,
        )

    async def _node_dispatch_agents(self, state: WorkflowState) -> Dict[str, Any]:
        execution_id = state["execution_id"]
        tenant_id = state.get("tenant_id", "default")
        assigned = state.get("assigned_agents", [])
        ctx = state.get("context", {})
        per_agent_payloads: Dict[str, Dict[str, Any]] = ctx.get("agent_payloads", {})

        t0 = time.perf_counter()
        coros = []
        for agent_name in assigned:
            payload = dict(per_agent_payloads.get(agent_name, {}))
            payload.setdefault("task", state.get("task", ""))
            # Provide safe default payloads when called in generic workflow mode
            if agent_name == "hardware-engineering-agent" and "operation" not in payload:
                payload["operation"] = "fleet_summary"
            elif agent_name == "knowledge-agent" and "operation" not in payload:
                payload["operation"] = "retrieve"
                payload.setdefault("query", state.get("task", "engineering"))
            elif agent_name == "model-routing-agent" and "task" not in payload:
                payload["task"] = state.get("task", "")
            elif agent_name == "compliance-agent" and "resource" not in payload and "resources" not in payload:
                payload["operation"] = "validate"
                payload["resource"] = {"name": state["workflow"], "environment": "development", "owner": tenant_id}
            elif agent_name == "change-management-agent" and "operation" not in payload:
                payload["operation"] = "impact"
                payload["components"] = [state["workflow"]]
            elif agent_name == "incident-agent" and "operation" not in payload:
                payload["operation"] = "classify"
                payload.setdefault("description", state.get("task", ""))
            elif agent_name == "evaluation-agent" and "operation" not in payload:
                payload["operation"] = "evaluate_retrieval"
                payload.setdefault("retrieved", ["doc-1"])
                payload.setdefault("relevant", ["doc-1"])
            coros.append(self._run_single_agent(execution_id, tenant_id, agent_name, payload))

        outcomes = await asyncio.gather(*coros)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        results: Dict[str, Any] = {}
        completed: List[str] = []
        failed: List[str] = []
        for agent_name, res, ok in outcomes:
            results[agent_name] = res
            if ok:
                completed.append(agent_name)
            else:
                failed.append(agent_name)

        event = {
            "node": "dispatch_agents",
            "timestamp": self._get_timestamp(),
            "parallel": len(assigned) > 1,
            "completed_agents": completed,
            "failed_agents": failed,
            "duration_ms": elapsed_ms,
        }
        return {
            "results": results,
            "completed_agents": completed,
            "failed_agents": failed,
            "trace_events": [event],
        }

    async def _node_aggregate(self, state: WorkflowState) -> Dict[str, Any]:
        if state.get("status") == "rejected":
            final_status = "rejected"
            error = "Workflow rejected during human approval gate"
        elif state["execution_id"] in self._cancelled_threads:
            final_status = "cancelled"
            error = "Workflow was cancelled"
        else:
            required = set(state.get("required_agents", []))
            failed = set(state.get("failed_agents", []))
            failed_required = sorted(required & failed)
            if failed_required:
                final_status = "failed"
                error = f"Required agent(s) failed: {failed_required}"
            else:
                final_status = "completed"
                error = None

        tenant_id = state.get("tenant_id", "default")
        self._agent_memory.setdefault(tenant_id, []).append(
            {
                "execution_id": state["execution_id"],
                "workflow": state["workflow"],
                "status": final_status,
                "completed_agents": state.get("completed_agents", []),
                "timestamp": self._get_timestamp(),
            }
        )
        event = {
            "node": "aggregate",
            "timestamp": self._get_timestamp(),
            "final_status": final_status,
            "error": error,
        }
        return {"status": final_status, "error": error, "trace_events": [event]}

    # ------------------------------------------------------------------
    # Public Orchestrator Interface
    # ------------------------------------------------------------------

    async def execute(self, workflow: str, context: Dict[str, Any]) -> Dict[str, Any]:
        execution_id = context.get("execution_id") or f"exec_{uuid.uuid4().hex[:12]}"
        tenant_id = context.get("tenant_id", "default")
        thread_id = f"{tenant_id}:{execution_id}"
        now = self._get_timestamp()

        record = ExecutionRecord(
            execution_id=execution_id,
            thread_id=thread_id,
            workflow=workflow,
            framework="langgraph",
            tenant_id=tenant_id,
            status="running",
            started_at=now,
            updated_at=now,
        )
        self.active_executions[execution_id] = record

        initial_state: WorkflowState = {
            "execution_id": execution_id,
            "thread_id": thread_id,
            "workflow": workflow,
            "tenant_id": tenant_id,
            "task": context.get("task", workflow),
            "context": dict(context),
            "assigned_agents": [],
            "required_agents": [],
            "parallel": False,
            "require_human_approval": bool(context.get("require_human_approval", False)),
            "approval_decision": None,
            "completed_agents": [],
            "failed_agents": [],
            "results": {},
            "trace_events": [],
            "token_budget": int(context.get("token_budget", 16_000)),
            "tokens_used": 0,
            "iteration": 0,
            "max_iterations": int(context.get("max_iterations", 10)),
            "status": "running",
            "error": None,
        }

        config = {"configurable": {"thread_id": thread_id}}
        task = asyncio.create_task(self.compiled_graph.ainvoke(initial_state, config=config))
        self._running_tasks[execution_id] = task
        try:
            final_state = await task
        except asyncio.CancelledError:
            record.status = "cancelled"
            record.updated_at = self._get_timestamp()
            record.error = "Execution cancelled"
            return {
                "status": "cancelled",
                "framework": "langgraph",
                "execution_id": execution_id,
                "thread_id": thread_id,
                "workflow": workflow,
                "tenant_id": tenant_id,
            }
        finally:
            self._running_tasks.pop(execution_id, None)

        return self._format_graph_output(execution_id, thread_id, workflow, tenant_id, final_state, config)

    async def resume(self, execution_id: str, approval: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if execution_id in self._cancelled_threads:
            raise OrchestrationError("langgraph", "cancelled", f"Execution {execution_id} was cancelled", execution_id)

        rec = self.active_executions.get(execution_id)
        tenant_id = rec.tenant_id if rec else (approval or {}).get("tenant_id", "default")
        thread_id = rec.thread_id if rec else f"{tenant_id}:{execution_id}"
        config = {"configurable": {"thread_id": thread_id}}

        snapshot = await self.compiled_graph.aget_state(config)
        if not snapshot or not snapshot.values:
            raise ValueError(f"No checkpoint found for execution_id: {execution_id}")

        workflow = snapshot.values.get("workflow", "unknown")
        final_state = await self.compiled_graph.ainvoke(
            Command(resume=approval or {"approved": True}),
            config=config,
        )
        return self._format_graph_output(execution_id, thread_id, workflow, tenant_id, final_state, config)

    async def stream(self, workflow: str, context: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
        execution_id = context.get("execution_id") or f"exec_{uuid.uuid4().hex[:12]}"
        tenant_id = context.get("tenant_id", "default")
        thread_id = f"{tenant_id}:{execution_id}"
        config = {"configurable": {"thread_id": thread_id}}

        initial_state: WorkflowState = {
            "execution_id": execution_id,
            "thread_id": thread_id,
            "workflow": workflow,
            "tenant_id": tenant_id,
            "task": context.get("task", workflow),
            "context": dict(context),
            "assigned_agents": [],
            "required_agents": [],
            "parallel": False,
            "require_human_approval": bool(context.get("require_human_approval", False)),
            "approval_decision": None,
            "completed_agents": [],
            "failed_agents": [],
            "results": {},
            "trace_events": [],
            "token_budget": int(context.get("token_budget", 16_000)),
            "tokens_used": 0,
            "iteration": 0,
            "max_iterations": int(context.get("max_iterations", 10)),
            "status": "running",
            "error": None,
        }

        yield {
            "event": "workflow_start",
            "framework": "langgraph",
            "execution_id": execution_id,
            "thread_id": thread_id,
            "workflow": workflow,
        }
        async for update in self.compiled_graph.astream(initial_state, config=config, stream_mode="updates"):
            yield {
                "event": "node_update",
                "framework": "langgraph",
                "execution_id": execution_id,
                "data": update,
            }
        yield {
            "event": "workflow_end",
            "framework": "langgraph",
            "execution_id": execution_id,
        }

    async def cancel(self, execution_id: str) -> bool:
        self._cancelled_threads.add(execution_id)
        task = self._running_tasks.get(execution_id)
        if task and not task.done():
            task.cancel()
        rec = self.active_executions.get(execution_id)
        if rec is not None:
            rec.status = "cancelled"
            rec.updated_at = self._get_timestamp()
            rec.error = "Cancelled by caller"
            return True
        return False

    def _format_graph_output(
        self,
        execution_id: str,
        thread_id: str,
        workflow: str,
        tenant_id: str,
        final_state: Dict[str, Any],
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        interrupted = "__interrupt__" in final_state
        status_val = "interrupted" if interrupted else final_state.get("status", "completed")
        interrupt_payload = None
        if interrupted:
            raw_intr = final_state["__interrupt__"]
            interrupt_payload = [getattr(item, "value", item) for item in raw_intr]

        now = self._get_timestamp()
        rec = self.active_executions.get(execution_id)
        if rec is None:
            rec = ExecutionRecord(
                execution_id=execution_id,
                thread_id=thread_id,
                workflow=workflow,
                framework="langgraph",
                tenant_id=tenant_id,
                status=status_val,
                started_at=now,
                updated_at=now,
            )
            self.active_executions[execution_id] = rec
        rec.status = status_val
        rec.updated_at = now
        rec.assigned_agents = list(final_state.get("assigned_agents", []))
        rec.completed_agents = list(final_state.get("completed_agents", []))
        rec.failed_agents = list(final_state.get("failed_agents", []))
        rec.error = final_state.get("error")
        rec.trace_events = list(final_state.get("trace_events", []))

        return {
            "status": status_val,
            "framework": "langgraph",
            "execution_id": execution_id,
            "thread_id": thread_id,
            "workflow": workflow,
            "tenant_id": tenant_id,
            "assigned_agents": rec.assigned_agents,
            "completed_agents": rec.completed_agents,
            "failed_agents": rec.failed_agents,
            "parallel": bool(final_state.get("parallel", False)),
            "results": final_state.get("results", {}),
            "interrupt": interrupt_payload,
            "error": rec.error,
            "trace_events": rec.trace_events,
        }


__all__ = ["LangGraphOrchestrator", "WorkflowState", "create_checkpointer"]
