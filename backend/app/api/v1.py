"""API v1 routes with durable DB workflow ownership, fail-closed tenant isolation, mandatory server approval policies & Enterprise RAG."""

from __future__ import annotations

import json
import uuid
from typing import Any, AsyncIterator, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from ..config import Settings, get_settings, settings
from ..db import DuplicateExecutionError, get_repository
from ..security import (
    Principal,
    create_jwt_token,
    detect_prompt_injection,
    get_audit_logger,
    get_current_principal,
    get_revocation_store,
    require_roles,
)

router = APIRouter(prefix="/api/v1", tags=["v1"])

# Server-enforced mandatory human approval workflows (cannot be bypassed by client require_approval=False)
MANDATORY_APPROVAL_WORKFLOWS = frozenset(
    {"change_approval", "production_deploy", "firmware_upgrade", "node_drain"}
)


def _assert_workflow_access_fail_closed(execution_id: str, principal: Principal) -> Dict[str, Any]:
    """Fail-closed durable ownership verification: unknown execution_id -> 404, wrong tenant -> 403."""
    meta = get_repository().get_workflow(execution_id)
    if meta is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workflow execution not found: {execution_id}",
        )
    if "admin" not in principal.effective_roles() and meta["tenant_id"] != principal.tenant_id:
        get_audit_logger().record(
            actor=principal.subject,
            action="workflow.access_denied",
            resource=execution_id,
            outcome="denied",
            tenant_id=principal.tenant_id,
            details={"target_tenant": meta["tenant_id"]},
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-tenant workflow access is forbidden",
        )
    return meta


class WorkflowExecuteRequest(BaseModel):
    workflow: str = Field(..., min_length=1, description="Workflow identifier or name")
    task: str = Field(..., min_length=1, description="Engineering task description")
    context: Dict[str, Any] = Field(default_factory=dict)
    orchestrator: Optional[str] = Field(None, description="langgraph or crewai")
    execution_id: Optional[str] = Field(None, description="Optional client-provided unique execution ID")
    require_approval: bool = False


class WorkflowResumeRequest(BaseModel):
    approved: bool = True
    comment: Optional[str] = None
    orchestrator: Optional[str] = None


class KnowledgeIngestRequest(BaseModel):
    source: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1)
    format: str = Field("text", pattern="^(text|markdown|html|json|log)$")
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


class TokenIssueRequest(BaseModel):
    ttl_seconds: int = Field(3600, ge=60, le=86400)


@router.get("/health", include_in_schema=False)
async def api_health() -> Dict[str, Any]:
    return {
        "status": "healthy",
        "service": "siliconforge-ai",
        "environment": settings.environment,
    }


@router.get("/ready", include_in_schema=False)
async def api_ready():
    """Consistent readiness probe delegating to root evaluate_readiness() with HTTP 503 on failure."""
    from ..main import evaluate_readiness

    report = evaluate_readiness()
    code = 200 if report["status"] == "ready" else 503
    return JSONResponse(status_code=code, content=report)


@router.post("/auth/token")
async def issue_token(
    req: TokenIssueRequest,
    principal: Principal = Depends(get_current_principal),
    cfg: Settings = Depends(get_settings),
) -> Dict[str, Any]:
    token = create_jwt_token(
        subject=principal.subject,
        role=principal.role,
        tenant_id=principal.tenant_id,
        secret_key=cfg.secret_key,
        audience=cfg.jwt_audience,
        ttl_seconds=req.ttl_seconds,
    )
    get_audit_logger().record(
        actor=principal.subject,
        action="auth.issue_token",
        resource="jwt",
        tenant_id=principal.tenant_id,
        details={"role": principal.role, "ttl_seconds": req.ttl_seconds},
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "subject": principal.subject,
        "role": principal.role,
        "tenant_id": principal.tenant_id,
    }


