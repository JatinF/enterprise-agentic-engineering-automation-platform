"""Typed schemas for the unified LLM provider gateway."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Type

from pydantic import BaseModel, Field

ExecutionMode = Literal["offline_deterministic", "live_hosted", "live_local"]


class LLMMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    name: Optional[str] = None
    tool_call_id: Optional[str] = None


class ToolDefinition(BaseModel):
    name: str
    description: str
    parameters: Dict[str, Any] = Field(default_factory=dict)


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)


class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cached_tokens: int = 0
    estimated_cost_usd: float = 0.0


class ModelCapability(BaseModel):
    model_id: str
    provider: Literal["offline", "openai", "anthropic", "gemini", "ollama", "vllm"]
    api_model: str
    tier: int = Field(..., ge=1, le=3)
    input_cost_per_1k_usd: float = 0.0
    output_cost_per_1k_usd: float = 0.0
    p50_latency_ms: int = 200
    max_context_tokens: int = 8192
    supports_tools: bool = True
    supports_structured_output: bool = True
    supports_streaming: bool = True
    supports_prompt_caching: bool = False
    local: bool = False
    data_residency: List[str] = Field(default_factory=lambda: ["global"])


class LLMRequest(BaseModel):
    messages: List[LLMMessage]
    tools: List[ToolDefinition] = Field(default_factory=list)
    response_schema: Optional[Dict[str, Any]] = None
    temperature: float = Field(0.0, ge=0.0, le=2.0)
    max_tokens: int = Field(1024, ge=1, le=32768)
    preferred_model: Optional[str] = None
    max_latency_ms: Optional[int] = None
    max_cost_usd: Optional[float] = None
    data_residency: Optional[str] = None
    local_only: bool = False
    requires_tools: bool = False
    enable_prompt_cache: bool = False
    prompt_name: Optional[str] = None
    prompt_version: Optional[str] = None
    trace_id: Optional[str] = None
    tenant_id: str = "default"
    timeout_seconds: Optional[float] = None


class LLMResponse(BaseModel):
    request_id: str
    trace_id: str
    provider: str
    model_id: str
    api_model: str
    execution_mode: ExecutionMode
    content: str
    structured_output: Optional[Dict[str, Any]] = None
    tool_calls: List[ToolCall] = Field(default_factory=list)
    usage: TokenUsage = Field(default_factory=TokenUsage)
    latency_ms: float = 0.0
    fallback_used: bool = False
    attempted_models: List[str] = Field(default_factory=list)
    prompt_version: Optional[str] = None
    cache_hit: bool = False
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class StreamChunk(BaseModel):
    request_id: str
    trace_id: str
    provider: str
    model_id: str
    execution_mode: ExecutionMode
    delta: str
    done: bool = False
    usage: Optional[TokenUsage] = None


class ProviderHealth(BaseModel):
    provider: str
    available: bool
    execution_mode: ExecutionMode
    consecutive_failures: int = 0
    total_requests: int = 0
    total_failures: int = 0
    avg_latency_ms: float = 0.0
    last_error: Optional[str] = None
    last_checked_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class PromptVersion(BaseModel):
    name: str
    version: str
    template: str
    sha256: str
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    metadata: Dict[str, Any] = Field(default_factory=dict)


def estimate_tokens(text: str) -> int:
    """Fast deterministic token approximation (~4 chars per token)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)
