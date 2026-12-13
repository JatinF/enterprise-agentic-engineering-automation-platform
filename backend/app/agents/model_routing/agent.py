"""Model Routing Agent: pick the cheapest model that meets complexity, latency and capability needs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class ModelProfile:
    name: str
    tier: int                  # 1 = small/fast, 3 = frontier reasoning
    cost_per_1k_tokens: float  # blended USD, illustrative
    p50_latency_ms: int
    max_context: int
    supports_tools: bool = True
    local: bool = False


DEFAULT_MODELS = [
    ModelProfile("local-small", 1, 0.0, 250, 8_000, supports_tools=False, local=True),
    ModelProfile("fast-hosted", 1, 0.001, 400, 200_000),
    ModelProfile("balanced-hosted", 2, 0.006, 900, 200_000),
    ModelProfile("frontier-reasoning", 3, 0.03, 2500, 1_000_000),
]

COMPLEX_HINTS = ("root cause", "why", "design", "trade-off", "timing closure", "architecture", "multi-step", "plan")


def estimate_complexity(task: str, tool_count: int = 0) -> int:
    t = task.lower()
    score = 1
    if len(t.split()) > 60 or any(h in t for h in COMPLEX_HINTS):
        score = 2
    if tool_count >= 3 or sum(h in t for h in COMPLEX_HINTS) >= 2:
        score = 3
    return score


class ModelRoutingAgent:
    name = "model-routing-agent"

    def __init__(self, models: Optional[List[ModelProfile]] = None):
        self.models = models or DEFAULT_MODELS

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        return {"status": "completed", **self.route(
            context["task"], tool_count=context.get("tool_count", 0),
            max_latency_ms=context.get("max_latency_ms"), context_tokens=context.get("context_tokens", 0),
            requires_tools=context.get("requires_tools", False), data_must_stay_local=context.get("local_only", False))}

    def route(self, task: str, tool_count: int = 0, max_latency_ms: Optional[int] = None, context_tokens: int = 0,
              requires_tools: bool = False, data_must_stay_local: bool = False) -> Dict[str, Any]:
        complexity = estimate_complexity(task, tool_count)
        eligible = [m for m in self.models
                    if m.max_context >= context_tokens
                    and (not requires_tools or m.supports_tools)
                    and (not data_must_stay_local or m.local)
                    and (max_latency_ms is None or m.p50_latency_ms <= max_latency_ms)]
        if not eligible:
            return {"model": None, "complexity": complexity, "reason": "no model satisfies the constraints"}
        capable = [m for m in eligible if m.tier >= complexity]
        # Prefer the cheapest capable model; otherwise degrade to the strongest eligible one.
        choice = min(capable, key=lambda m: (m.cost_per_1k_tokens, m.p50_latency_ms)) if capable \
            else max(eligible, key=lambda m: m.tier)
        fallbacks = [m.name for m in sorted(eligible, key=lambda m: (-m.tier, m.cost_per_1k_tokens)) if m != choice]
        return {"model": choice.name, "complexity": complexity, "degraded": not capable, "fallbacks": fallbacks,
                "reason": f"complexity tier {complexity}; cheapest eligible model at tier >= {complexity}"}
