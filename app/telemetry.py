"""OpenTelemetry-ready hooks. If the optional opentelemetry packages are
installed and OTEL_ENABLED=true, each gateway request is wrapped in a span;
otherwise this is a zero-cost no-op. Nothing here can break a request."""
from __future__ import annotations

import contextlib
import logging

log = logging.getLogger("gateway.telemetry")


class Telemetry:
    def __init__(self, enabled: bool):
        self._tracer = None
        if enabled:
            try:
                from opentelemetry import trace  # optional dependency

                self._tracer = trace.get_tracer("llm-gateway")
                log.info("OpenTelemetry tracing enabled")
            except Exception as exc:
                log.warning("OTEL_ENABLED but opentelemetry unavailable (%s); "
                            "continuing without tracing", exc)

    @contextlib.contextmanager
    def span(self, name: str, attributes: dict | None = None):
        if self._tracer is None:
            yield
            return
        with self._tracer.start_as_current_span(name) as sp:
            for k, v in (attributes or {}).items():
                sp.set_attribute(k, v)
            yield
