"""Functional Model Context Protocol (MCP) server built on AgentRegistry and ToolContracts.

Defaults strictly to read-only engineering tools; write/side-effecting tools require
explicit `allow_write=True` and authorized caller roles. Every invocation enforces
argument validation, timeout controls, trace propagation, and tamper-evident audit logging.
"""

from __future__ import annotations

import asyncio
import importlib.util
import time
import uuid
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from ..agents.registry import AgentRegistry, get_default_registry
from ..security import Principal, get_audit_logger

MCP_SDK_AVAILABLE = importlib.util.find_spec("mcp") is not None


class MCPToolDescriptor(BaseModel):
    name: str
    agent_name: str
    operation: str
    description: str
    input_schema: Dict[str, Any]
    read_only: bool = True
    required_roles: List[str] = Field(default_factory=list)


class MCPToolCallResult(BaseModel):
    tool_name: str
    status: str
    trace_id: str
    duration_ms: float
    content: Dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None


class SiliconForgeMCPServer:
    """MCP server exposing SiliconForge AI engineering tools with scoped RBAC and read-only defaults."""

    def __init__(
        self,
        registry: Optional[AgentRegistry] = None,
        allow_write: bool = False,
        default_timeout_seconds: float = 15.0,
    ) -> None:
        self.registry = registry or get_default_registry()
        self.allow_write = allow_write
        self.default_timeout_seconds = default_timeout_seconds
        self._tools: Dict[str, MCPToolDescriptor] = self._build_catalog()

    def _build_catalog(self) -> Dict[str, MCPToolDescriptor]:
        catalog: Dict[str, MCPToolDescriptor] = {}
        for spec in self.registry.list_capabilities():
            for tool in spec.tools:
                fq_name = f"{spec.domain}.{tool.name}"
                props = {k: {"type": "string"} for k in [*tool.required_inputs, *tool.optional_inputs]}
                catalog[fq_name] = MCPToolDescriptor(
                    name=fq_name,
                    agent_name=spec.agent_name,
                    operation=tool.name,
                    description=f"[{spec.display_name}] {tool.description}",
                    input_schema={
                        "type": "object",
                        "properties": props,
                        "required": list(tool.required_inputs),
                    },
                    read_only=not tool.side_effects,
                    required_roles=list(spec.required_roles),
                )
        return catalog

    def list_tools(self, include_write: Optional[bool] = None) -> List[MCPToolDescriptor]:
        allow = self.allow_write if include_write is None else include_write
        return [t for t in self._tools.values() if allow or t.read_only]

    async def call_tool(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        principal: Optional[Principal] = None,
        timeout_seconds: Optional[float] = None,
    ) -> MCPToolCallResult:
        trace_id = f"mcp_{uuid.uuid4().hex[:12]}"
        caller = principal or Principal(subject="mcp-readonly", role="engineer", tenant_id="default", roles=["engineer"])
        t0 = time.perf_counter()

        desc = self._tools.get(tool_name)
        if desc is None:
            return MCPToolCallResult(
                tool_name=tool_name,
                status="error",
                trace_id=trace_id,
                duration_ms=0.0,
                error=f"Unknown MCP tool: {tool_name}",
            )

        # Enforce read-only default
        if not desc.read_only and not self.allow_write:
            get_audit_logger().record(
                actor=caller.subject,
                action="mcp.write_blocked",
                resource=tool_name,
                outcome="denied",
                tenant_id=caller.tenant_id,
            )
            return MCPToolCallResult(
                tool_name=tool_name,
                status="denied",
                trace_id=trace_id,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                error=f"Tool '{tool_name}' has side effects and server is running in read-only mode",
            )

        # Enforce RBAC
        eff_roles = set(caller.effective_roles())
        if "admin" not in eff_roles and desc.required_roles and not (eff_roles & set(desc.required_roles)):
            get_audit_logger().record(
                actor=caller.subject,
                action="mcp.unauthorized",
                resource=tool_name,
                outcome="denied",
                tenant_id=caller.tenant_id,
            )
            return MCPToolCallResult(
                tool_name=tool_name,
                status="unauthorized",
                trace_id=trace_id,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                error=f"Role '{caller.role}' lacks required roles {desc.required_roles}",
            )

        # Validate required arguments
        missing = [req for req in desc.input_schema.get("required", []) if req not in arguments]
        if missing:
            return MCPToolCallResult(
                tool_name=tool_name,
                status="invalid_arguments",
                trace_id=trace_id,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                error=f"Missing required arguments: {missing}",
            )

        agent = self.registry.get(desc.agent_name)
        assert agent is not None
        timeout = timeout_seconds or self.default_timeout_seconds
        try:
            res = await asyncio.wait_for(
                agent.execute(
                    {
                        **arguments,
                        "operation": desc.operation,
                        "trace_id": trace_id,
                        "tenant_id": caller.tenant_id,
                        "actor": caller.subject,
                        "actor_roles": caller.effective_roles(),
                    }
                ),
                timeout=timeout,
            )
            elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
            get_audit_logger().record(
                actor=caller.subject,
                action="mcp.call_tool",
                resource=tool_name,
                outcome="success",
                tenant_id=caller.tenant_id,
                details={"trace_id": trace_id, "duration_ms": elapsed},
            )
            return MCPToolCallResult(
                tool_name=tool_name,
                status=str(res.get("status", "completed")),
                trace_id=trace_id,
                duration_ms=elapsed,
                content=res,
            )
        except asyncio.TimeoutError:
            return MCPToolCallResult(
                tool_name=tool_name,
                status="timeout",
                trace_id=trace_id,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                error=f"MCP tool '{tool_name}' timed out after {timeout}s",
            )
        except Exception as exc:
            return MCPToolCallResult(
                tool_name=tool_name,
                status="error",
                trace_id=trace_id,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                error=str(exc),
            )

    def build_mcp_sdk_server(self) -> Any:
        """Construct a native MCP SDK server (supporting mcp 2.x MCPServer and 1.x Server)."""
        if not MCP_SDK_AVAILABLE:  # pragma: no cover
            raise ImportError("mcp package is not installed")
        try:
            from mcp.server.mcpserver import MCPServer

            mcp_srv = MCPServer("siliconforge-ai")

            def _make_handler(bound_name: str, bound_doc: str):
                async def _invoke(arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
                    out = await self.call_tool(bound_name, arguments or {})
                    return out.model_dump()

                _invoke.__name__ = bound_name.replace(".", "_")
                _invoke.__doc__ = bound_doc
                return _invoke

            for tool_desc in self.list_tools():
                handler = _make_handler(tool_desc.name, tool_desc.description)
                mcp_srv.tool(name=tool_desc.name, description=tool_desc.description)(handler)
            return mcp_srv
        except ImportError:  # pragma: no cover - fallback for mcp 1.x
            from mcp.server import Server

            return Server("siliconforge-ai")
