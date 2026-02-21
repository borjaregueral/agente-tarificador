from __future__ import annotations

import time
import json

from fastapi import Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Histogram,
    Gauge,
    generate_latest,
)

from apps.shared.llm_observability import get_metrics_summary


REQUEST_LATENCY = Histogram(
    "http_request_latency_seconds",
    "Latency per endpoint",
    ["method", "path"],
)

# LLM-specific Prometheus metrics
LLM_CALL_COUNTER = Counter(
    "llm_calls_total",
    "Total number of LLM calls",
    ["model", "status"],
)

LLM_TOKEN_COUNTER = Counter(
    "llm_tokens_total",
    "Total tokens used",
    ["model", "token_type"],
)

LLM_COST_COUNTER = Counter(
    "llm_cost_usd_total",
    "Total LLM cost in USD",
    ["model"],
)

LLM_LATENCY = Histogram(
    "llm_call_latency_seconds",
    "LLM call latency",
    ["model"],
    buckets=(0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0),
)

PRICING_LATENCY = Histogram(
    "pricing_calculation_latency_seconds",
    "Pricing calculation latency",
    ["operation"],
    buckets=(0.01, 0.05, 0.1, 0.5, 1.0, 2.0),
)

# ─── Circuit Breaker Metrics ────────────────────────────────────────────────

CIRCUIT_BREAKER_STATE = Gauge(
    "circuit_breaker_state",
    "Circuit breaker state (0=closed, 1=open, 2=half_open)",
    ["service"],
)

CIRCUIT_BREAKER_FAILURES = Counter(
    "circuit_breaker_failures_total",
    "Total circuit breaker failures",
    ["service"],
)

CIRCUIT_BREAKER_OPENS = Counter(
    "circuit_breaker_opens_total",
    "Total times circuit breaker opened",
    ["service"],
)

# ─── Orchestrator Metrics ───────────────────────────────────────────────────

WORKFLOW_DURATION = Histogram(
    "orchestrator_workflow_duration_seconds",
    "Orchestrator workflow execution duration",
    ["phase"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0),
)

WORKFLOW_ERRORS = Counter(
    "orchestrator_workflow_errors_total",
    "Total orchestrator workflow errors",
    ["phase"],
)

TEAM_HEALTH = Gauge(
    "orchestrator_team_health",
    "Team health status (1=healthy, 0=unhealthy)",
    ["team"],
)

# ─── State mapping for Prometheus ────────────────────────────────────────────

_STATE_MAP = {"closed": 0, "open": 1, "half_open": 2}


def update_circuit_breaker_metrics():
    """Update Prometheus gauges from circuit breaker state."""
    try:
        from apps.shared.circuit_breaker import get_all_circuit_breakers
        for cb in get_all_circuit_breakers():
            status = cb.get_status()
            state_val = _STATE_MAP.get(status["state"], -1)
            CIRCUIT_BREAKER_STATE.labels(cb.name).set(state_val)
    except Exception:
        pass


def update_orchestrator_metrics():
    """Update Prometheus gauges from orchestrator state."""
    try:
        from apps.agents.orchestrator import get_orchestrator
        orchestrator = get_orchestrator()
        health = orchestrator.get_health_status()

        # Update team health gauges
        for team_name, team_info in health.get("teams", {}).items():
            healthy = 1.0 if team_info.get("status") == "healthy" else 0.0
            TEAM_HEALTH.labels(team_name).set(healthy)
    except Exception:
        pass


async def metrics_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    duration = time.perf_counter() - start
    REQUEST_LATENCY.labels(request.method, request.url.path).observe(duration)
    return response


def metrics_endpoint() -> Response:
    """
    Prometheus metrics endpoint with LLM, circuit breaker, and orchestrator metrics.
    """
    # Update dynamic metrics before generating output
    update_circuit_breaker_metrics()
    update_orchestrator_metrics()

    data = generate_latest()
    return Response(content=data, media_type=CONTENT_TYPE_LATEST)


def llm_metrics_json() -> dict:
    """
    Return LLM metrics in JSON format for easier debugging.
    """
    return get_metrics_summary()
