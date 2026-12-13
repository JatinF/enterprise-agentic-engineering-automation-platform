"""Supervisor Engineering Agent wrapper exposing task decomposition and capability routing."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from ...llm.gateway import ModelGateway, get_default_gateway
from ...llm.models import LLMMessage, LLMRequest


DOMAIN_ROUTING_KEYWORDS: Dict[str, List[str]] = {
    "hardware-engineering-agent": ["hardware", "server", "gpu", "cpu", "nic", "switch", "storage", "fan", "thermal", "ecc", "firmware", "driver", "telemetry", "fleet"],
    "semiconductor-eda-agent": ["eda", "timing", "rtl", "verilog", "systemverilog", "synthesis", "slack", "hold", "setup"],
    "software-engineering-agent": ["software", "repository", "code", "dependency", "refactor", "ast", "module"],
    "cicd-agent": ["ci/cd", "cicd", "pipeline", "build", "pytest", "stage", "workflow failure"],
    "infrastructure-agent": ["kubernetes", "k8s", "pod", "node", "cluster", "helm", "oomkilled", "capacity"],
    "knowledge-agent": ["runbook", "document", "rag", "search", "knowledge", "citation", "guide"],
    "incident-agent": ["incident", "outage", "triage", "correlate", "root cause", "sev1", "sev2"],
    "compliance-agent": ["compliance", "policy", "audit", "soc2", "root container", "secret"],
    "change-management-agent": ["change", "cr", "blast radius", "migration", "upgrade", "approval"],
    "evaluation-agent": ["evaluate", "groundedness", "recall", "mrr", "benchmark", "quality"],
    "model-routing-agent": ["model routing", "route model", "cost", "latency", "llm"],
}


class SupervisorDomainAgent:
    """Agent #1: decomposes multi-domain engineering tasks and selects target specialists."""

    name = "supervisor-agent"

    def __init__(self, gateway: Optional[ModelGateway] = None) -> None:
        self.gateway = gateway or get_default_gateway()

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        op = context.get("operation", "decompose")
        task = context.get("task", "")
        if op == "decompose":
            return await self.decompose(
                task=task,
                use_llm=bool(context.get("use_llm_planning", False)),
                trace_id=context.get("trace_id"),
            )
        raise ValueError(f"Unknown operation: {op}")

    async def decompose(
        self,
        task: str,
        use_llm: bool = False,
        trace_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        lower = task.lower()
        selected: List[str] = []
        matched_signals: Dict[str, List[str]] = {}
        for agent_name, keywords in DOMAIN_ROUTING_KEYWORDS.items():
            hits = [kw for kw in keywords if kw in lower]
            if hits:
                selected.append(agent_name)
                matched_signals[agent_name] = hits

        if not selected:
            selected = ["knowledge-agent"]

        rationale = f"Matched domain signals: {matched_signals}" if matched_signals else "Defaulted to knowledge-agent"
        llm_plan: Optional[Dict[str, Any]] = None

        if use_llm:
            rendered, prompt_ver = self.gateway.prompts.render("supervisor.decompose", {"task": task})
            resp = await self.gateway.generate(
                LLMRequest(
                    messages=[LLMMessage(role="user", content=rendered)],
                    response_schema={
                        "type": "object",
                        "properties": {
                            "agents": {"type": "array"},
                            "parallel": {"type": "boolean"},
                            "rationale": {"type": "string"},
                        },
                    },
                    prompt_name=prompt_ver.name,
                    prompt_version=prompt_ver.version,
                    trace_id=trace_id,
                )
            )
            llm_plan = {
                "model_id": resp.model_id,
                "execution_mode": resp.execution_mode,
                "structured_output": resp.structured_output,
                "prompt_version": prompt_ver.version,
            }

        return {
            "status": "completed",
            "task": task,
            "selected_agents": selected,
            "parallel": len(selected) > 1,
            "rationale": rationale,
            "llm_plan": llm_plan,
        }
