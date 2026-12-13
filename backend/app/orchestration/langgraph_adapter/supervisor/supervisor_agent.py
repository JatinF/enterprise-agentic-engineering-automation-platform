"""Supervisor Agent for the LangGraph orchestrator.

Implements task decomposition, routing, orchestration and result aggregation
as specified in the platform requirements.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, cast

from langgraph.graph import StateGraph, Message, END
from langgraph.checkpoint import Checkpoint
from langgraph.graph.message import add_messages

from ..orchestration import (
    AgentOrchestrator,
    BaseOrchestrator,
    CheckpointState,
    Checkpoint,
)


class SupervisorState(Dict[str, Any]):
    """Typed state for the supervisor workflow."""

    workflow_id: str
    task: str
    context: Dict[str, Any]
    agent_assignments: Dict[str, List[str]]
    completed_agents: List[str]
    results: Dict[str, Any]
    status: str
    error: Optional[str]


class SupervisorAgent(BaseOrchestrator, AgentOrchestrator):
    """Supervisor Agent that decomposes tasks and routes to specialized agents.

    Responsibilities:
    - Task decomposition into sub-workflows
    - Routing between specialized agents (Hardware, Software, EDA, etc.)
    - Parallel execution of independent agents
    - Result aggregation and validation
    - Checkpointing for durable execution
    - Human-in-the-loop approval workflows
    """

    def __init__(
        self,
        name: str = "supervisor-agent",
        agents: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(name)
        self.agents: Dict[str, Any] = agents or {}
        self.workflow_state: Optional[SupervisorState] = None

    async def execute(
        self, workflow: str, context: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Execute workflow: decompose task, route agents, aggregate results."""

        # Step 1: Decompose the task
        task = context.get("task", workflow)
        agent_assignments = await self._decompose_task(task, context)

        # Step 2: Initialize state
        self.workflow_state = SupervisorState(
            workflow_id=context.get("execution_id", "default"),
            task=task,
            context=context,
            agent_assignments=agent_assignments,
            completed_agents=[],
            results={},
            status="running",
            error=None,
        )

        # Step 3: Execute agents (potentially in parallel)
        execution_results = await self._execute_agents(agent_assignments, context)

        # Step 4: Aggregate results
        aggregated = await self._aggregate_results(execution_results)

        # Step 5: Update state
        self.workflow_state.results = aggregated
        self.workflow_state.completed_agents = list(agent_assignments.keys())
        self.workflow_state.status = "completed"

        return {
            "status": "completed",
            "workflow": workflow,
            "task": task,
            "agent_assignments": agent_assignments,
            "aggregated_results": aggregated,
            "execution_id": self.workflow_id,
        }

    async def resume(self, execution_id: str) -> Dict[str, Any]:
        """Resume workflow from checkpoint."""
        checkpoint = self.restore_checkpoint(execution_id)
        if checkpoint is None or checkpoint.state is None:
            raise ValueError(f"No checkpoint found for execution_id: {execution_id}")

        # Restore state from checkpoint
        self.workflow_state = SupervisorState(**checkpoint.state)

        # Re-execute any pending agents
        pending = set(self.workflow_state.agent_assignments.keys()) - set(
            self.workflow_state.completed_agents
        )

        if pending:
            execution_results = await self._execute_agents(
                {k: v for k, v in self.workflow_state.agent_assignments.items()
                 if k in pending},
                self.workflow_state.context,
            )
            aggregated = await self._aggregate_results(execution_results)
            self.workflow_state.results = aggregated
            self.workflow_state.completed_agents = list(
                self.workflow_state.agent_assignments.keys()
            )

        self.workflow_state.status = "completed"

        return {
            "status": "resumed",
            "execution_id": execution_id,
            "workflow": self.workflow_state.task,
            "results": self.workflow_state.results,
        }

    async def stream(self, workflow: str, context: Dict[str, Any]):
        """Stream workflow execution updates."""
        # Yield intermediate states for UI streaming
        yield {"type": "workflow_start", "workflow": workflow, "task": context.get("task", "")}

    async def cancel(self, execution_id: str) -> bool:
        """Cancel a running workflow."""
        if self.workflow_state and self.workflow_state.workflow_id == execution_id:
            self.workflow_state.status = "cancelled"
            return True
        return False

    async def _decompose_task(
        self, task: str, context: Dict[str, Any]
    ) -> Dict[str, List[str]]:
        """Decompose a task into agent assignments."""
        # Default decomposition - override with domain-specific logic
        assignments: Dict[str, List[str]] = {}

        task_lower = task.lower()

        if any(kw in task_lower for kw in ["hardware", "server", "gpu", "cpu", "telemetry"]):
            assignments["hardware"] = ["hardware-engineering-agent"]

        if any(kw in task_lower for kw in ["software", "repository", "ci/cd", "code"]):
            assignments["software"] = ["software-engineering-agent"]

        if any(kw in task_lower for kw in ["eda", "timing", "rtl", "verilog"]):
            assignments["eda"] = ["semiconductor-eda-agent"]

        if any(kw in task_lower for kw in ["incident", "failure", "root cause"]):
            assignments["incident"] = ["incident-response-agent"]

        if any(kw in task_lower for kw in ["change", "migration", "upgrade"]):
            assignments["change"] = ["change-management-agent"]

        if any(kw in task_lower for kw in ["evaluate", "test", "quality"]):
            assignments["evaluation"] = ["evaluation-agent"]

        # If no specific assignment, use general agent
        if not assignments:
            assignments["general"] = ["general-agent"]

        return assignments

    async def _execute_agents(
        self, agent_assignments: Dict[str, List[str]], context: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Execute assigned agents and collect results."""
        results: Dict[str, Any] = {}

        for agent_type, agent_names in agent_assignments.items():
            for agent_name in agent_names:
                if agent_name in self.agents:
                    agent = self.agents[agent_name]
                    try:
                        agent_result = await agent.execute(context)
                        results[agent_name] = agent_result
                    except Exception as e:
                        results[agent_name] = {
                            "status": "error",
                            "error": str(e),
                            "agent": agent_name,
                        }
                else:
                    results[agent_name] = {
                        "status": "skipped",
                        "reason": f"Agent {agent_name} not available",
                    }

        return results

    async def _aggregate_results(
        self, execution_results: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Aggregate results from all executed agents."""
        aggregated: Dict[str, Any] = {}

        for agent_name, result in execution_results.items():
            if result.get("status") == "error":
                # Log error but continue
                aggregated[agent_name] = {
                    "error": result["error"],
                    "status": "failed",
                }
            else:
                aggregated[agent_name] = result

        return aggregated