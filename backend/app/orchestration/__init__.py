"""Orchestration interfaces and base implementations for the platform."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Protocol
import json

# ============================================================================
# Orchestration Protocol
# ============================================================================


class AgentOrchestrator(Protocol):
    """Protocol defining the orchestration contract for agent frameworks."""

    async def execute(self, workflow: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a workflow with given context."""
        ...

    async def resume(self, execution_id: str) -> Dict[str, Any]:
        """Resume a previously interrupted workflow."""
        ...

    async def stream(self, workflow: str, context: Dict[str, Any]):
        """Stream workflow execution updates."""
        ...

    async def cancel(self, execution_id: str) -> bool:
        """Cancel a running workflow."""
        ...


# ============================================================================
# Checkpoint State
# ============================================================================


class CheckpointState:
    """Typed checkpoint state for durable execution resume."""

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


# ============================================================================
# Base Orchestrator Implementation
# ============================================================================


class BaseOrchestrator(ABC):
    """Base class providing common orchestration functionality."""

    def __init__(self, name: str = "base-orchestrator"):
        self.name = name
        self.active_executions: Dict[str, Dict[str, Any]] = {}
        self.checkpoint_store: Dict[str, CheckpointState] = {}

    @abstractmethod
    async def execute(self, workflow: str, context: Dict[str, Any]) -> Dict[str, Any]:
        pass

    @abstractmethod
    async def resume(self, execution_id: str) -> Dict[str, Any]:
        pass

    @abstractmethod
    async def stream(self, workflow: str, context: Dict[str, Any]):
        pass

    @abstractmethod
    async def cancel(self, execution_id: str) -> bool:
        pass

    def save_checkpoint(
        self,
        execution_id: str,
        workflow: str,
        state: Dict[str, Any],
        checkpoint_id: Optional[str] = None,
    ) -> CheckpointState:
        """Save a workflow checkpoint for durable execution."""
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
        """Restore a previously saved checkpoint."""
        return self.checkpoint_store.get(checkpoint_id)

    @staticmethod
    def _get_timestamp() -> str:
        from datetime import datetime, timezone
        return datetime.now(timezone.utc).isoformat()