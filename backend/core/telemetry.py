"""OpenTelemetry setup — traces, metrics, structured logs.

Initialised once during FastAPI lifespan. Modules call `get_tracer(__name__)`
or `get_meter(__name__)` to obtain instrumentation handles.
"""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog
from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import (
    OTLPMetricExporter,
)
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
    OTLPSpanExporter,
)
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Tracer

from core.config import settings

_initialised = False


def configure_logging() -> None:
    """Configure structlog to emit JSON in production, console-friendly locally."""
    timestamper = structlog.processors.TimeStamper(fmt="iso", utc=True)

    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        timestamper,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    if settings.is_local:
        processors = [*shared_processors, structlog.dev.ConsoleRenderer()]
    else:
        processors = [*shared_processors, structlog.processors.JSONRenderer()]

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=True,
    )


def init_telemetry(app: Any | None = None) -> None:
    """Initialise OpenTelemetry exporters and auto-instrumentation.

    Idempotent — safe to call multiple times.

    Args:
        app: Optional FastAPI app for FastAPIInstrumentor wiring.
    """
    global _initialised
    if _initialised:
        return

    resource = Resource.create(
        {
            "service.name": settings.otel_service_name,
            "service.namespace": "postweave",
            "deployment.environment": settings.environment,
        }
    )

    # Traces
    tracer_provider = TracerProvider(resource=resource)
    try:
        tracer_provider.add_span_processor(
            BatchSpanProcessor(
                OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint, insecure=True)
            )
        )
    except Exception:  # noqa: BLE001
        # Local dev without OTel collector still loads.
        pass
    trace.set_tracer_provider(tracer_provider)

    # Metrics
    try:
        reader = PeriodicExportingMetricReader(
            OTLPMetricExporter(endpoint=settings.otel_exporter_otlp_endpoint, insecure=True),
            export_interval_millis=30_000,
        )
        meter_provider = MeterProvider(resource=resource, metric_readers=[reader])
        metrics.set_meter_provider(meter_provider)
    except Exception:  # noqa: BLE001
        pass

    # Auto-instrumentation
    HTTPXClientInstrumentor().instrument()
    RedisInstrumentor().instrument()
    SQLAlchemyInstrumentor().instrument(enable_commenter=True)
    if app is not None:
        FastAPIInstrumentor.instrument_app(app)

    configure_logging()
    _initialised = True


def get_tracer(name: str) -> Tracer:
    """Return an OTel tracer for the calling module."""
    return trace.get_tracer(name)


def get_meter(name: str) -> metrics.Meter:
    """Return an OTel meter for the calling module."""
    return metrics.get_meter(name)


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a structured logger bound to the calling module."""
    return structlog.get_logger(name)
