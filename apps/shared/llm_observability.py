"""
LLM Observability Module
Tracks LLM calls, latency, token usage, and costs with OpenTelemetry integration
"""
from __future__ import annotations

import time
import logging
from typing import Any, Optional
from datetime import datetime, timezone
from functools import wraps
import json

# OpenTelemetry imports
try:
    from opentelemetry import trace
    from opentelemetry.trace import Status, StatusCode
    HAS_OTEL = True
except ImportError:
    HAS_OTEL = False

logger = logging.getLogger(__name__)

# Global metrics storage (in-memory, should be replaced with Prometheus/Grafana in production)
LLM_METRICS = {
    "total_calls": 0,
    "total_tokens": 0,
    "total_cost_usd": 0.0,
    "total_latency_ms": 0.0,
    "calls_by_model": {},
    "errors": 0,
}

# NOTE: Token costs are now loaded from database via ConfigurationLoader
# See model_configurations table with model_name='llm_pricing'

def get_model_costs() -> dict:
    """
    Get LLM token costs from database configuration.

    Returns costs in USD per 1K tokens for input/output.
    Fallback to default if config not available.
    """
    try:
        from apps.shared.config_loader import get_config_loader
        config = get_config_loader()
        model_params = config.get_model_config('llm_pricing', 'latest')
        return model_params['parameters']
    except Exception:
        # Fallback to default costs if database not available
        return {
            "gpt-4o": {"input": 0.0025, "output": 0.01},
            "gpt-4o-mini": {"input": 0.00015, "output": 0.0006},
            "claude-3-5-sonnet-20241022": {"input": 0.003, "output": 0.015},
            "default": {"input": 0.001, "output": 0.003},
        }


def get_tracer():
    """Get OpenTelemetry tracer if available."""
    if HAS_OTEL:
        return trace.get_tracer(__name__)
    return None


def calculate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    """Calculate estimated cost in USD for LLM call."""
    # Extract base model name (e.g., "openai/gpt-4o-mini" -> "gpt-4o-mini")
    base_model = model.split("/")[-1] if "/" in model else model

    # Load costs from database configuration
    model_costs = get_model_costs()
    costs = model_costs.get(base_model, model_costs.get("default"))

    input_cost = (input_tokens / 1000.0) * costs["input"]
    output_cost = (output_tokens / 1000.0) * costs["output"]

    return input_cost + output_cost


def log_llm_call(
    model: str,
    prompt: str,
    response: str,
    latency_ms: float,
    input_tokens: int,
    output_tokens: int,
    metadata: Optional[dict[str, Any]] = None,
    error: Optional[str] = None,
):
    """
    Log LLM call with full observability.

    Args:
        model: Model name (e.g., "openai/gpt-4o-mini")
        prompt: Input prompt
        response: Model response
        latency_ms: Call latency in milliseconds
        input_tokens: Number of input tokens
        output_tokens: Number of output tokens
        metadata: Additional metadata (session_id, agent_name, etc.)
        error: Error message if call failed
    """
    total_tokens = input_tokens + output_tokens
    cost_usd = calculate_cost(model, input_tokens, output_tokens)

    # Update global metrics
    LLM_METRICS["total_calls"] += 1
    LLM_METRICS["total_tokens"] += total_tokens
    LLM_METRICS["total_cost_usd"] += cost_usd
    LLM_METRICS["total_latency_ms"] += latency_ms

    if error:
        LLM_METRICS["errors"] += 1

    # Track per-model stats
    if model not in LLM_METRICS["calls_by_model"]:
        LLM_METRICS["calls_by_model"][model] = {
            "calls": 0,
            "tokens": 0,
            "cost_usd": 0.0,
            "avg_latency_ms": 0.0,
            "errors": 0,
        }

    model_stats = LLM_METRICS["calls_by_model"][model]
    model_stats["calls"] += 1
    model_stats["tokens"] += total_tokens
    model_stats["cost_usd"] += cost_usd
    # Running average latency
    model_stats["avg_latency_ms"] = (
        (model_stats["avg_latency_ms"] * (model_stats["calls"] - 1) + latency_ms)
        / model_stats["calls"]
    )
    if error:
        model_stats["errors"] += 1

    # Structured logging
    log_entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": "llm_call",
        "model": model,
        "latency_ms": round(latency_ms, 2),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "cost_usd": round(cost_usd, 6),
        "prompt_preview": prompt[:200] + "..." if len(prompt) > 200 else prompt,
        "response_preview": response[:200] + "..." if len(response) > 200 else response,
        "metadata": metadata or {},
        "error": error,
        "success": error is None,
    }

    if error:
        logger.error(f"LLM call failed: {json.dumps(log_entry, ensure_ascii=False)}")
    else:
        logger.info(f"LLM call: {json.dumps(log_entry, ensure_ascii=False)}")

    # OpenTelemetry span (if available)
    tracer = get_tracer()
    if tracer and HAS_OTEL:
        with tracer.start_as_current_span("llm_call") as span:
            span.set_attribute("llm.model", model)
            span.set_attribute("llm.input_tokens", input_tokens)
            span.set_attribute("llm.output_tokens", output_tokens)
            span.set_attribute("llm.total_tokens", total_tokens)
            span.set_attribute("llm.cost_usd", cost_usd)
            span.set_attribute("llm.latency_ms", latency_ms)

            if metadata:
                for key, value in metadata.items():
                    span.set_attribute(f"llm.metadata.{key}", str(value))

            if error:
                span.set_status(Status(StatusCode.ERROR, error))
            else:
                span.set_status(Status(StatusCode.OK))


