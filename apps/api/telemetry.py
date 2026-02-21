from __future__ import annotations

import os
import logging
from urllib.parse import urlparse

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

from apps.shared.config import CONFIG

logger = logging.getLogger(__name__)


def is_otlp_available() -> bool:
    """Check if OTLP endpoint is configured and should be used."""
    endpoint = CONFIG.otlp_endpoint
    if not endpoint or endpoint == "":
        return False

    # Check if explicitly disabled
    if os.getenv("DISABLE_TELEMETRY", "").lower() in ("true", "1", "yes"):
        return False

    return True


def setup_tracing(app) -> None:
    """Setup OpenTelemetry tracing if endpoint is available."""
    if not is_otlp_available():
        logger.info("⚠️  OpenTelemetry disabled (OTLP_ENDPOINT not configured or DISABLE_TELEMETRY=true)")
        logger.info("   Continuing without distributed tracing")
        return

    try:
        provider = TracerProvider(
            resource=Resource.create({"service.name": "tarificador-api"})
        )
        exporter = OTLPSpanExporter(endpoint=CONFIG.otlp_endpoint)
        span_processor = BatchSpanProcessor(exporter)
        provider.add_span_processor(span_processor)
        trace.set_tracer_provider(provider)
        FastAPIInstrumentor.instrument_app(app)
        logger.info(f"✓ OpenTelemetry tracing configured (endpoint: {CONFIG.otlp_endpoint})")
    except Exception as e:
        logger.warning(f"⚠️  Failed to setup tracing: {e}")
        logger.warning("   Continuing without distributed tracing - this is OK for development")
