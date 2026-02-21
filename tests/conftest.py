"""
Pytest fixtures shared across all test modules.

Provides:
- db_engine: SQLAlchemy engine connected to test DB
- config_loader: Initialized ConfigurationLoader (session-scoped)
- complete_state: Full valid session state dict
- pricing_result: Cached spanish_tariff result for baseline comparisons
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).parent.parent))

from apps.shared.config import CONFIG
from apps.shared.config_loader import init_config_loader, ConfigurationLoader
from apps.shared.spanish_tariff_model import calculate_spanish_tariff


# ─── Session-scoped fixtures (created once per test run) ─────────────────────


@pytest.fixture(scope="session")
def db_engine():
    """SQLAlchemy engine for the tarificador database."""
    engine = create_engine(CONFIG.event_store_dsn)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def config_loader(db_engine) -> ConfigurationLoader:
    """Initialized ConfigurationLoader, shared for all tests."""
    return init_config_loader(db_engine)


# ─── Function-scoped fixtures ────────────────────────────────────────────────


@pytest.fixture
def complete_state() -> dict:
    """A fully populated session state with all required fields."""
    return {
        "driver_age": 34,
        "years_license": 12,
        "postal_zone": "28001",
        "annual_mileage": 15000,
        "vehicle_age": 3,
        "fuel_type": "diesel",
        "claims_count_last3y": 0,
        "loyalty_tier": "oro",
        "garage_profile": "privado",
        "usage_type": "personal",
        "payment_frequency": "annual",
        "plate_number": "1234ABC",
        "vehicle_segment": "C",
        "emissions_band": "B",
    }


@pytest.fixture(scope="session")
def baseline_pricing_result(config_loader) -> dict:
    """
    Baseline pricing result for the reference profile.
    Session-scoped so it's computed once and reused for comparisons.
    """
    state = {
        "driver_age": 34,
        "years_license": 12,
        "postal_zone": "28001",
        "annual_mileage": 15000,
        "vehicle_age": 3,
        "fuel_type": "diesel",
        "claims_count_last3y": 0,
        "loyalty_tier": "oro",
        "garage_profile": "privado",
        "usage_type": "personal",
        "payment_frequency": "annual",
        "plate_number": "1234ABC",
        "vehicle_segment": "C",
        "emissions_band": "B",
    }
    return calculate_spanish_tariff(**state)


@pytest.fixture
def young_driver_state(complete_state) -> dict:
    """High-risk young driver profile."""
    return {**complete_state, "driver_age": 18, "years_license": 0, "claims_count_last3y": 0}


@pytest.fixture
def experienced_driver_state(complete_state) -> dict:
    """Low-risk experienced driver profile."""
    return {**complete_state, "driver_age": 55, "years_license": 35, "claims_count_last3y": 0}


@pytest.fixture
def high_claims_state(complete_state) -> dict:
    """Driver with 4 claims in 3 years."""
    return {**complete_state, "claims_count_last3y": 4}
