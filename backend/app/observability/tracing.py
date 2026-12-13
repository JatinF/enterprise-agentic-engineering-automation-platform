"""OpenTelemetry distributed tracing & structured correlation helpers."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Dict, Iterator, Optional

try:
    from opentelemetry import trace
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider

    _OTEL_AVAILABLE = True
except ImportError:  # pragma: no cover
    _OTEL_AVAILABLE = False


def configure_tracing(service_name: str = "siliconforge-api") -> None:
    if not _OTEL_AVAILABLE:
        return
    if not isinstance(trace.get_tracer_provider(), TracerProvider):
        provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
        trace.set_tracer_provider(provider)


@contextmanager
def traced_span(name: str, attributes: Optional[Dict[str, Any]] = None) -> Iterator[Any]:
    if not _OTEL_AVAILABLE:
        yield None
        return
    tracer = trace.get_tracer("siliconforge-ai")
    with tracer.start_as_current_span(name) as span:
        for k, v in (attributes or {}).items():
            if v is not None:
                span.set_attribute(k, str(v) if not isinstance(v, (bool, int, float, str)) else v)
        yield span
