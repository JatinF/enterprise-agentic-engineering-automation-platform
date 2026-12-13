"""Shared engineering agent contract, capability descriptors, tool contracts, and observable execution."""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ToolContract(BaseModel):
    """Validated tool contract exposed by an engineering agent."""

    name: str
    description: str
    required_inputs: List[str] = Field(default_factory=list)
    optional_inputs: List[str] = Field(default_factory=list)
    side_effects: bool = False
    idempotent: bool = True


class AgentCapabilitySpec(BaseModel):
    """Capability descriptor, authorization requirements, and documented limitations."""

    agent_name: str
    display_name: str
    domain: str
    description: str
    supported_operations: List[str]
    tools: List[ToolContract] = Field(default_factory=list)
    required_roles: List[str] = Field(default_factory=lambda: ["engineer"])
    requires_human_approval_for: List[str] = Field(default_factory=list)
    supports_llm_reasoning: bool = False
    default_timeout_seconds: float = 30.0
    limitations: List[str] = Field(default_factory=list)


class AgentExecutionInput(BaseModel):
    """Standardized typed input envelope for engineering agent invocations."""

    operation: str
    payload: Dict[str, Any] = Field(default_factory=dict)
    trace_id: str = Field(default_factory=lambda: f"trc_{uuid.uuid4().hex[:12]}")
    tenant_id: str = "default"
    actor: str = "system"
    actor_roles: List[str] = Field(default_factory=lambda: ["engineer"])
    timeout_seconds: Optional[float] = None
    use_llm_reasoning: bool = False


class AgentExecutionOutput(BaseModel):
    """Standardized typed output envelope for observable engineering agent runs."""

    agent_name: str
    operation: str
    status: Literal["completed", "failed", "timeout", "unauthorized", "insufficient_context"]
    trace_id: str
    tenant_id: str
    duration_ms: float
    result: Dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None
    llm_assisted: bool = False
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ManagedAgentAdapter:
    """Wraps any domain agent with typed envelopes, authorization, timeout, tracing, and optional LLM reasoning."""

    def __init__(
        self,
        agent: Any,
        spec: AgentCapabilitySpec,
        gateway: Optional[Any] = None,
    ) -> None:
        self.agent = agent
        self.spec = spec
        self.name = spec.agent_name
        self.gateway = gateway
        self.execution_history: List[AgentExecutionOutput] = []

    def check_authorization(self, actor_roles: List[str]) -> bool:
        if not self.spec.required_roles:
            return True
        if "admin" in actor_roles:
            return True
        return bool(set(actor_roles) & set(self.spec.required_roles))

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Backward-compatible execute() that injects trace_id & structured error handling."""
        trace_id = context.get("trace_id") or f"trc_{uuid.uuid4().hex[:12]}"
        timeout = float(context.get("timeout_seconds") or self.spec.default_timeout_seconds)
        actor_roles = context.get("actor_roles") or ["engineer"]

        if not self.check_authorization(actor_roles):
            return {
                "status": "unauthorized",
                "agent": self.name,
                "trace_id": trace_id,
                "error": f"Actor roles {actor_roles} lack required roles {self.spec.required_roles}",
            }

        t0 = time.perf_counter()
        try:
            raw = await asyncio.wait_for(self.agent.execute(context), timeout=timeout)
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            enriched = dict(raw) if isinstance(raw, dict) else {"value": raw}
            enriched.setdefault("status", "completed")
            enriched["agent"] = self.name
            enriched["trace_id"] = trace_id
            enriched["duration_ms"] = duration_ms

            if context.get("use_llm_reasoning") and self.spec.supports_llm_reasoning and self.gateway is not None:
                from ..llm.models import LLMMessage, LLMRequest

                llm_req = LLMRequest(
                    messages=[
                        LLMMessage(
                            role="system",
                            content=(
                                f"You are {self.spec.display_name}. Summarize and explain the deterministic "
                                "engineering findings strictly without fabricating any measurements."
                            ),
                        ),
                        LLMMessage(role="user", content=str(enriched)[:2000]),
                    ],
                    trace_id=trace_id,
                    tenant_id=context.get("tenant_id", "default"),
                )
                llm_resp = await self.gateway.generate(llm_req)
                enriched["llm_reasoning"] = {
                    "summary": llm_resp.content,
                    "model_id": llm_resp.model_id,
                    "execution_mode": llm_resp.execution_mode,
                    "request_id": llm_resp.request_id,
                }

            self.execution_history.append(
                AgentExecutionOutput(
                    agent_name=self.name,
                    operation=str(context.get("operation", "default")),
                    status=enriched["status"]
                    if enriched["status"] in ("completed", "failed", "timeout", "unauthorized", "insufficient_context")
                    else "completed",
                    trace_id=trace_id,
                    tenant_id=context.get("tenant_id", "default"),
                    duration_ms=duration_ms,
                    result=enriched,
                    llm_assisted="llm_reasoning" in enriched,
                )
            )
            return enriched
        except asyncio.TimeoutError:
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            out = AgentExecutionOutput(
                agent_name=self.name,
                operation=str(context.get("operation", "default")),
                status="timeout",
                trace_id=trace_id,
                tenant_id=context.get("tenant_id", "default"),
                duration_ms=duration_ms,
                error=f"Agent {self.name} exceeded timeout of {timeout}s",
            )
            self.execution_history.append(out)
            return {
                "status": "timeout",
                "agent": self.name,
                "trace_id": trace_id,
                "duration_ms": duration_ms,
                "error": out.error,
            }
        except Exception as exc:
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            out = AgentExecutionOutput(
                agent_name=self.name,
                operation=str(context.get("operation", "default")),
                status="failed",
                trace_id=trace_id,
                tenant_id=context.get("tenant_id", "default"),
                duration_ms=duration_ms,
                error=str(exc),
            )
            self.execution_history.append(out)
            raise

    async def invoke(self, inp: AgentExecutionInput) -> AgentExecutionOutput:
        """Typed invocation entrypoint returning AgentExecutionOutput."""
        ctx = {
            **inp.payload,
            "operation": inp.operation,
            "trace_id": inp.trace_id,
            "tenant_id": inp.tenant_id,
            "actor": inp.actor,
            "actor_roles": inp.actor_roles,
            "timeout_seconds": inp.timeout_seconds or self.spec.default_timeout_seconds,
            "use_llm_reasoning": inp.use_llm_reasoning,
        }
        try:
            res = await self.execute(ctx)
            return AgentExecutionOutput(
                agent_name=self.name,
                operation=inp.operation,
                status=res.get("status", "completed")
                if res.get("status") in ("completed", "failed", "timeout", "unauthorized", "insufficient_context")
                else "completed",
                trace_id=inp.trace_id,
                tenant_id=inp.tenant_id,
                duration_ms=float(res.get("duration_ms", 0.0)),
                result=res,
                error=res.get("error"),
                llm_assisted="llm_reasoning" in res,
            )
        except Exception as exc:
            return AgentExecutionOutput(
                agent_name=self.name,
                operation=inp.operation,
                status="failed",
                trace_id=inp.trace_id,
                tenant_id=inp.tenant_id,
                duration_ms=0.0,
                error=str(exc),
            )
