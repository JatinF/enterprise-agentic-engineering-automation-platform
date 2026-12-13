"""Native CrewAI orchestration adapter sharing domain tool contracts and business logic.

Supports:
- CrewAI Agent, Task, and Crew definitions (sequential and hierarchical processes)
- Native `crewai` SDK execution when installed and live execution is explicitly requested
- Deterministic local CrewAI-compatible execution over shared AgentRegistry tools for offline CI
- Explicit capability discovery documenting where CrewAI differs from LangGraph
"""

from __future__ import annotations

import asyncio
import importlib.util
import time
import uuid
from typing import Any, AsyncIterator, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from ...agents.registry import AgentRegistry, get_default_registry
from .. import (
    AgentOrchestrator,
    BaseOrchestrator,
    ExecutionRecord,
    OrchestratorCapabilities,
)

CREWAI_SDK_AVAILABLE = importlib.util.find_spec("crewai") is not None


class CrewAgentSpec(BaseModel):
    """Framework-neutral CrewAI agent definition mapped to a registered domain agent."""

    role: str
    goal: str
    backstory: str
    agent_name: str
    allow_delegation: bool = False
    tools: List[str] = Field(default_factory=list)


class CrewTaskSpec(BaseModel):
    """Task assigned to a CrewAI agent within a crew."""

    task_id: str
    description: str
    expected_output: str
    agent_name: str
    payload: Dict[str, Any] = Field(default_factory=dict)
    required: bool = True


class CrewDefinition(BaseModel):
    """Complete CrewAI crew configuration."""

    name: str
    process: Literal["sequential", "hierarchical"] = "sequential"
    manager_role: Optional[str] = "Engineering Crew Manager"
    agents: List[CrewAgentSpec]
    tasks: List[CrewTaskSpec]