@router.post("/auth/revoke")
async def revoke_current_token(
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    if not principal.jti:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Active bearer JWT required to revoke")
    get_revocation_store().revoke(principal.jti)
    get_audit_logger().record(
        actor=principal.subject,
        action="auth.revoke_token",
        resource=principal.jti,
        tenant_id=principal.tenant_id,
    )
    return {"revoked": True, "jti": principal.jti}


@router.get("/audit")
async def list_audit_entries(
    limit: int = Query(50, ge=1, le=500),
    tenant_id: Optional[str] = Query(None),
    principal: Principal = Depends(require_roles("engineer", "approver", "auditor", "admin")),
) -> Dict[str, Any]:
    effective_tenant = tenant_id if "admin" in principal.effective_roles() else principal.tenant_id
    entries = get_audit_logger().list_entries(tenant_id=effective_tenant, limit=limit)
    return {"count": len(entries), "entries": [e.model_dump() for e in entries]}


@router.get("/audit/verify")
async def verify_audit_chain(
    principal: Principal = Depends(require_roles("auditor", "admin", "engineer")),
) -> Dict[str, Any]:
    valid, error = get_audit_logger().verify_chain()
    return {"valid": valid, "error": error, "verified_by": principal.subject}


@router.get("/orchestration/capabilities")
async def get_orchestration_capabilities() -> Dict[str, Any]:
    from ..orchestration import get_orchestrator_capabilities

    return {
        "default_orchestrator": settings.orchestrator,
        "frameworks": get_orchestrator_capabilities(),
    }


@router.get("/workflows")
async def list_workflows(
    limit: int = Query(50, ge=1, le=200),
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    """List durable workflow execution history scoped to caller's tenant."""
    tenant_scope = None if "admin" in principal.effective_roles() else principal.tenant_id
    items = get_repository().list_workflows(tenant_id=tenant_scope, limit=limit)
    return {"count": len(items), "workflows": items}


@router.post("/workflows/execute")
async def execute_workflow(
    req: WorkflowExecuteRequest,
    principal: Principal = Depends(require_roles("engineer", "operator", "admin")),
) -> Dict[str, Any]:
    """Execute workflow with pre-execution durable ownership registration & server-enforced approval policy."""
    from ..orchestration import get_shared_orchestrator

    inj = detect_prompt_injection(req.task)
    if inj["detected"]:
        get_audit_logger().record(
            actor=principal.subject,
            action="security.prompt_injection_blocked",
            resource=req.workflow,
            outcome="denied",
            tenant_id=principal.tenant_id,
            details={"patterns": inj["patterns"]},
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Prompt injection pattern detected: {inj['patterns']}",
        )

    framework = req.orchestrator or settings.orchestrator
    execution_id = req.execution_id or f"exec_{uuid.uuid4().hex[:12]}"
    thread_id = f"{principal.tenant_id}:{execution_id}"

    # Server-side mandatory approval policy cannot be bypassed by client require_approval=False
    effective_approval = req.require_approval or (req.workflow in MANDATORY_APPROVAL_WORKFLOWS)

    # Register durable ownership BEFORE execution begins (rejects duplicate execution_id reuse)
    try:
        get_repository().register_workflow(
            execution_id=execution_id,
            thread_id=thread_id,
            workflow=req.workflow,
            framework=framework,
            tenant_id=principal.tenant_id,
            owner=principal.subject,
            status="running",
            payload={"task": req.task, "require_approval": effective_approval},
        )
    except DuplicateExecutionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    orch = get_shared_orchestrator(framework)
    ctx = {
        **req.context,
        "execution_id": execution_id,
        "task": req.task,
        "tenant_id": principal.tenant_id,
        "require_human_approval": effective_approval,
        "actor": principal.subject,
        "actor_roles": principal.effective_roles(),
    }
    try:
        res = await orch.execute(req.workflow, ctx)
        get_repository().update_workflow_status(execution_id, str(res.get("status", "completed")), payload=res)
        get_audit_logger().record(
            actor=principal.subject,
            action="workflow.execute",
            resource=execution_id,
            outcome="success" if res.get("status") != "failed" else "failure",
            tenant_id=principal.tenant_id,
            details={"workflow": req.workflow, "status": res.get("status"), "framework": res.get("framework")},
        )
        return res
    except Exception as exc:
        get_repository().update_workflow_status(execution_id, "failed", payload={"error": str(exc)})
        get_audit_logger().record(
            actor=principal.subject,
            action="workflow.execute",
            resource=execution_id,
            outcome="failure",
            tenant_id=principal.tenant_id,
            details={"error": str(exc)},
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Workflow execution failed: {exc}",
        ) from exc


@router.post("/workflows/stream")
async def stream_workflow(
    req: WorkflowExecuteRequest,
    principal: Principal = Depends(require_roles("engineer", "operator", "admin")),
) -> StreamingResponse:
    """Stream live workflow execution over SSE with pre-registered durable ownership."""
    from ..orchestration import get_shared_orchestrator

    framework = req.orchestrator or settings.orchestrator
    execution_id = req.execution_id or f"exec_{uuid.uuid4().hex[:12]}"
    thread_id = f"{principal.tenant_id}:{execution_id}"
    effective_approval = req.require_approval or (req.workflow in MANDATORY_APPROVAL_WORKFLOWS)

    try:
        get_repository().register_workflow(
            execution_id=execution_id,
            thread_id=thread_id,
            workflow=req.workflow,
            framework=framework,
            tenant_id=principal.tenant_id,
            owner=principal.subject,
            status="running",
            payload={"task": req.task, "stream": True},
        )
    except DuplicateExecutionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    orch = get_shared_orchestrator(framework)
    ctx = {
        **req.context,
        "execution_id": execution_id,
        "task": req.task,
        "tenant_id": principal.tenant_id,
        "require_human_approval": effective_approval,
        "actor": principal.subject,
        "actor_roles": principal.effective_roles(),
    }

    async def _event_generator() -> AsyncIterator[str]:
        async for ev in orch.stream(req.workflow, ctx):
            yield f"data: {json.dumps(ev, default=str)}\n\n"
        get_repository().update_workflow_status(execution_id, "completed")

    return StreamingResponse(_event_generator(), media_type="text/event-stream")


@router.post("/workflows/{execution_id}/resume")
async def resume_workflow(
    execution_id: str,
    req: WorkflowResumeRequest,
    principal: Principal = Depends(require_roles("approver", "admin")),
) -> Dict[str, Any]:
    """Resume an interrupted workflow enforcing fail-closed ownership & requester/approver SoD."""
    from ..orchestration import get_shared_orchestrator

    meta = _assert_workflow_access_fail_closed(execution_id, principal)
    if principal.auth_method != "anonymous_dev" and meta["owner"] == principal.subject:
        get_audit_logger().record(
            actor=principal.subject,
            action="workflow.sod_violation",
            resource=execution_id,
            outcome="denied",
            tenant_id=principal.tenant_id,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Separation of duties violation: workflow requester cannot approve their own execution",
        )

    orch = get_shared_orchestrator(req.orchestrator or meta.get("framework") or settings.orchestrator)
    try:
        res = await orch.resume(
            execution_id,
            approval={
                "approved": req.approved,
                "approver": principal.subject,
                "tenant_id": meta["tenant_id"],
                "comment": req.comment,
            },
        )
        get_repository().record_approval(
            execution_id=execution_id,
            tenant_id=meta["tenant_id"],
            requester=meta["owner"],
            approver=principal.subject,
            decision="approved" if req.approved else "rejected",
            comment=req.comment,
        )
        get_repository().update_workflow_status(execution_id, str(res.get("status", "completed")), payload=res)
        get_audit_logger().record(
            actor=principal.subject,
            action="workflow.resume",
            resource=execution_id,
            outcome="success",
            tenant_id=principal.tenant_id,
            details={"approved": req.approved, "approver": principal.subject, "status": res.get("status")},
        )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except NotImplementedError as exc:
        raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=str(exc)) from exc


@router.post("/workflows/{execution_id}/cancel")
async def cancel_workflow(
    execution_id: str,
    orchestrator: Optional[str] = Query(None),
    principal: Principal = Depends(require_roles("engineer", "operator", "admin")),
) -> Dict[str, Any]:
    from ..orchestration import get_shared_orchestrator

    meta = _assert_workflow_access_fail_closed(execution_id, principal)
    orch = get_shared_orchestrator(orchestrator or meta.get("framework") or settings.orchestrator)
    cancelled = await orch.cancel(execution_id)
    if not cancelled:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution not active or not cancellable: {execution_id}",
        )
    get_repository().update_workflow_status(execution_id, "cancelled")
    get_audit_logger().record(
        actor=principal.subject,
        action="workflow.cancel",
        resource=execution_id,
        tenant_id=principal.tenant_id,
    )
    return {"execution_id": execution_id, "cancelled": True}


