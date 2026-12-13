"""API v1 routes for siliconforge-ai."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from ..config import settings

router = APIRouter(prefix="/api/v1", tags=["v1"])


class WorkflowExecuteRequest(BaseModel):
    workflow: str = Field(..., min_length=1, description="Workflow identifier or name")
    task: str = Field(..., min_length=1, description="Engineering task description")
    context: Dict[str, Any] = Field(default_factory=dict)
    orchestrator: Optional[str] = Field(None, description="langgraph or crewai")
    tenant_id: str = Field("default", min_length=1)
    require_approval: bool = False


class WorkflowResumeRequest(BaseModel):
    approved: bool = True
    approver: str = Field("operator", min_length=1)
    comment: Optional[str] = None
    orchestrator: Optional[str] = None


class KnowledgeIngestRequest(BaseModel):
    source: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class KnowledgeQueryRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(5, ge=1, le=50)
    mode: str = Field("hybrid", pattern="^(hybrid|vector|lexical)$")
    filter: Optional[Dict[str, Any]] = None


class LLMGenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    system_prompt: Optional[str] = None
    max_latency_ms: Optional[int] = Field(None, ge=1)
    max_cost_usd: Optional[float] = Field(None, ge=0.0)
    data_residency: Optional[str] = None
    local_only: bool = False
    requires_tools: bool = False
    preferred_model: Optional[str] = None


@router.get("/health", include_in_schema=False)
async def api_health() -> Dict[str, Any]:
    """API v1 liveness endpoint."""
    return {
        "status": "healthy",
        "service": "siliconforge-ai",
        "environment": settings.environment,
    }


@router.get("/ready", include_in_schema=False)
async def api_ready() -> Dict[str, Any]:
    """API v1 readiness endpoint."""
    return {
        "status": "ready",
        "service": "siliconforge-ai",
        "orchestrator": settings.orchestrator,
        "vector_backend": settings.vector_backend,
        "llm_mode": settings.llm_mode,
    }


@router.get("/orchestration/capabilities")
async def get_orchestration_capabilities() -> Dict[str, Any]:
    """Return capability matrix across available orchestration frameworks."""
    from ..orchestration import get_orchestrator_capabilities

    return {
        "default_orchestrator": settings.orchestrator,
        "frameworks": get_orchestrator_capabilities(),
    }


@router.post("/workflows/execute")
async def execute_workflow(req: WorkflowExecuteRequest) -> Dict[str, Any]:
    """Execute an engineering workflow through the selected orchestrator."""
    from ..orchestration import get_shared_orchestrator

    orch = get_shared_orchestrator(req.orchestrator or settings.orchestrator)
    ctx = {
        **req.context,
        "task": req.task,
        "tenant_id": req.tenant_id,
        "require_human_approval": req.require_approval,
    }
    try:
        return await orch.execute(req.workflow, ctx)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Workflow execution failed: {exc}",
        ) from exc


@router.post("/workflows/{execution_id}/resume")
async def resume_workflow(execution_id: str, req: WorkflowResumeRequest) -> Dict[str, Any]:
    """Resume an interrupted workflow execution."""
    from ..orchestration import get_shared_orchestrator

    orch = get_shared_orchestrator(req.orchestrator or settings.orchestrator)
    try:
        return await orch.resume(
            execution_id,
            approval={"approved": req.approved, "approver": req.approver, "comment": req.comment},
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except NotImplementedError as exc:
        raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=str(exc)) from exc


@router.post("/workflows/{execution_id}/cancel")
async def cancel_workflow(
    execution_id: str,
    orchestrator: Optional[str] = Query(None),
) -> Dict[str, Any]:
    """Cancel an active or interrupted workflow execution."""
    from ..orchestration import get_shared_orchestrator

    orch = get_shared_orchestrator(orchestrator or settings.orchestrator)
    cancelled = await orch.cancel(execution_id)
    if not cancelled:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution not found or not cancellable: {execution_id}",
        )
    return {"execution_id": execution_id, "cancelled": True}


@router.get("/workflows/{execution_id}/status")
async def workflow_status(
    execution_id: str,
    orchestrator: Optional[str] = Query(None),
) -> Dict[str, Any]:
    """Retrieve execution status for a workflow run."""
    from ..orchestration import get_shared_orchestrator

    orch = get_shared_orchestrator(orchestrator or settings.orchestrator)
    try:
        return await orch.get_status(execution_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/agents")
async def list_agents() -> Dict[str, Any]:
    """List all registered engineering agents and their capabilities."""
    from ..agents.registry import get_default_registry

    registry = get_default_registry()
    return {
        "count": len(registry.list_agents()),
        "agents": [spec.model_dump() for spec in registry.list_capabilities()],
    }


@router.post("/agents/{agent_name}/execute")
async def execute_agent(agent_name: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Execute a specific registered engineering agent."""
    from ..agents.registry import get_default_registry

    registry = get_default_registry()
    agent = registry.get(agent_name)
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown agent: {agent_name}",
        )
    try:
        return await agent.execute(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/knowledge/ingest")
async def ingest_knowledge(req: KnowledgeIngestRequest) -> Dict[str, Any]:
    """Ingest engineering documentation into the hybrid RAG pipeline."""
    from ..agents.registry import get_default_registry

    if len(req.text) > settings.max_ingest_chars:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Document exceeds max_ingest_chars ({settings.max_ingest_chars})",
        )
    agent = get_default_registry().get("knowledge-agent")
    assert agent is not None
    return await agent.execute(
        {"operation": "ingest", "source": req.source, "text": req.text, "metadata": req.metadata}
    )


