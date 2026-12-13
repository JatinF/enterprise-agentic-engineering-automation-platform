"""Real async LLM provider adapters + explicit offline deterministic testing adapter.

Live providers execute real HTTP/SDK requests to:
- OpenAI (`/v1/chat/completions`)
- Anthropic Claude (`/v1/messages`, with prompt-caching support)
- Google Gemini (`generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`)
- Local Ollama (`{base_url}/api/chat` or OpenAI-compatible `/v1/chat/completions`)
- Optional vLLM (`{base_url}/v1/chat/completions`)

OfflineDeterministicProvider is strictly for credential-free local testing and is always
tagged with `execution_mode="offline_deterministic"`.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from abc import ABC, abstractmethod
from typing import Any, AsyncIterator, Dict, List, Optional

import httpx

from .models import (
    ExecutionMode,
    LLMRequest,
    LLMResponse,
    ModelCapability,
    StreamChunk,
    TokenUsage,
    ToolCall,
    estimate_tokens,
)


class ProviderError(RuntimeError):
    """Structured error raised by a provider adapter."""

    def __init__(self, provider: str, message: str, retryable: bool = True):
        super().__init__(f"[{provider}] {message}")
        self.provider = provider
        self.retryable = retryable


class LLMProvider(ABC):
    provider_name: str
    execution_mode: ExecutionMode

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if credentials or endpoint configuration exist."""

    @abstractmethod
    async def generate(
        self,
        request: LLMRequest,
        capability: ModelCapability,
        request_id: str,
        trace_id: str,
        timeout: float,
    ) -> LLMResponse:
        """Execute a completion request."""

    @abstractmethod
    async def stream(
        self,
        request: LLMRequest,
        capability: ModelCapability,
        request_id: str,
        trace_id: str,
        timeout: float,
    ) -> AsyncIterator[StreamChunk]:
        """Stream completion chunks."""
        yield  # pragma: no cover


def _compute_cost(usage: TokenUsage, cap: ModelCapability) -> float:
    return round(
        (usage.prompt_tokens / 1000.0) * cap.input_cost_per_1k_usd
        + (usage.completion_tokens / 1000.0) * cap.output_cost_per_1k_usd,
        6,
    )


class OfflineDeterministicProvider(LLMProvider):
    """Deterministic local adapter for offline testing (never claims hosted LLM execution)."""

    provider_name = "offline"
    execution_mode: ExecutionMode = "offline_deterministic"

    def is_configured(self) -> bool:
        return True

    async def generate(
        self,
        request: LLMRequest,
        capability: ModelCapability,
        request_id: str,
        trace_id: str,
        timeout: float,
    ) -> LLMResponse:
        t0 = time.perf_counter()
        prompt_text = "\n".join(m.content for m in request.messages)
        user_text = next(
            (m.content for m in reversed(request.messages) if m.role == "user"),
            prompt_text,
        )

        tool_calls: List[ToolCall] = []
        if request.tools:
            # Deterministically select first matching tool by name or keyword
            chosen = request.tools[0]
            lower = user_text.lower()
            for tool in request.tools:
                if tool.name.lower() in lower:
                    chosen = tool
                    break
            args: Dict[str, Any] = {}
            props = chosen.parameters.get("properties", {})
            for key, spec in props.items():
                if spec.get("type") == "integer":
                    args[key] = 1
                elif spec.get("type") == "boolean":
                    args[key] = True
                else:
                    args[key] = user_text[:64]
            tool_calls.append(
                ToolCall(
                    id=f"call_{uuid.uuid4().hex[:8]}",
                    name=chosen.name,
                    arguments=args,
                )
            )

        structured: Optional[Dict[str, Any]] = None
        if request.response_schema:
            structured = self._synthesize_structured(request.response_schema, user_text)
            content = json.dumps(structured)
        else:
            content = (
                f"[offline-deterministic:{capability.model_id}] "
                f"Analyzed request ({len(user_text.split())} words): {user_text[:200]}"
            )

        p_tokens = estimate_tokens(prompt_text)
        c_tokens = estimate_tokens(content)
        cached = p_tokens // 2 if (request.enable_prompt_cache and capability.supports_prompt_caching) else 0
        usage = TokenUsage(
            prompt_tokens=p_tokens,
            completion_tokens=c_tokens,
            total_tokens=p_tokens + c_tokens,
            cached_tokens=cached,
            estimated_cost_usd=0.0,
        )
        return LLMResponse(
            request_id=request_id,
            trace_id=trace_id,
            provider=self.provider_name,
            model_id=capability.model_id,
            api_model=capability.api_model,
            execution_mode=self.execution_mode,
            content=content,
            structured_output=structured,
            tool_calls=tool_calls,
            usage=usage,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            cache_hit=cached > 0,
        )

    async def stream(
        self,
        request: LLMRequest,
        capability: ModelCapability,
        request_id: str,
        trace_id: str,
        timeout: float,
    ) -> AsyncIterator[StreamChunk]:
        resp = await self.generate(request, capability, request_id, trace_id, timeout)
        tokens = resp.content.split(" ")
        for idx, tok in enumerate(tokens):
            suffix = " " if idx < len(tokens) - 1 else ""
            yield StreamChunk(
                request_id=request_id,
                trace_id=trace_id,
                provider=self.provider_name,
                model_id=capability.model_id,
                execution_mode=self.execution_mode,
                delta=tok + suffix,
                done=False,
            )
        yield StreamChunk(
            request_id=request_id,
            trace_id=trace_id,
            provider=self.provider_name,
            model_id=capability.model_id,
            execution_mode=self.execution_mode,
            delta="",
            done=True,
            usage=resp.usage,
        )

    @staticmethod
    def _synthesize_structured(schema: Dict[str, Any], text: str) -> Dict[str, Any]:
        props = schema.get("properties", {})
        out: Dict[str, Any] = {}
        for key, spec in props.items():
            typ = spec.get("type", "string")
            if typ == "array":
                out[key] = [text[:40]] if text else []
            elif typ == "boolean":
                out[key] = True
            elif typ == "integer":
                out[key] = 1
            elif typ == "number":
                out[key] = 1.0
            elif typ == "object":
                out[key] = {}
            else:
                out[key] = f"deterministic_{key}"
        return out


