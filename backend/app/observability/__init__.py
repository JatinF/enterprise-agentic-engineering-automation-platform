"""Observability helpers (OpenTelemetry tracing & correlation)."""

from .tracing import configure_tracing, traced_span

__all__ = ["configure_tracing", "traced_span"]
