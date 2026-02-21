"""
Circuit Breaker Pattern

Prevents cascading failures when external services (DGT, MCP) are unavailable.
Implements the standard three-state circuit breaker:
  - CLOSED: Normal operation, requests pass through
  - OPEN: Service is down, requests fail fast without calling the service
  - HALF_OPEN: Testing if service has recovered (one request passes through)

Usage:
    dgt_breaker = CircuitBreaker("dgt", failure_threshold=3, recovery_timeout=30)

    try:
        result = await dgt_breaker.call(fetch_dgt, plate, base_url)
    except CircuitOpenError:
        # Service is down, use fallback
        result = default_dgt_response(plate)
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

logger = logging.getLogger(__name__)


class CircuitState(Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitOpenError(Exception):
    """Raised when the circuit breaker is open (service unavailable)."""

    def __init__(self, service_name: str, time_until_recovery: float):
        self.service_name = service_name
        self.time_until_recovery = time_until_recovery
        super().__init__(
            f"Circuit breaker OPEN for '{service_name}'. "
            f"Recovery in {time_until_recovery:.1f}s"
        )


@dataclass
class CircuitBreaker:
    """
    Circuit breaker for external service calls.

    Args:
        name: Service name (for logging and metrics)
        failure_threshold: Number of consecutive failures before opening
        recovery_timeout: Seconds to wait before trying half-open
        success_threshold: Successes in half-open needed to close again
    """
    name: str
    failure_threshold: int = 3
    recovery_timeout: float = 30.0
    success_threshold: int = 1

    # Internal state
    _state: CircuitState = field(default=CircuitState.CLOSED, init=False)
    _failure_count: int = field(default=0, init=False)
    _success_count: int = field(default=0, init=False)
    _last_failure_time: float = field(default=0.0, init=False)
    _total_calls: int = field(default=0, init=False)
    _total_failures: int = field(default=0, init=False)
    _total_circuit_opens: int = field(default=0, init=False)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)

    @property
    def state(self) -> CircuitState:
        """Current circuit state, checking for recovery timeout."""
        if self._state == CircuitState.OPEN:
            elapsed = time.monotonic() - self._last_failure_time
            if elapsed >= self.recovery_timeout:
                self._state = CircuitState.HALF_OPEN
                self._success_count = 0
                logger.info(
                    f"Circuit breaker '{self.name}': OPEN -> HALF_OPEN "
                    f"(recovery timeout elapsed)"
                )
        return self._state

    async def call(self, func: Callable, *args, **kwargs) -> Any:
        """
        Execute function through the circuit breaker.

        Args:
            func: Async function to call
            *args: Positional arguments for func
            **kwargs: Keyword arguments for func

        Returns:
            Any: Result from func

        Raises:
            CircuitOpenError: If circuit is open
            Exception: If func raises and circuit isn't triggered
        """
        async with self._lock:
            current_state = self.state
            self._total_calls += 1

            if current_state == CircuitState.OPEN:
                time_left = self.recovery_timeout - (
                    time.monotonic() - self._last_failure_time
                )
                raise CircuitOpenError(self.name, max(0, time_left))

        # Execute the call (outside lock to allow concurrency)
        try:
            result = await func(*args, **kwargs)
            await self._on_success()
            return result
        except Exception as e:
            await self._on_failure(e)
            raise

    async def _on_success(self):
        """Handle successful call."""
        async with self._lock:
            if self._state == CircuitState.HALF_OPEN:
                self._success_count += 1
                if self._success_count >= self.success_threshold:
                    self._state = CircuitState.CLOSED
                    self._failure_count = 0
                    self._success_count = 0
                    logger.info(
                        f"Circuit breaker '{self.name}': HALF_OPEN -> CLOSED "
                        f"(service recovered)"
                    )
            else:
                # Reset failure count on success in CLOSED state
                self._failure_count = 0

    async def _on_failure(self, error: Exception):
        """Handle failed call."""
        async with self._lock:
            self._failure_count += 1
            self._total_failures += 1
            self._last_failure_time = time.monotonic()

            if self._state == CircuitState.HALF_OPEN:
                # Any failure in half-open goes back to open
                self._state = CircuitState.OPEN
                self._total_circuit_opens += 1
                logger.warning(
                    f"Circuit breaker '{self.name}': HALF_OPEN -> OPEN "
                    f"(recovery failed: {error})"
                )
            elif (
                self._state == CircuitState.CLOSED
                and self._failure_count >= self.failure_threshold
            ):
                self._state = CircuitState.OPEN
                self._total_circuit_opens += 1
                logger.warning(
                    f"Circuit breaker '{self.name}': CLOSED -> OPEN "
                    f"(threshold {self.failure_threshold} reached: {error})"
                )

    def get_status(self) -> dict[str, Any]:
        """Get circuit breaker status for health checks."""
        return {
            "name": self.name,
            "state": self.state.value,
            "failure_count": self._failure_count,
            "total_calls": self._total_calls,
            "total_failures": self._total_failures,
            "total_circuit_opens": self._total_circuit_opens,
            "failure_threshold": self.failure_threshold,
            "recovery_timeout_s": self.recovery_timeout,
        }

    def reset(self):
        """Manually reset the circuit breaker to CLOSED."""
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._success_count = 0
        logger.info(f"Circuit breaker '{self.name}': manually reset to CLOSED")


# ─── Timeout Decorator ──────────────────────────────────────────────────────

async def with_timeout(func: Callable, timeout_ms: int, *args, **kwargs) -> Any:
    """
    Execute async function with a timeout.

    Args:
        func: Async function to call
        timeout_ms: Timeout in milliseconds
        *args: Positional arguments for func
        **kwargs: Keyword arguments for func

    Returns:
        Any: Result from func

    Raises:
        asyncio.TimeoutError: If function exceeds timeout
    """
    return await asyncio.wait_for(
        func(*args, **kwargs),
        timeout=timeout_ms / 1000.0,
    )


# ─── Global Circuit Breakers ────────────────────────────────────────────────

# Pre-configured circuit breakers for external services
dgt_circuit_breaker = CircuitBreaker(
    name="dgt",
    failure_threshold=3,
    recovery_timeout=30.0,
    success_threshold=1,
)

mcp_circuit_breaker = CircuitBreaker(
    name="mcp",
    failure_threshold=5,
    recovery_timeout=20.0,
    success_threshold=1,
)


def get_all_circuit_breakers() -> list[CircuitBreaker]:
    """Get all registered circuit breakers for health monitoring."""
    return [dgt_circuit_breaker, mcp_circuit_breaker]
