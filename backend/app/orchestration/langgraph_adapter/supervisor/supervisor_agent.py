"""Supervisor Agent backed by the native LangGraph StateGraph orchestrator.

Preserves backward-compatible SupervisorAgent class name while delegating all execution,
checkpointing, interrupts, parallel dispatch, and cancellation to LangGraphOrchestrator.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ....agents.registry import AgentRegistry
from .. import LangGraphOrchestrator, WorkflowState


class SupervisorAgent(LangGraphOrchestrator):
    """Native LangGraph-backed Supervisor Agent."""

    def __init__(
        self,
        name: str = "supervisor-agent",
        agents: Optional[Dict[str, Any]] = None,
        registry: Optional[AgentRegistry] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(name=name, registry=registry, **kwargs)
        # Allow injecting custom/test agent doubles while preserving default 12-agent registry
        if agents:
            from ....agents.base import AgentCapabilitySpec, ManagedAgentAdapter

            for agent_name, agent_obj in agents.items():
                if isinstance(agent_obj, ManagedAgentAdapter):
                    self.registry._agents[agent_name] = agent_obj
                else:
                    spec = AgentCapabilitySpec(
                        agent_name=agent_name,
                        display_name=agent_name,
                        domain="custom",
                        description=f"Injected agent {agent_name}",
                        supported_operations=["execute"],
                    )
                    self.registry._agents[agent_name] = ManagedAgentAdapter(agent=agent_obj, spec=spec)


SupervisorState = WorkflowState

__all__ = ["SupervisorAgent", "SupervisorState"]
