"""Unified Model Gateway with routing, fallback, retries, context management and token accounting."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Dict, List, Optional

from ..config import settings
from .models import (
    LLMMessage,
    LLMRequest,
    LLMResponse,
    ModelCapability,
    ProviderHealth,
    StreamChunk,
    estimate_tokens,
)
from .prompts import PromptRegistry
from .providers import (
    AnthropicProvider,
    GeminiProvider,
    LLMProvider,
    OfflineDeterministicProvider,
    OllamaProvider,
    OpenAIProvider,
    ProviderError,
    VLLMProvider,
)

DEFAULT_MODEL_CATALOG: List[ModelCapability] = [
    ModelCapability(
        model_id="offline-deterministic",
        provider="offline",
        api_model="offline-deterministic-v1",
        tier=2,
        input_cost_per_1k_usd=0.0,
        output_cost_per_1k_usd=0.0,
        p50_latency_ms=5,
        max_context_tokens=128_000,
        supports_tools=True,
        supports_structured_output=True,
        supports_streaming=True,
        supports_prompt_caching=True,
        local=True,
        data_residency=["local", "us", "eu", "global"],
    ),
    ModelCapability(
        model_id="ollama-qwen2.5",
        provider="ollama",
        api_model="qwen2.5:7b-instruct",
        tier=1,
        input_cost_per_1k_usd=0.0,
        output_cost_per_1k_usd=0.0,
        p50_latency_ms=250,
        max_context_tokens=32_768,
        supports_tools=True,
        supports_structured_output=True,
        supports_streaming=True,
        local=True,
        data_residency=["local", "us", "eu"],
    ),
    ModelCapability(
        model_id="vllm-qwen2.5",
        provider="vllm",
        api_model="Qwen/Qwen2.5-7B-Instruct",
        tier=2,
        input_cost_per_1k_usd=0.0,
        output_cost_per_1k_usd=0.0,
        p50_latency_ms=180,
        max_context_tokens=32_768,
        supports_tools=True,
        supports_structured_output=True,
        supports_streaming=True,
        local=True,
        data_residency=["local", "us", "eu"],
    ),
    ModelCapability(
        model_id="gemini-2.5-flash",
        provider="gemini",
        api_model="gemini-2.5-flash",
        tier=1,
        input_cost_per_1k_usd=0.00015,
        output_cost_per_1k_usd=0.0006,
        p50_latency_ms=350,
        max_context_tokens=1_000_000,
        supports_tools=True,
        supports_structured_output=True,
        supports_streaming=True,
        local=False,
        data_residency=["us", "eu", "global"],
    ),
    ModelCapability(
        model_id="openai-gpt-4o-mini",
        provider="openai",
        api_model="gpt-4o-mini",
        tier=1,
        input_cost_per_1k_usd=0.00015,
        output_cost_per_1k_usd=0.0006,
        p50_latency_ms=420,
        max_context_tokens=128_000,
        supports_tools=True,
        supports_structured_output=True,
        supports_streaming=True,
        supports_prompt_caching=True,
        local=False,
        data_residency=["us", "global"],
    ),
    ModelCapability(
        model_id="anthropic-claude-sonnet",
        provider="anthropic",
        api_model="claude-3-5-sonnet-20241022",
        tier=3,
        input_cost_per_1k_usd=0.003,
        output_cost_per_1k_usd=0.015,
        p50_latency_ms=950,
        max_context_tokens=200_000,
        supports_tools=True,
        supports_structured_output=True,
        supports_streaming=True,
        supports_prompt_caching=True,
        local=False,
        data_residency=["us", "eu", "global"],
    ),
    ModelCapability(
        model_id="openai-gpt-4o",
        provider="openai",
        api_model="gpt-4o",
        tier=3,
        input_cost_per_1k_usd=0.0025,
        output_cost_per_1k_usd=0.01,
        p50_latency_ms=1100,
        max_context_tokens=128_000,
        supports_tools=True,
        supports_structured_output=True,
        supports_streaming=True,
        supports_prompt_caching=True,
        local=False,
        data_residency=["us", "global"],
    ),
]


class ModelGateway:
    """Unified gateway routing requests across configured LLM providers with fallback & accounting."""

    def __init__(
        self,
        llm_mode: Optional[str] = None,
        providers: Optional[Dict[str, LLMProvider]] = None,
        catalog: Optional[List[ModelCapability]] = None,
        max_retries: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
        prompt_registry: Optional[PromptRegistry] = None,
    ) -> None:
        self.llm_mode = llm_mode or settings.llm_mode
        self.max_retries = settings.llm_max_retries if max_retries is None else max_retries
        self.timeout_seconds = settings.llm_timeout_seconds if timeout_seconds is None else timeout_seconds
        self.prompts = prompt_registry or PromptRegistry()
        self.catalog: Dict[str, ModelCapability] = {
            m.model_id: m for m in (catalog or DEFAULT_MODEL_CATALOG)
        }
        self.providers: Dict[str, LLMProvider] = providers or {
            "offline": OfflineDeterministicProvider(),
            "openai": OpenAIProvider(api_key=settings.openai_api_key),
            "anthropic": AnthropicProvider(api_key=settings.anthropic_api_key),
            "gemini": GeminiProvider(api_key=settings.gemini_api_key),
            "ollama": OllamaProvider(base_url=settings.openai_compatible_base_url),
            "vllm": VLLMProvider(),
        }
        self._health: Dict[str, ProviderHealth] = {
            name: ProviderHealth(
                provider=name,
                available=prov.is_configured(),
                execution_mode=prov.execution_mode,
            )
            for name, prov in self.providers.items()
        }
        self._token_ledger: Dict[str, Dict[str, Any]] = {}
        self._request_traces: List[Dict[str, Any]] = []

    def list_models(self) -> List[ModelCapability]:
        return list(self.catalog.values())

    def get_provider_health(self) -> Dict[str, ProviderHealth]:
        return dict(self._health)

    def get_token_accounting(self) -> Dict[str, Any]:
        return {
            "by_tenant": dict(self._token_ledger),
            "total_requests": sum(t["requests"] for t in self._token_ledger.values()),
            "total_tokens": sum(t["total_tokens"] for t in self._token_ledger.values()),
            "total_estimated_cost_usd": round(
                sum(t["estimated_cost_usd"] for t in self._token_ledger.values()), 6
            ),
        }

    def get_recent_traces(self, limit: int = 50) -> List[Dict[str, Any]]:
        return self._request_traces[-limit:]

    def select_candidates(self, request: LLMRequest) -> List[ModelCapability]:
        """Select ordered model candidates honoring mode, residency, latency, cost, and tool needs."""
        prompt_tokens = sum(estimate_tokens(m.content) for m in request.messages)

        candidates: List[ModelCapability] = []
        for cap in self.catalog.values():
            prov = self.providers.get(cap.provider)
            if prov is None:
                continue
            if self.llm_mode == "offline" and cap.provider != "offline":
                continue
            if self.llm_mode == "live" and cap.provider == "offline":
                continue
            if not prov.is_configured():
                continue
            if request.local_only and not cap.local:
                continue
            if request.data_residency and request.data_residency not in cap.data_residency:
                continue
            if request.requires_tools and not cap.supports_tools:
                continue
            if request.max_latency_ms is not None and cap.p50_latency_ms > request.max_latency_ms:
                continue
            if request.max_cost_usd is not None:
                est_cost = (prompt_tokens / 1000.0) * cap.input_cost_per_1k_usd + (
                    request.max_tokens / 1000.0
                ) * cap.output_cost_per_1k_usd
                if est_cost > request.max_cost_usd:
                    continue
            candidates.append(cap)

        # Sort by cost, then latency, then tier descending
        candidates.sort(key=lambda c: (c.input_cost_per_1k_usd + c.output_cost_per_1k_usd, c.p50_latency_ms, -c.tier))

        if request.preferred_model and request.preferred_model in self.catalog:
            pref = self.catalog[request.preferred_model]
            candidates = [pref] + [c for c in candidates if c.model_id != pref.model_id]

        return candidates

    def compact_messages(self, messages: List[LLMMessage], max_context_tokens: int, reserve_tokens: int) -> List[LLMMessage]:
        """Keep system messages and most recent turns within the model's context budget."""
        budget = max(256, max_context_tokens - reserve_tokens)
        total = sum(estimate_tokens(m.content) for m in messages)
        if total <= budget:
            return messages

        system_msgs = [m for m in messages if m.role == "system"]
        other_msgs = [m for m in messages if m.role != "system"]
        kept: List[LLMMessage] = []
        used = sum(estimate_tokens(m.content) for m in system_msgs)
        for msg in reversed(other_msgs):
            tok = estimate_tokens(msg.content)
            if used + tok <= budget:
                kept.append(msg)
                used += tok
            else:
                remaining_chars = max(64, (budget - used) * 4)
                kept.append(
                    LLMMessage(
                        role=msg.role,
                        content=msg.content[:remaining_chars] + "...[compacted]",
                        name=msg.name,
                        tool_call_id=msg.tool_call_id,
                    )
                )
                break
        kept.reverse()
        return system_msgs + kept

    async def generate(self, request: LLMRequest) -> LLMResponse:
        request_id = f"req_{uuid.uuid4().hex[:12]}"
        trace_id = request.trace_id or f"trc_{uuid.uuid4().hex[:12]}"
        candidates = self.select_candidates(request)
        if not candidates:
            raise ProviderError(
                "gateway",
                f"No eligible models for mode={self.llm_mode}, residency={request.data_residency}, local_only={request.local_only}",
                retryable=False,
            )

        attempted: List[str] = []
        last_error: Optional[Exception] = None
        timeout = request.timeout_seconds or self.timeout_seconds

        for idx, cap in enumerate(candidates):
            prov = self.providers[cap.provider]
            attempted.append(cap.model_id)
            compacted_req = request.model_copy(
                update={
                    "messages": self.compact_messages(
                        request.messages, cap.max_context_tokens, request.max_tokens
                    )
                }
            )
            for attempt in range(self.max_retries + 1):
                try:
                    resp = await asyncio.wait_for(
                        prov.generate(compacted_req, cap, request_id, trace_id, timeout),
                        timeout=timeout + 1.0,
                    )
                    resp.fallback_used = idx > 0
                    resp.attempted_models = list(attempted)
                    resp.prompt_version = request.prompt_version
                    self._record_success(cap.provider, request.tenant_id, resp)
                    return resp
                except Exception as exc:
                    last_error = exc
                    self._record_failure(cap.provider, str(exc))
                    retryable = getattr(exc, "retryable", True)
                    if not retryable or attempt >= self.max_retries:
                        break
                    await asyncio.sleep(min(0.05 * (attempt + 1), 0.25))

        raise ProviderError(
            "gateway",
            f"All candidate models failed ({attempted}): {last_error}",
            retryable=False,
        )

    async def stream(self, request: LLMRequest) -> AsyncIterator[StreamChunk]:
        request_id = f"req_{uuid.uuid4().hex[:12]}"
        trace_id = request.trace_id or f"trc_{uuid.uuid4().hex[:12]}"
        candidates = self.select_candidates(request)
        if not candidates:
            raise ProviderError("gateway", "No eligible models for streaming", retryable=False)
        cap = candidates[0]
        prov = self.providers[cap.provider]
        timeout = request.timeout_seconds or self.timeout_seconds
        async for chunk in prov.stream(request, cap, request_id, trace_id, timeout):
            yield chunk

    def _record_success(self, provider: str, tenant_id: str, resp: LLMResponse) -> None:
        health = self._health[provider]
        health.available = True
        health.consecutive_failures = 0
        health.total_requests += 1
        n = health.total_requests
        health.avg_latency_ms = round(((health.avg_latency_ms * (n - 1)) + resp.latency_ms) / n, 2)
        health.last_checked_at = datetime.now(timezone.utc).isoformat()

        ledger = self._token_ledger.setdefault(
            tenant_id,
            {"requests": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "estimated_cost_usd": 0.0},
        )
        ledger["requests"] += 1
        ledger["prompt_tokens"] += resp.usage.prompt_tokens
        ledger["completion_tokens"] += resp.usage.completion_tokens
        ledger["total_tokens"] += resp.usage.total_tokens
        ledger["estimated_cost_usd"] = round(ledger["estimated_cost_usd"] + resp.usage.estimated_cost_usd, 6)

        self._request_traces.append(
            {
                "request_id": resp.request_id,
                "trace_id": resp.trace_id,
                "tenant_id": tenant_id,
                "provider": resp.provider,
                "model_id": resp.model_id,
                "execution_mode": resp.execution_mode,
                "latency_ms": resp.latency_ms,
                "total_tokens": resp.usage.total_tokens,
                "fallback_used": resp.fallback_used,
            }
        )

    def _record_failure(self, provider: str, error: str) -> None:
        health = self._health[provider]
        health.consecutive_failures += 1
        health.total_requests += 1
        health.total_failures += 1
        health.last_error = error[:250]
        health.last_checked_at = datetime.now(timezone.utc).isoformat()
        if health.consecutive_failures >= 3:
            health.available = False


_DEFAULT_GATEWAY: Optional[ModelGateway] = None


def get_default_gateway() -> ModelGateway:
    global _DEFAULT_GATEWAY
    if _DEFAULT_GATEWAY is None:
        _DEFAULT_GATEWAY = ModelGateway()
    return _DEFAULT_GATEWAY


def reset_default_gateway() -> None:
    global _DEFAULT_GATEWAY
    _DEFAULT_GATEWAY = None