def track_llm_call(
    agent_name: str = "unknown",
    session_id: Optional[str] = None,
    extract_tokens_from_response: bool = True,
):
    """
    Decorator to automatically track LLM calls with observability.

    Usage:
        @track_llm_call(agent_name="Comercial", session_id="abc123")
        async def my_llm_function(prompt: str) -> dict:
            # Make LLM call
            return {"response": "...", "tokens": {...}}
    """
    def decorator(func):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            start_time = time.perf_counter()
            error_msg = None
            response_data = None

            try:
                response_data = await func(*args, **kwargs)
                return response_data
            except Exception as e:
                error_msg = str(e)
                raise
            finally:
                end_time = time.perf_counter()
                latency_ms = (end_time - start_time) * 1000

                # Extract info from response if available
                model = kwargs.get("model", "unknown")
                prompt = kwargs.get("prompt", str(args[0]) if args else "")
                response = ""
                input_tokens = 0
                output_tokens = 0

                if response_data and isinstance(response_data, dict):
                    response = str(response_data.get("response", ""))
                    if extract_tokens_from_response and "tokens" in response_data:
                        tokens = response_data["tokens"]
                        input_tokens = tokens.get("input", 0)
                        output_tokens = tokens.get("output", 0)

                log_llm_call(
                    model=model,
                    prompt=prompt,
                    response=response,
                    latency_ms=latency_ms,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    metadata={
                        "agent_name": agent_name,
                        "session_id": session_id,
                        "function_name": func.__name__,
                    },
                    error=error_msg,
                )

        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            start_time = time.perf_counter()
            error_msg = None
            response_data = None

            try:
                response_data = func(*args, **kwargs)
                return response_data
            except Exception as e:
                error_msg = str(e)
                raise
            finally:
                end_time = time.perf_counter()
                latency_ms = (end_time - start_time) * 1000

                model = kwargs.get("model", "unknown")
                prompt = kwargs.get("prompt", str(args[0]) if args else "")
                response = ""
                input_tokens = 0
                output_tokens = 0

                if response_data and isinstance(response_data, dict):
                    response = str(response_data.get("response", ""))
                    if extract_tokens_from_response and "tokens" in response_data:
                        tokens = response_data["tokens"]
                        input_tokens = tokens.get("input", 0)
                        output_tokens = tokens.get("output", 0)

                log_llm_call(
                    model=model,
                    prompt=prompt,
                    response=response,
                    latency_ms=latency_ms,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    metadata={
                        "agent_name": agent_name,
                        "session_id": session_id,
                        "function_name": func.__name__,
                    },
                    error=error_msg,
                )

        # Return appropriate wrapper based on function type
        import asyncio
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        else:
            return sync_wrapper

    return decorator


def get_metrics_summary() -> dict[str, Any]:
    """Get current LLM metrics summary for monitoring."""
    avg_latency = (
        LLM_METRICS["total_latency_ms"] / LLM_METRICS["total_calls"]
        if LLM_METRICS["total_calls"] > 0
        else 0.0
    )

    return {
        "total_calls": LLM_METRICS["total_calls"],
        "total_tokens": LLM_METRICS["total_tokens"],
        "total_cost_usd": round(LLM_METRICS["total_cost_usd"], 4),
        "avg_latency_ms": round(avg_latency, 2),
        "error_rate": (
            LLM_METRICS["errors"] / LLM_METRICS["total_calls"]
            if LLM_METRICS["total_calls"] > 0
            else 0.0
        ),
        "calls_by_model": LLM_METRICS["calls_by_model"],
    }


def reset_metrics():
    """Reset all metrics (useful for testing or periodic resets)."""
    global LLM_METRICS
    LLM_METRICS = {
        "total_calls": 0,
        "total_tokens": 0,
        "total_cost_usd": 0.0,
        "total_latency_ms": 0.0,
        "calls_by_model": {},
        "errors": 0,
    }


# Performance tracking for non-LLM operations
class PerformanceTracker:
    """Track performance of any operation with context manager."""

    def __init__(self, operation_name: str, metadata: Optional[dict] = None):
        self.operation_name = operation_name
        self.metadata = metadata or {}
        self.start_time = None
        self.end_time = None

    def __enter__(self):
        self.start_time = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.end_time = time.perf_counter()
        latency_ms = (self.end_time - self.start_time) * 1000

        log_entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": "performance_tracking",
            "operation": self.operation_name,
            "latency_ms": round(latency_ms, 2),
            "metadata": self.metadata,
            "success": exc_type is None,
            "error": str(exc_val) if exc_val else None,
        }

        if exc_type:
            logger.error(f"Operation failed: {json.dumps(log_entry, ensure_ascii=False)}")
        else:
            logger.info(f"Operation: {json.dumps(log_entry, ensure_ascii=False)}")

        # OpenTelemetry span
        tracer = get_tracer()
        if tracer and HAS_OTEL:
            with tracer.start_as_current_span(self.operation_name) as span:
                span.set_attribute("operation.name", self.operation_name)
                span.set_attribute("operation.latency_ms", latency_ms)

                for key, value in self.metadata.items():
                    span.set_attribute(f"operation.{key}", str(value))

                if exc_type:
                    span.set_status(Status(StatusCode.ERROR, str(exc_val)))
                else:
                    span.set_status(Status(StatusCode.OK))

        return False  # Don't suppress exceptions