@router.get("/workflows/{execution_id}/status")
async def workflow_status(
    execution_id: str,
    orchestrator: Optional[str] = Query(None),
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    from ..orchestration import get_shared_orchestrator

    meta = _assert_workflow_access_fail_closed(execution_id, principal)
    orch = get_shared_orchestrator(orchestrator or meta.get("framework") or settings.orchestrator)
    try:
        return await orch.get_status(execution_id)
    except KeyError:
        return meta


@router.get("/agents")
async def list_agents() -> Dict[str, Any]:
    from ..agents.registry import get_default_registry

    registry = get_default_registry()
    return {
        "count": len(registry.list_agents()),
        "agents": [spec.model_dump() for spec in registry.list_capabilities()],
    }


@router.post("/agents/{agent_name}/execute")
async def execute_agent(
    agent_name: str,
    payload: Dict[str, Any],
    principal: Principal = Depends(require_roles("engineer", "operator", "admin")),
) -> Dict[str, Any]:
    from ..agents.registry import get_default_registry

    registry = get_default_registry()
    agent = registry.get(agent_name)
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown agent: {agent_name}",
        )
    try:
        res = await agent.execute(
            {
                **payload,
                "actor": principal.subject,
                "actor_roles": principal.effective_roles(),
                "tenant_id": principal.tenant_id,
            }
        )
        get_audit_logger().record(
            actor=principal.subject,
            action="agent.execute",
            resource=agent_name,
            outcome="success" if res.get("status") != "unauthorized" else "denied",
            tenant_id=principal.tenant_id,
            details={"operation": payload.get("operation", "default"), "status": res.get("status")},
        )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/knowledge/ingest")
