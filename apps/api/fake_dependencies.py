from __future__ import annotations

import random
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from apps.shared.config_loader import get_config_loader


router = APIRouter()


def get_stub_config(service_name: str) -> dict[str, Any]:
    """
    Get stub configuration from database.
    Loads delay_ms and return_values from service_endpoints.stub_config.
    """
    try:
        config = get_config_loader()
        endpoint_config = config.get_service_endpoint(service_name)
        return endpoint_config.get('stub_config', {})
    except Exception:
        # Fallback if config not available
        return {}


@router.get("/dgt/{plate_number}")
def fake_dgt(plate_number: str, delay_ms: int | None = None) -> dict[str, Any]:
    """
    Fake DGT service with database-driven stub configuration.

    Stub behavior is configured in service_endpoints.stub_config:
    - delay_ms: Simulated response latency
    - vehicle_segments: Possible vehicle segments
    - emissions_bands: Possible emissions bands
    - default_brand, default_model: Default vehicle data
    """
    # Load stub configuration from database
    stub_config = get_stub_config('dgt')

    # Use provided delay_ms or fall back to config
    actual_delay_ms = delay_ms if delay_ms is not None else stub_config.get('delay_ms', 80)
    time.sleep(actual_delay_ms / 1000)

    # Simulate failure for testing
    if plate_number.lower().startswith("fail"):
        raise HTTPException(status_code=503, detail="DGT unavailable")

    # Use configured values or defaults
    vehicle_segments = stub_config.get('vehicle_segments', ["C", "B", "SUV"])
    emissions_bands = stub_config.get('emissions_bands', ["A", "B", "C", "D"])
    default_brand = stub_config.get('default_brand', "Seat")
    default_model = stub_config.get('default_model', "Leon")

    return {
        "plate_number": plate_number,
        "brand": default_brand,
        "model": default_model,
        "segment": random.choice(vehicle_segments),
        "emissions_band": random.choice(emissions_bands),
    }


@router.post("/mcp/{model_name}")
def fake_mcp(model_name: str, payload: dict[str, Any], delay_ms: int | None = None) -> dict[str, Any]:
    """
    Fake MCP service with database-driven stub configuration.

    Stub behavior is configured in service_endpoints.stub_config:
    - delay_ms: Simulated response latency
    - score_range: [min, max] for random score generation
    - stub_version: Version string returned
    """
    # Load stub configuration from database
    stub_config = get_stub_config('mcp')

    # Use provided delay_ms or fall back to config
    actual_delay_ms = delay_ms if delay_ms is not None else stub_config.get('delay_ms', 90)
    time.sleep(actual_delay_ms / 1000)

    # Simulate failure for testing
    if payload.get("force_mcp_fail"):
        raise HTTPException(status_code=503, detail="MCP unavailable")

    # Use configured score range or defaults
    score_range = stub_config.get('score_range', [0.0, 1.7])
    stub_version = stub_config.get('stub_version', 'fake-1')

    # Generate deterministic but varied scores based on model name
    seed = abs(hash(model_name)) % 100
    score = score_range[0] + (seed / 100.0) * (score_range[1] - score_range[0])

    return {"model": model_name, "score": round(score, 2), "version": stub_version}