class OpenAIProvider(LLMProvider):
    """Real OpenAI Chat Completions API provider over httpx."""

    provider_name = "openai"
    execution_mode: ExecutionMode = "live_hosted"

    def __init__(self, api_key: str = "", base_url: str = "https://api.openai.com/v1"):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY", "")
        self.base_url = base_url.rstrip("/")

    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def generate(
        self,
        request: LLMRequest,
        capability: ModelCapability,
        request_id: str,
        trace_id: str,
        timeout: float,
    ) -> LLMResponse:
        if not self.is_configured():
            raise ProviderError(self.provider_name, "OPENAI_API_KEY not configured", retryable=False)

        payload: Dict[str, Any] = {
            "model": capability.api_model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
                for t in request.tools
            ]
        if request.response_schema:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "structured_response", "schema": request.response_schema},
            }

        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(f"{self.base_url}/chat/completions", headers=headers, json=payload)
            if resp.status_code >= 400:
                raise ProviderError(
                    self.provider_name,
                    f"HTTP {resp.status_code}: {resp.text[:300]}",
                    retryable=resp.status_code in (429, 500, 502, 503, 504),
                )
            data = resp.json()

        choice = data["choices"][0]["message"]
        content = choice.get("content") or ""
        tool_calls = [
            ToolCall(
                id=tc["id"],
                name=tc["function"]["name"],
                arguments=json.loads(tc["function"].get("arguments") or "{}"),
            )
            for tc in choice.get("tool_calls", [])
        ]
        raw_usage = data.get("usage", {})
        usage = TokenUsage(
            prompt_tokens=raw_usage.get("prompt_tokens", 0),
            completion_tokens=raw_usage.get("completion_tokens", 0),
            total_tokens=raw_usage.get("total_tokens", 0),
            cached_tokens=raw_usage.get("prompt_tokens_details", {}).get("cached_tokens", 0),
        )
        usage.estimated_cost_usd = _compute_cost(usage, capability)
        structured = None
        if request.response_schema and content:
            try:
                structured = json.loads(content)
            except json.JSONDecodeError:
                structured = None
        return LLMResponse(
            request_id=request_id,
            trace_id=trace_id,
            provider=self.provider_name,
            model_id=capability.model_id,
            api_model=capability.api_model,
            execution_mode=self.execution_mode,
            content=content,
            structured_output=structured,
            tool_calls=tool_calls,
            usage=usage,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            cache_hit=usage.cached_tokens > 0,
        )

    async def stream(
        self,
        request: LLMRequest,
        capability: ModelCapability,
        request_id: str,
        trace_id: str,
        timeout: float,
    ) -> AsyncIterator[StreamChunk]:
        resp = await self.generate(request, capability, request_id, trace_id, timeout)
        yield StreamChunk(
            request_id=request_id,
            trace_id=trace_id,
            provider=self.provider_name,
            model_id=capability.model_id,
            execution_mode=self.execution_mode,
            delta=resp.content,
            done=True,
            usage=resp.usage,
        )


