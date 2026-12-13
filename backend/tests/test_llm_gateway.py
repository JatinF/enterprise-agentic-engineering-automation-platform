"""Phase 4 tests: unified LLM provider gateway, routing, fallback, streaming, prompt versioning & accounting."""

from __future__ import annotations

import asyncio
import os

import pytest

from backend.app.llm import (
    LLMMessage,
    LLMRequest,
    ModelCapability,
    ModelGateway,
    OfflineDeterministicProvider,
    ToolDefinition,
)
from backend.app.llm.providers import LLMProvider, ProviderError

run = asyncio.run


class FailingLiveProvider(LLMProvider):
    provider_name = "openai"
    execution_mode = "live_hosted"

    def is_configured(self) -> bool:
        return True

    async def generate(self, request, capability, request_id, trace_id, timeout):
        raise ProviderError("openai", "HTTP 503 upstream overloaded", retryable=True)

    async def stream(self, request, capability, request_id, trace_id, timeout):
        raise ProviderError("openai", "stream unavailable", retryable=False)
        yield  # pragma: no cover


class StubHealthyBackupProvider(OfflineDeterministicProvider):
    provider_name = "anthropic"
    execution_mode = "live_hosted"


def test_offline_gateway_structured_tools_streaming_and_accounting():
    gw = ModelGateway(llm_mode="offline")

    # 1. Structured output + prompt caching
    req = LLMRequest(
        messages=[
            LLMMessage(role="system", content="Return structured diagnostics."),
            LLMMessage(role="user", content="GPU temperature 89C on gpu-02-0"),
        ],
        response_schema={
            "type": "object",
            "properties": {"severity": {"type": "string"}, "action_required": {"type": "boolean"}},
        },
        enable_prompt_cache=True,
        tenant_id="tenant-eval",
    )
    resp = run(gw.generate(req))
    assert resp.execution_mode == "offline_deterministic"
    assert resp.structured_output is not None
    assert resp.structured_output["action_required"] is True
    assert resp.cache_hit is True

    # 2. Tool calling
    tool_req = LLMRequest(
        messages=[LLMMessage(role="user", content="Call check_firmware for DGX-H100")],
        tools=[
            ToolDefinition(
                name="check_firmware",
                description="Check firmware matrix",
                parameters={"type": "object", "properties": {"rack": {"type": "string"}}},
            )
        ],
        requires_tools=True,
        tenant_id="tenant-eval",
    )
    tool_resp = run(gw.generate(tool_req))
    assert len(tool_resp.tool_calls) == 1
    assert tool_resp.tool_calls[0].name == "check_firmware"

    # 3. Streaming
    async def collect():
        chunks = []
        async for ch in gw.stream(LLMRequest(messages=[LLMMessage(role="user", content="stream test output")])):
            chunks.append(ch)
        return chunks

    chunks = run(collect())
    assert len(chunks) >= 2
    assert chunks[-1].done is True
    assert chunks[-1].usage is not None

    # 4. Token accounting
    ledger = gw.get_token_accounting()
    assert ledger["total_requests"] == 2
    assert ledger["total_tokens"] > 0


def test_gateway_fallback_and_health_tracking():
    catalog = [
        ModelCapability(
            model_id="primary-openai",
            provider="openai",
            api_model="gpt-4o-mini",
            tier=2,
            input_cost_per_1k_usd=0.0001,
            output_cost_per_1k_usd=0.0002,
            p50_latency_ms=200,
            data_residency=["us"],
        ),
        ModelCapability(
            model_id="backup-anthropic",
            provider="anthropic",
            api_model="claude-3-5-sonnet",
            tier=3,
            input_cost_per_1k_usd=0.003,
            output_cost_per_1k_usd=0.015,
            p50_latency_ms=400,
            data_residency=["us", "eu"],
        ),
    ]
    gw = ModelGateway(
        llm_mode="live",
        catalog=catalog,
        providers={"openai": FailingLiveProvider(), "anthropic": StubHealthyBackupProvider()},
        max_retries=1,
    )
    resp = run(gw.generate(LLMRequest(messages=[LLMMessage(role="user", content="test fallback")], data_residency="us")))
    assert resp.fallback_used is True
    assert resp.model_id == "backup-anthropic"
    assert resp.attempted_models == ["primary-openai", "backup-anthropic"]

    health = gw.get_provider_health()
    assert health["openai"].total_failures >= 1
    assert health["anthropic"].available is True


def test_gateway_context_compaction_and_prompt_versioning():
    gw = ModelGateway(llm_mode="offline")
    rendered, ver = gw.prompts.render("supervisor.decompose", {"task": "Inspect H100 rack thermal spike"})
    assert "H100" in rendered
    assert ver.version == "1.0.0"
    assert len(ver.sha256) == 16

    long_msgs = [
        LLMMessage(role="system", content="System rules."),
        LLMMessage(role="user", content="word " * 5000),
    ]
    compacted = gw.compact_messages(long_msgs, max_context_tokens=1000, reserve_tokens=200)
    assert compacted[0].role == "system"
    assert "[compacted]" in compacted[-1].content


@pytest.mark.live_llm
def test_live_hosted_llm_provider_when_credentials_present():
    if not (os.getenv("OPENAI_API_KEY") or os.getenv("ANTHROPIC_API_KEY") or os.getenv("GEMINI_API_KEY")):
        pytest.skip("No live hosted LLM API credentials configured in environment")
    gw = ModelGateway(llm_mode="live")
    resp = run(gw.generate(LLMRequest(messages=[LLMMessage(role="user", content="Reply with OK.")], max_tokens=16)))
    assert resp.execution_mode == "live_hosted"
    assert resp.content.strip() != ""