@router.post("/knowledge/query")
async def query_knowledge(req: KnowledgeQueryRequest) -> Dict[str, Any]:
    """Query the hybrid RAG pipeline for grounded, cited answers."""
    from ..agents.registry import get_default_registry

    agent = get_default_registry().get("knowledge-agent")
    assert agent is not None
    return await agent.execute(
        {
            "operation": "answer",
            "query": req.query,
            "top_k": req.top_k,
            "mode": req.mode,
            "filter": req.filter,
        }
    )


@router.post("/llm/generate")
async def llm_generate(req: LLMGenerateRequest) -> Dict[str, Any]:
    """Execute a routed LLM request through the unified model gateway."""
    from ..llm.gateway import get_default_gateway
    from ..llm.models import LLMMessage, LLMRequest

    gateway = get_default_gateway()
    messages: List[LLMMessage] = []
    if req.system_prompt:
        messages.append(LLMMessage(role="system", content=req.system_prompt))
    messages.append(LLMMessage(role="user", content=req.prompt))
    request = LLMRequest(
        messages=messages,
        max_latency_ms=req.max_latency_ms,
        max_cost_usd=req.max_cost_usd,
        data_residency=req.data_residency,
        local_only=req.local_only,
        requires_tools=req.requires_tools,
        preferred_model=req.preferred_model,
    )
    response = await gateway.generate(request)
    return response.model_dump()


@router.get("/llm/models")
async def list_llm_models() -> Dict[str, Any]:
    """List registered models, capabilities, and provider health."""
    from ..llm.gateway import get_default_gateway

    gateway = get_default_gateway()
    return {
        "llm_mode": settings.llm_mode,
        "models": [m.model_dump() for m in gateway.list_models()],
        "provider_health": {k: v.model_dump() for k, v in gateway.get_provider_health().items()},
        "token_ledger": gateway.get_token_accounting(),
    }


@router.get("/hardware/fleet/summary")
async def hardware_fleet_summary() -> Dict[str, Any]:
    """Return synthetic/registered hardware fleet inventory and health summary."""
    from ..agents.registry import get_default_registry

    hw_agent = get_default_registry().get("hardware-engineering-agent")
    assert hw_agent is not None
    return await hw_agent.execute({"operation": "fleet_summary"})