async def ingest_knowledge(
    req: KnowledgeIngestRequest,
    principal: Principal = Depends(require_roles("engineer", "admin")),
) -> Dict[str, Any]:
    """Ingest tenant-scoped, versioned, deduplicated documentation via EnterpriseRAGManager."""
    from ..agents.registry import get_default_registry

    if len(req.text) > settings.max_ingest_chars:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Document exceeds max_ingest_chars ({settings.max_ingest_chars})",
        )
    inj = detect_prompt_injection(req.text)
    if inj["detected"]:
        get_audit_logger().record(
            actor=principal.subject,
            action="knowledge.injection_blocked",
            resource=req.source,
            outcome="denied",
            tenant_id=principal.tenant_id,
            details={"patterns": inj["patterns"]},
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Adversarial document rejected (prompt injection detected): {inj['patterns']}",
        )

    agent = get_default_registry().get("knowledge-agent")
    assert agent is not None
    scoped_meta = {**req.metadata, "tenant_id": principal.tenant_id, "ingested_by": principal.subject}
    res = await agent.execute(
        {
            "operation": "ingest",
            "source": req.source,
            "text": req.text,
            "format": req.format,
            "tenant_id": principal.tenant_id,
            "metadata": scoped_meta,
        }
    )
    get_repository().record_document_version(
        tenant_id=principal.tenant_id,
        source=req.source,
        version=int(res.get("version", 1)),
        content_sha256=str(res.get("content_sha256", "")),
        fmt=req.format,
        chunk_count=int(res.get("chunks", 0)),
    )
    get_audit_logger().record(
        actor=principal.subject,
        action="knowledge.ingest",
        resource=req.source,
        tenant_id=principal.tenant_id,
        details={"chunks": res.get("chunks", 0), "version": res.get("version", 1)},
    )
    return res