class AnthropicProvider(LLMProvider):
    """Real Anthropic Claude Messages API provider over httpx (with prompt caching)."""

    provider_name = "anthropic"
    execution_mode: ExecutionMode = "live_hosted"

    def __init__(self, api_key: str = "", base_url: str = "https://api.anthropic.com/v1"):
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY", "")
        self.base_url = base_url.rstrip("/")

    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def generate(
        self,
        request: LLMRequest,
        capability: ModelCapability,
        request_id: str,
        trace_id: str,
        timeout: float,
    ) -> LLMResponse:
        if not self.is_configured():
            raise ProviderError(self.provider_name, "ANTHROPIC_API_KEY not configured", retryable=False)

        system_parts = [m.content for m in request.messages if m.role == "system"]
        user_messages = [
            {"role": "assistant" if m.role == "assistant" else "user", "content": m.content}
            for m in request.messages
            if m.role != "system"
        ]
        payload: Dict[str, Any] = {
            "model": capability.api_model,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "messages": user_messages or [{"role": "user", "content": ""}],
        }
        if system_parts:
            if request.enable_prompt_cache:
                payload["system"] = [
                    {
                        "type": "text",
                        "text": "\n\n".join(system_parts),
                        "cache_control": {"type": "ephemeral"},
                    }
                ]
            else:
                payload["system"] = "\n\n".join(system_parts)
        if request.tools:
            payload["tools"] = [
                {
                    "name": t.name,
                    "description": t.description,
                    "input_schema": t.parameters or {"type": "object", "properties": {}},
                }
                for t in request.tools
            ]

        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(f"{self.base_url}/messages", headers=headers, json=payload)
            if resp.status_code >= 400:
                raise ProviderError(
                    self.provider_name,
                    f"HTTP {resp.status_code}: {resp.text[:300]}",
                    retryable=resp.status_code in (429, 500, 502, 503, 529),
                )
            data = resp.json()

        text_chunks: List[str] = []
        tool_calls: List[ToolCall] = []
        for block in data.get("content", []):
            if block.get("type") == "text":
                text_chunks.append(block.get("text", ""))
            elif block.get("type") == "tool_use":
                tool_calls.append(
                    ToolCall(
                        id=block.get("id", f"tool_{uuid.uuid4().hex[:8]}"),
                        name=block["name"],
                        arguments=block.get("input", {}),
                    )
                )
        content = "\n".join(text_chunks)
        raw_usage = data.get("usage", {})
        cached = raw_usage.get("cache_read_input_tokens", 0)
        usage = TokenUsage(
            prompt_tokens=raw_usage.get("input_tokens", 0),
            completion_tokens=raw_usage.get("output_tokens", 0),
            total_tokens=raw_usage.get("input_tokens", 0) + raw_usage.get("output_tokens", 0),
            cached_tokens=cached,
        )
        usage.estimated_cost_usd = _compute_cost(usage, capability)
        structured = None
        if request.response_schema and content:
            try:
                structured = json.loads(content)
            except json.JSONDecodeError:
                structured = None
        return LLMResponse(
            request_id=request_id,
            trace_id=trace_id,
            provider=self.provider_name,
            model_id=capability.model_id,
            api_model=capability.api_model,
            execution_mode=self.execution_mode,
            content=content,
            structured_output=structured,
            tool_calls=tool_calls,
            usage=usage,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            cache_hit=cached > 0,
        )

    async def stream(
        self,
        request: LLMRequest,
        capability: ModelCapability,
        request_id: str,
        trace_id: str,
        timeout: float,
    ) -> AsyncIterator[StreamChunk]:
        resp = await self.generate(request, capability, request_id, trace_id, timeout)
        yield StreamChunk(
            request_id=request_id,
            trace_id=trace_id,
            provider=self.provider_name,
            model_id=capability.model_id,
            execution_mode=self.execution_mode,
            delta=resp.content,
            done=True,
            usage=resp.usage,
        )


