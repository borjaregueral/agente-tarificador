from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

import httpx

from apps.shared.config import CONFIG, RetryPolicy
from apps.shared.input_parser import normalize_plate
from apps.shared.circuit_breaker import (
    CircuitOpenError,
    dgt_circuit_breaker,
    mcp_circuit_breaker,
)

logger = logging.getLogger(__name__)


@dataclass
class DGTResponse:
    plate_number: str
    brand: str
    model: str
    segment: str
    emissions_band: str


async def _with_retries(coro_factory, retries: RetryPolicy) -> Any:
    last_exc: Exception | None = None
    for attempt in range(retries.max_attempts):
        try:
            return await coro_factory()
        except Exception as exc:
            last_exc = exc
            if attempt < retries.max_attempts - 1:
                await asyncio.sleep(retries.base_delay_ms / 1000)
    raise last_exc or RuntimeError("retry failed")


async def _fetch_dgt_inner(
    plate_number: str, base_url: str, delay_ms: int | None = None
) -> DGTResponse:
    """Inner DGT fetch without circuit breaker (used by the breaker)."""
    plate_number = normalize_plate(plate_number)
    async with httpx.AsyncClient(timeout=CONFIG.deps.dgt_timeout_ms / 1000) as client:
        async def _call():
            params = {"delay_ms": delay_ms} if delay_ms else None
            resp = await client.get(f"{base_url}/dgt/{plate_number}", params=params)
            resp.raise_for_status()
            data = resp.json()
            return DGTResponse(
                plate_number=plate_number,
                brand=data["brand"],
                model=data["model"],
                segment=data["segment"],
                emissions_band=data["emissions_band"],
            )

        return await _with_retries(_call, CONFIG.retries)


async def fetch_dgt(
    plate_number: str, base_url: str, delay_ms: int | None = None
) -> DGTResponse:
    """
    Fetch vehicle data from DGT with circuit breaker protection.

    If the DGT service is down (circuit open), raises CircuitOpenError
    so callers can use fallback data.
    """
    return await dgt_circuit_breaker.call(
        _fetch_dgt_inner, plate_number, base_url, delay_ms
    )


async def _fetch_mcp_inner(
    model: str, payload: dict[str, Any], base_url: str, delay_ms: int | None = None
) -> dict[str, Any]:
    """Inner MCP fetch without circuit breaker."""
    async with httpx.AsyncClient(timeout=CONFIG.deps.mcp_timeout_ms / 1000) as client:
        async def _call():
            params = {"delay_ms": delay_ms} if delay_ms else None
            resp = await client.post(f"{base_url}/mcp/{model}", json=payload, params=params)
            resp.raise_for_status()
            return resp.json()

        return await _with_retries(_call, CONFIG.retries)


async def fetch_mcp(
    model: str, payload: dict[str, Any], base_url: str, delay_ms: int | None = None
) -> dict[str, Any]:
    """
    Fetch MCP risk score with circuit breaker protection.

    If the MCP service is down (circuit open), raises CircuitOpenError
    so callers can use fallback scoring.
    """
    return await mcp_circuit_breaker.call(
        _fetch_mcp_inner, model, payload, base_url, delay_ms
    )