@router.delete("/knowledge/{source}")
async def delete_knowledge(
    source: str,
    principal: Principal = Depends(require_roles("engineer", "admin")),
) -> Dict[str, Any]:
    """Synchronized tenant-scoped deletion across lexical BM25 and vector indexes."""
    from ..agents.registry import get_default_registry

    agent = get_default_registry().get("knowledge-agent")
    assert agent is not None
    res = await agent.execute({"operation": "delete", "source": source, "tenant_id": principal.tenant_id})
    get_audit_logger().record(
        actor=principal.subject,
        action="knowledge.delete",
        resource=source,
        tenant_id=principal.tenant_id,
        details={"deleted": res.get("deleted", False), "removed_chunks": res.get("removed_chunks", 0)},
    )
    return res


@router.post("/knowledge/query")
async def query_knowledge(
    req: KnowledgeQueryRequest,
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    """Query EnterpriseRAGManager strictly scoped to the authenticated principal's tenant."""
    from ..agents.registry import get_default_registry

    agent = get_default_registry().get("knowledge-agent")
    assert agent is not None
    scoped_filter = {**(req.filter or {}), "tenant_id": principal.tenant_id}
    return await agent.execute(
        {
            "operation": "answer",
            "query": req.query,
            "top_k": req.top_k,
            "mode": req.mode,
            "tenant_id": principal.tenant_id,
            "filter": scoped_filter,
        }
    )


@router.post("/llm/generate")
async def llm_generate(
    req: LLMGenerateRequest,
    principal: Principal = Depends(require_roles("engineer", "operator", "admin")),
) -> Dict[str, Any]:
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
        tenant_id=principal.tenant_id,
    )
    response = await gateway.generate(request)
    return response.model_dump()


@router.get("/llm/models")
async def list_llm_models() -> Dict[str, Any]:
    from ..llm.gateway import get_default_gateway

    gateway = get_default_gateway()
    return {
        "llm_mode": settings.llm_mode,
        "models": [m.model_dump() for m in gateway.list_models()],
        "provider_health": {k: v.model_dump() for k, v in gateway.get_provider_health().items()},
        "token_ledger": gateway.get_token_accounting(),
    }


@router.get("/hardware/fleet/summary")
async def hardware_fleet_summary(
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    from ..agents.registry import get_default_registry

    hw_agent = get_default_registry().get("hardware-engineering-agent")
    assert hw_agent is not None
    return await hw_agent.execute({"operation": "fleet_summary", "tenant_id": principal.tenant_id})


@router.get("/hardware/inventory")
async def hardware_inventory(
    asset_class: Optional[str] = Query(None),
    rack: Optional[str] = Query(None),
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    from ..agents.registry import get_default_registry

    hw_agent = get_default_registry().get("hardware-engineering-agent")
    assert hw_agent is not None
    return await hw_agent.execute(
        {
            "operation": "query_inventory",
            "asset_class": asset_class,
            "rack": rack,
            "tenant_id": principal.tenant_id,
        }
    )


@router.get("/hardware/compatibility")
async def hardware_compatibility(
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    from ..agents.registry import get_default_registry

    hw_agent = get_default_registry().get("hardware-engineering-agent")
    assert hw_agent is not None
    fw = await hw_agent.execute({"operation": "check_firmware", "tenant_id": principal.tenant_id})
    drv = await hw_agent.execute({"operation": "check_drivers", "tenant_id": principal.tenant_id})
    return {"firmware": fw["report"], "drivers": drv["report"]}