class GeminiProvider(LLMProvider):
    """Real Google Gemini REST API provider over httpx."""

    provider_name = "gemini"
    execution_mode: ExecutionMode = "live_hosted"

    def __init__(
        self,
        api_key: str = "",
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
    ):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "")
        self.base_url = base_url.rstrip("/")

    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def generate(
        self,
        request: LLMRequest,
        capability: ModelCapability,
        request_id: str,
        trace_id: str,
        timeout: float,
    ) -> LLMResponse:
        if not self.is_configured():
            raise ProviderError(self.provider_name, "GEMINI_API_KEY not configured", retryable=False)

        contents = [
            {
                "role": "model" if m.role == "assistant" else "user",
                "parts": [{"text": m.content}],
            }
            for m in request.messages
            if m.role != "system"
        ]
        payload: Dict[str, Any] = {
            "contents": contents or [{"role": "user", "parts": [{"text": ""}]}],
            "generationConfig": {
                "temperature": request.temperature,
                "maxOutputTokens": request.max_tokens,
            },
        }
        system_parts = [m.content for m in request.messages if m.role == "system"]
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        if request.response_schema:
            payload["generationConfig"]["responseMimeType"] = "application/json"

        url = f"{self.base_url}/models/{capability.api_model}:generateContent?key={self.api_key}"
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload)
            if resp.status_code >= 400:
                raise ProviderError(
                    self.provider_name,
                    f"HTTP {resp.status_code}: {resp.text[:300]}",
                    retryable=resp.status_code in (429, 500, 502, 503, 504),
                )
            data = resp.json()

        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        content = "".join(p.get("text", "") for p in parts)
        meta = data.get("usageMetadata", {})
        usage = TokenUsage(
            prompt_tokens=meta.get("promptTokenCount", 0),
            completion_tokens=meta.get("candidatesTokenCount", 0),
            total_tokens=meta.get("totalTokenCount", 0),
        )
        usage.estimated_cost_usd = _compute_cost(usage, capability)
        structured = None
        if request.response_schema and content:
            try:
                structured = json.loads(content)
            except json.JSONDecodeError:
                structured = None
        return LLMResponse(
            request_id=request_id,
            trace_id=trace_id,
            provider=self.provider_name,
            model_id=capability.model_id,
            api_model=capability.api_model,
            execution_mode=self.execution_mode,
            content=content,
            structured_output=structured,
            usage=usage,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    async def stream(
        self,
        request: LLMRequest,
        capability: ModelCapability,
        request_id: str,
        trace_id: str,
        timeout: float,
    ) -> AsyncIterator[StreamChunk]:
        resp = await self.generate(request, capability, request_id, trace_id, timeout)
        yield StreamChunk(
            request_id=request_id,
            trace_id=trace_id,
            provider=self.provider_name,
            model_id=capability.model_id,
            execution_mode=self.execution_mode,
            delta=resp.content,
            done=True,
            usage=resp.usage,
        )


class OllamaProvider(LLMProvider):
    """Local Ollama server adapter (`/api/chat`)."""

    provider_name = "ollama"
    execution_mode: ExecutionMode = "live_local"

    def __init__(self, base_url: str = ""):
        self.base_url = (base_url or os.getenv("OLLAMA_BASE_URL", "")).rstrip("/")

    def is_configured(self) -> bool:
        return bool(self.base_url)

    async def generate(
        self,
        request: LLMRequest,
        capability: ModelCapability,
        request_id: str,
        trace_id: str,
        timeout: float,
    ) -> LLMResponse:
        if not self.is_configured():
            raise ProviderError(self.provider_name, "OLLAMA_BASE_URL not configured", retryable=False)

        payload: Dict[str, Any] = {
            "model": capability.api_model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "stream": False,
            "options": {"temperature": request.temperature, "num_predict": request.max_tokens},
        }
        if request.response_schema:
            payload["format"] = "json"
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(f"{self.base_url}/api/chat", json=payload)
            if resp.status_code >= 400:
                raise ProviderError(self.provider_name, f"HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()

        content = data.get("message", {}).get("content", "")
        p_tok = data.get("prompt_eval_count", estimate_tokens(" ".join(m.content for m in request.messages)))
        c_tok = data.get("eval_count", estimate_tokens(content))
        usage = TokenUsage(prompt_tokens=p_tok, completion_tokens=c_tok, total_tokens=p_tok + c_tok)
        return LLMResponse(
            request_id=request_id,
            trace_id=trace_id,
            provider=self.provider_name,
            model_id=capability.model_id,
            api_model=capability.api_model,
            execution_mode=self.execution_mode,
            content=content,
            usage=usage,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    async def stream(
        self,
        request: LLMRequest,
        capability: ModelCapability,
        request_id: str,
        trace_id: str,
        timeout: float,
    ) -> AsyncIterator[StreamChunk]:
        resp = await self.generate(request, capability, request_id, trace_id, timeout)
        yield StreamChunk(
            request_id=request_id,
            trace_id=trace_id,
            provider=self.provider_name,
            model_id=capability.model_id,
            execution_mode=self.execution_mode,
            delta=resp.content,
            done=True,
            usage=resp.usage,
        )


class VLLMProvider(OpenAIProvider):
    """Optional self-hosted vLLM OpenAI-compatible inference server adapter."""

    provider_name = "vllm"
    execution_mode: ExecutionMode = "live_local"

    def __init__(self, base_url: str = "", api_key: str = "EMPTY"):
        resolved_url = base_url or os.getenv("VLLM_BASE_URL", "")
        super().__init__(api_key=api_key, base_url=resolved_url)
        self._has_url = bool(resolved_url)

    def is_configured(self) -> bool:
        return self._has_url
