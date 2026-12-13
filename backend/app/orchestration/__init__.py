"""Common orchestration contracts, capability discovery, and runtime framework selector."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Dict, List, Literal, Optional, Protocol

from pydantic import BaseModel, Field

from ..config import settings


class OrchestratorCapabilities(BaseModel):
    """Explicit capability matrix for an orchestration framework."""

    framework: Literal["langgraph", "crewai"]
    native_state_graph: bool
    supports_parallel_execution: bool
    supports_conditional_routing: bool
    supports_durable_checkpoints: bool
    supports_human_interrupts: bool
    supports_resume_after_restart: bool
    supports_streaming: bool
    supports_cancellation: bool
    supports_hierarchical_process: bool
    supports_sequential_process: bool
    checkpoint_backends: List[str] = Field(default_factory=list)
    sdk_installed: bool = True
    notes: List[str] = Field(default_factory=list)


class ExecutionRecord(BaseModel):
    """Tracked state of a workflow execution."""

    execution_id: str
    thread_id: str
    workflow: str
    framework: str
    tenant_id: str
    status: Literal["pending", "running", "interrupted", "completed", "failed", "cancelled", "rejected"]
    started_at: str
    updated_at: str
    assigned_agents: List[str] = Field(default_factory=list)
    completed_agents: List[str] = Field(default_factory=list)
    failed_agents: List[str] = Field(default_factory=list)
    error: Optional[str] = None
    trace_events: List[Dict[str, Any]] = Field(default_factory=list)


class OrchestrationError(RuntimeError):
    """Structured error raised by orchestrators."""

    def __init__(self, framework: str, code: str, message: str, execution_id: Optional[str] = None):
        super().__init__(f"[{framework}:{code}] {message}")
        self.framework = framework
        self.code = code
        self.execution_id = execution_id


class AgentOrchestrator(Protocol):
    """Common orchestration protocol shared by LangGraph and CrewAI adapters."""

    async def execute(self, workflow: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a workflow with given context."""
        ...

    async def resume(self, execution_id: str, approval: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Resume a previously interrupted workflow."""
        ...

    def stream(self, workflow: str, context: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
        """Stream workflow execution updates."""
        ...

    async def cancel(self, execution_id: str) -> bool:
        """Cancel an active or interrupted workflow."""
        ...

    async def get_status(self, execution_id: str) -> Dict[str, Any]:
        """Return structured status for an execution."""
        ...

    def capabilities(self) -> OrchestratorCapabilities:
        """Report framework-specific supported capabilities."""
        ...


class CheckpointState:
    """Typed checkpoint state for backward-compatible inspection."""

    def __init__(
        self,
        execution_id: str,
        workflow: str,
        state: Dict[str, Any],
        checkpoint_id: str,
        timestamp: str,
    ):
        self.execution_id = execution_id
        self.workflow = workflow
        self.state = state
        self.checkpoint_id = checkpoint_id
        self.timestamp = timestamp

    def to_dict(self) -> Dict[str, Any]:
        return {
            "execution_id": self.execution_id,
            "workflow": self.workflow,
            "state": self.state,
            "checkpoint_id": self.checkpoint_id,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CheckpointState":
        return cls(
            execution_id=data["execution_id"],
            workflow=data["workflow"],
            state=data["state"],
            checkpoint_id=data.get("checkpoint_id", ""),
            timestamp=data.get("timestamp", ""),
        )


class BaseOrchestrator(ABC):
    """Base class providing common execution tracking and timestamp utilities."""

    def __init__(self, name: str = "base-orchestrator"):
        self.name = name
        self.active_executions: Dict[str, ExecutionRecord] = {}
        self.checkpoint_store: Dict[str, CheckpointState] = {}

    @abstractmethod
    async def execute(self, workflow: str, context: Dict[str, Any]) -> Dict[str, Any]:
        pass

    @abstractmethod
    async def resume(self, execution_id: str, approval: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        pass

    @abstractmethod
    def stream(self, workflow: str, context: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
        pass

    @abstractmethod
    async def cancel(self, execution_id: str) -> bool:
        pass

    async def get_status(self, execution_id: str) -> Dict[str, Any]:
        rec = self.active_executions.get(execution_id)
        if rec is None:
            raise KeyError(f"Unknown execution_id: {execution_id}")
        return rec.model_dump()

    @abstractmethod
    def capabilities(self) -> OrchestratorCapabilities:
        pass

    def save_checkpoint(
        self,
        execution_id: str,
        workflow: str,
        state: Dict[str, Any],
        checkpoint_id: Optional[str] = None,
    ) -> CheckpointState:
        if checkpoint_id is None:
            checkpoint_id = f"{execution_id}_{workflow}_{len(self.checkpoint_store)}"
        checkpoint = CheckpointState(
            execution_id=execution_id,
            workflow=workflow,
            state=state,
            checkpoint_id=checkpoint_id,
            timestamp=self._get_timestamp(),
        )
        self.checkpoint_store[checkpoint_id] = checkpoint
        return checkpoint

    def restore_checkpoint(self, checkpoint_id: str) -> Optional[CheckpointState]:
        return self.checkpoint_store.get(checkpoint_id)

    @staticmethod
    def _get_timestamp() -> str:
        return datetime.now(timezone.utc).isoformat()


_SHARED_ORCHESTRATORS: Dict[str, BaseOrchestrator] = {}


def create_orchestrator(
    backend: Optional[str] = None,
    **kwargs: Any,
) -> BaseOrchestrator:
    """Create a fresh orchestrator instance for the requested framework."""
    chosen = (backend or settings.orchestrator).lower()
    if chosen == "langgraph":
        from .langgraph_adapter import LangGraphOrchestrator

        return LangGraphOrchestrator(**kwargs)
    if chosen == "crewai":
        from .crewai_adapter import CrewAIOrchestrator

        return CrewAIOrchestrator(**kwargs)
    raise ValueError(f"Unsupported orchestrator backend: {chosen!r}; choose 'langgraph' or 'crewai'")


def get_shared_orchestrator(backend: Optional[str] = None) -> BaseOrchestrator:
    """Return process-scoped orchestrator instance for API routes."""
    chosen = (backend or settings.orchestrator).lower()
    if chosen not in _SHARED_ORCHESTRATORS:
        _SHARED_ORCHESTRATORS[chosen] = create_orchestrator(chosen)
    return _SHARED_ORCHESTRATORS[chosen]


def reset_shared_orchestrators() -> None:
    _SHARED_ORCHESTRATORS.clear()


def get_orchestrator_capabilities() -> Dict[str, Dict[str, Any]]:
    """Discover capabilities of all registered orchestration adapters."""
    out: Dict[str, Dict[str, Any]] = {}
    for name in ("langgraph", "crewai"):
        orch = get_shared_orchestrator(name)
        out[name] = orch.capabilities().model_dump()
    return out