class CrewAIOrchestrator(BaseOrchestrator, AgentOrchestrator):
    """CrewAI orchestration adapter implementing the shared AgentOrchestrator contract."""

    def __init__(
        self,
        name: str = "crewai-orchestrator",
        registry: Optional[AgentRegistry] = None,
        default_process: Literal["sequential", "hierarchical"] = "sequential",
    ) -> None:
        super().__init__(name)
        self.registry = registry or get_default_registry()
        self.default_process = default_process
        self._cancelled: set[str] = set()
        self._running_tasks: Dict[str, asyncio.Task[Any]] = {}

    def capabilities(self) -> OrchestratorCapabilities:
        return OrchestratorCapabilities(
            framework="crewai",
            native_state_graph=False,
            supports_parallel_execution=False,
            supports_conditional_routing=False,
            supports_durable_checkpoints=False,
            supports_human_interrupts=False,
            supports_resume_after_restart=False,
            supports_streaming=True,
            supports_cancellation=True,
            supports_hierarchical_process=True,
            supports_sequential_process=True,
            checkpoint_backends=[],
            sdk_installed=CREWAI_SDK_AVAILABLE,
            notes=[
                "Supports sequential and hierarchical crew processes sharing SiliconForge AgentRegistry tools.",
                "Does NOT support native mid-graph durable checkpoints or human interrupt/resume (use LangGraph for those).",
                f"Upstream crewai Python package installed: {CREWAI_SDK_AVAILABLE}.",
            ],
        )

    def build_crew(self, workflow: str, context: Dict[str, Any]) -> CrewDefinition:
        """Build a CrewDefinition from workflow context using shared AgentRegistry capabilities."""
        task_text = context.get("task", workflow)
        process: Literal["sequential", "hierarchical"] = context.get("process", self.default_process)
        explicit_agents: Optional[List[str]] = context.get("agents")

        if explicit_agents:
            agent_names = list(explicit_agents)
        else:
            # Reuse SupervisorDomainAgent routing logic for framework parity
            from ...agents.supervisor.agent import DOMAIN_ROUTING_KEYWORDS

            lower = task_text.lower()
            agent_names = [
                name for name, kws in DOMAIN_ROUTING_KEYWORDS.items() if any(kw in lower for kw in kws)
            ] or ["knowledge-agent"]

        required_set = set(context.get("required_agents", agent_names))
        per_agent_payloads: Dict[str, Dict[str, Any]] = context.get("agent_payloads", {})

        crew_agents: List[CrewAgentSpec] = []
        crew_tasks: List[CrewTaskSpec] = []
        for idx, agent_name in enumerate(agent_names, start=1):
            adapter = self.registry.get(agent_name)
            if adapter is not None:
                spec = adapter.spec
                crew_agents.append(
                    CrewAgentSpec(
                        role=spec.display_name,
                        goal=spec.description,
                        backstory=f"Principal {spec.domain} specialist in SiliconForge AI.",
                        agent_name=agent_name,
                        allow_delegation=(process == "hierarchical"),
                        tools=[t.name for t in spec.tools],
                    )
                )
            else:
                crew_agents.append(
                    CrewAgentSpec(
                        role=agent_name,
                        goal=f"Execute {agent_name} engineering tasks",
                        backstory="Custom injected SiliconForge agent.",
                        agent_name=agent_name,
                        allow_delegation=False,
                    )
                )

            payload = dict(per_agent_payloads.get(agent_name, {}))
            payload.setdefault("task", task_text)
            if agent_name == "hardware-engineering-agent" and "operation" not in payload:
                payload["operation"] = "fleet_summary"
            elif agent_name == "knowledge-agent" and "operation" not in payload:
                payload["operation"] = "retrieve"
                payload.setdefault("query", task_text)
            elif agent_name == "compliance-agent" and "resource" not in payload and "resources" not in payload:
                payload["operation"] = "validate"
                payload["resource"] = {"name": workflow, "environment": "development", "owner": context.get("tenant_id", "default")}
            elif agent_name == "change-management-agent" and "operation" not in payload:
                payload["operation"] = "impact"
                payload["components"] = [workflow]
            elif agent_name == "incident-agent" and "operation" not in payload:
                payload["operation"] = "classify"
                payload.setdefault("description", task_text)

            crew_tasks.append(
                CrewTaskSpec(
                    task_id=f"task-{idx}-{agent_name}",
                    description=f"[{workflow}] {task_text}",
                    expected_output=f"Structured engineering output from {agent_name}",
                    agent_name=agent_name,
                    payload=payload,
                    required=agent_name in required_set,
                )
            )

        return CrewDefinition(
            name=workflow,
            process=process,
            agents=crew_agents,
            tasks=crew_tasks,
        )

    def build_native_crewai_objects(self, crew_def: CrewDefinition) -> Any:
        """Construct native crewai.Agent, crewai.Task, and crewai.Crew objects when SDK is installed."""
        if not CREWAI_SDK_AVAILABLE:
            raise ImportError("crewai package is not installed; install with `pip install 'siliconforge-ai[crewai]'`.")
        from crewai import Agent, Crew, Process, Task  # type: ignore[import-not-found]

        agents_map = {
            a.agent_name: Agent(
                role=a.role,
                goal=a.goal,
                backstory=a.backstory,
                allow_delegation=a.allow_delegation,
                verbose=False,
            )
            for a in crew_def.agents
        }
        tasks = [
            Task(
                description=t.description,
                expected_output=t.expected_output,
                agent=agents_map[t.agent_name],
            )
            for t in crew_def.tasks
        ]
        proc = Process.hierarchical if crew_def.process == "hierarchical" else Process.sequential
        return Crew(agents=list(agents_map.values()), tasks=tasks, process=proc, verbose=False)

    async def execute(self, workflow: str, context: Dict[str, Any]) -> Dict[str, Any]:
        execution_id = context.get("execution_id") or f"crew_{uuid.uuid4().hex[:12]}"
        tenant_id = context.get("tenant_id", "default")
        thread_id = f"{tenant_id}:{execution_id}"
        crew_def = self.build_crew(workflow, context)
        now = self._get_timestamp()

        rec = ExecutionRecord(
            execution_id=execution_id,
            thread_id=thread_id,
            workflow=workflow,
            framework="crewai",
            tenant_id=tenant_id,
            status="running",
            started_at=now,
            updated_at=now,
            assigned_agents=[a.agent_name for a in crew_def.agents],
        )
        self.active_executions[execution_id] = rec

        t0 = time.perf_counter()
        use_native_sdk = bool(context.get("use_native_sdk", False))
        if use_native_sdk:
            if not CREWAI_SDK_AVAILABLE:
                raise ImportError(
                    "Native CrewAI execution requested (use_native_sdk=True) but 'crewai' package is not installed. "
                    "Install with `pip install 'siliconforge-ai[crewai]'` or omit use_native_sdk for compatibility mode."
                )
            native_crew = self.build_native_crewai_objects(crew_def)
            if hasattr(native_crew, "kickoff_async"):
                raw_out = await native_crew.kickoff_async(inputs={"task": context.get("task", workflow)})
            else:
                raw_out = await asyncio.to_thread(native_crew.kickoff, inputs={"task": context.get("task", workflow)})
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            rec.status = "completed"
            rec.updated_at = self._get_timestamp()
            rec.completed_agents = list(rec.assigned_agents)
            return {
                "status": "completed",
                "framework": "crewai",
                "execution_mode": "native_crewai",
                "process": crew_def.process,
                "crewai_sdk_installed": True,
                "execution_id": execution_id,
                "thread_id": thread_id,
                "workflow": workflow,
                "tenant_id": tenant_id,
                "assigned_agents": rec.assigned_agents,
                "completed_agents": rec.completed_agents,
                "failed_agents": [],
                "duration_ms": elapsed_ms,
                "results": {"native_output": str(raw_out)},
                "error": None,
                "trace_events": [{"event": "native_crew_kickoff_completed", "timestamp": rec.updated_at}],
            }

        results: Dict[str, Any] = {}
        completed: List[str] = []
        failed: List[str] = []
        trace_events: List[Dict[str, Any]] = [
            {
                "event": "crew_started",
                "process": crew_def.process,
                "manager": crew_def.manager_role if crew_def.process == "hierarchical" else None,
                "agents": rec.assigned_agents,
                "timestamp": now,
            }
        ]

        # Execute tasks sequentially (feeding prior task outputs as shared crew context)
        shared_context: Dict[str, Any] = {}
        for task_spec in crew_def.tasks:
            if execution_id in self._cancelled:
                rec.status = "cancelled"
                rec.updated_at = self._get_timestamp()
                rec.error = "Cancelled by caller"
                return {
                    "status": "cancelled",
                    "framework": "crewai",
                    "process": crew_def.process,
                    "execution_id": execution_id,
                    "thread_id": thread_id,
                    "workflow": workflow,
                    "tenant_id": tenant_id,
                    "results": results,
                    "trace_events": trace_events,
                }

            adapter = self.registry.get(task_spec.agent_name)
            if adapter is None:
                results[task_spec.agent_name] = {
                    "status": "failed",
                    "error": f"Agent {task_spec.agent_name!r} is not registered",
                }
                failed.append(task_spec.agent_name)
                continue

            if crew_def.process == "hierarchical":
                trace_events.append(
                    {
                        "event": "manager_delegated",
                        "manager": crew_def.manager_role,
                        "task_id": task_spec.task_id,
                        "agent": task_spec.agent_name,
                        "timestamp": self._get_timestamp(),
                    }
                )

            payload = {
                **task_spec.payload,
                "prior_crew_outputs": dict(shared_context),
                "trace_id": execution_id,
                "tenant_id": tenant_id,
            }
            try:
                res = await adapter.execute(payload)
                ok = res.get("status") not in ("failed", "error", "timeout", "unauthorized")
                results[task_spec.agent_name] = res
                if ok:
                    completed.append(task_spec.agent_name)
                    shared_context[task_spec.agent_name] = res
                else:
                    failed.append(task_spec.agent_name)
            except Exception as exc:
                results[task_spec.agent_name] = {"status": "failed", "error": str(exc)}
                failed.append(task_spec.agent_name)

            trace_events.append(
                {
                    "event": "task_finished",
                    "task_id": task_spec.task_id,
                    "agent": task_spec.agent_name,
                    "ok": task_spec.agent_name in completed,
                    "timestamp": self._get_timestamp(),
                }
            )

        required_failed = [t.agent_name for t in crew_def.tasks if t.required and t.agent_name in failed]
        final_status = "failed" if required_failed else "completed"
        error = f"Required crew task(s) failed: {required_failed}" if required_failed else None
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        rec.status = final_status
        rec.updated_at = self._get_timestamp()
        rec.completed_agents = completed
        rec.failed_agents = failed
        rec.error = error
        rec.trace_events = trace_events

        return {
            "status": final_status,
            "framework": "crewai",
            "execution_mode": "compatibility_runtime",
            "process": crew_def.process,
            "crewai_sdk_installed": CREWAI_SDK_AVAILABLE,
            "execution_id": execution_id,
            "thread_id": thread_id,
            "workflow": workflow,
            "tenant_id": tenant_id,
            "assigned_agents": rec.assigned_agents,
            "completed_agents": completed,
            "failed_agents": failed,
            "duration_ms": elapsed_ms,
            "results": results,
            "error": error,
            "trace_events": trace_events,
        }

    async def resume(self, execution_id: str, approval: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        raise NotImplementedError(
            "CrewAIOrchestrator does not support native mid-graph checkpoint resume. "
            "Use LangGraphOrchestrator for durable checkpointing and human-in-the-loop interrupts."
        )

    async def stream(self, workflow: str, context: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
        yield {"event": "crew_start", "framework": "crewai", "workflow": workflow}
        result = await self.execute(workflow, context)
        for ev in result.get("trace_events", []):
            yield {"event": "crew_trace", "framework": "crewai", "data": ev}
        yield {"event": "crew_end", "framework": "crewai", "status": result["status"], "execution_id": result["execution_id"]}

    async def cancel(self, execution_id: str) -> bool:
        self._cancelled.add(execution_id)
        rec = self.active_executions.get(execution_id)
        if rec is not None:
            rec.status = "cancelled"
            rec.updated_at = self._get_timestamp()
            rec.error = "Cancelled by caller"
            return True
        return False


__all__ = [
    "CREWAI_SDK_AVAILABLE",
    "CrewAIOrchestrator",
    "CrewAgentSpec",
    "CrewDefinition",
    "CrewTaskSpec",
]
