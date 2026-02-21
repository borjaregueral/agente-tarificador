"""
Pricing Regression Tests

Generates a synthetic test corpus covering all risk dimensions, runs the
pricing pipeline, and verifies:
  1. Determinism — same inputs always produce the same output (±0.00 EUR)
  2. Monotonic risk ordering — higher-risk profiles always pay more
  3. Regulatory minimums — all outputs satisfy DGSFP constraints
  4. Parity — a second run matches the first within ±0.01 EUR

The corpus covers:
  - 6 age bands × 2 license tiers × 3 zone prefixes × 3 vehicle segments
  - × 4 fuel types × 6 claims counts × 2 mileage tiers × 3 garage profiles
  = 7,776 combinations (we sample 100 uniformly for speed)
"""
from __future__ import annotations

import hashlib
import itertools
import json
import random
import time
from typing import Any

import pytest

from apps.shared.spanish_tariff_model import calculate_spanish_tariff


# ─── Corpus definition ───────────────────────────────────────────────────────

AGE_BANDS = [18, 22, 28, 45, 60, 75]
LICENSE_YEARS = [0, 15]
POSTAL_PREFIXES = ["28", "08", "46"]  # Madrid, Barcelona, Valencia
VEHICLE_SEGMENTS = ["A", "C", "SUV"]
FUEL_TYPES = ["gasolina", "diesel", "hibrido", "electrico"]
CLAIMS_COUNTS = [0, 1, 2, 3, 4, 5]
ANNUAL_MILEAGES = [8000, 22000]
GARAGE_PROFILES = ["calle", "comunitario", "privado"]
USAGE_TYPES = ["personal"]
PAYMENT_FREQS = ["annual"]
VEHICLE_AGES = [3]
EMISSIONS_BANDS = ["B"]


def _make_state(
    driver_age: int,
    years_license: int,
    postal_prefix: str,
    segment: str,
    fuel: str,
    claims: int,
    mileage: int,
    garage: str,
    usage: str = "personal",
    payment: str = "annual",
    vehicle_age: int = 3,
) -> dict[str, Any]:
    """Build a complete session state from individual dimensions."""
    # Clamp years_license to driver experience
    max_license = max(0, driver_age - 18)
    actual_license = min(years_license, max_license)

    return {
        "driver_age": driver_age,
        "years_license": actual_license,
        "postal_zone": f"{postal_prefix}001",
        "annual_mileage": mileage,
        "vehicle_age": vehicle_age,
        "fuel_type": fuel,
        "claims_count_last3y": claims,
        "loyalty_tier": "nuevo",
        "garage_profile": garage,
        "usage_type": usage,
        "payment_frequency": payment,
        "plate_number": "1234ABC",
        "vehicle_segment": segment,
        "emissions_band": EMISSIONS_BANDS[0],
    }


def _state_key(state: dict) -> str:
    """Deterministic hash key for a state dict."""
    serialized = json.dumps(state, sort_keys=True)
    return hashlib.md5(serialized.encode()).hexdigest()[:8]


def _build_full_corpus() -> list[dict]:
    all_combinations = list(itertools.product(
        AGE_BANDS,
        LICENSE_YEARS,
        POSTAL_PREFIXES,
        VEHICLE_SEGMENTS,
        FUEL_TYPES,
        CLAIMS_COUNTS,
        ANNUAL_MILEAGES,
        GARAGE_PROFILES,
    ))
    return [
        _make_state(age, lic, zone, seg, fuel, claims, mileage, garage)
        for age, lic, zone, seg, fuel, claims, mileage, garage in all_combinations
    ]


def _sample_corpus(n: int = 100, seed: int = 42) -> list[dict]:
    """Reproducible random sample from the full corpus."""
    rng = random.Random(seed)
    corpus = _build_full_corpus()
    return rng.sample(corpus, min(n, len(corpus)))


# ─── Tests ───────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def corpus(config_loader) -> list[dict]:
    """100 reproducibly sampled quote profiles."""
    return _sample_corpus(100)


@pytest.fixture(scope="module")
def first_pass_results(corpus, config_loader) -> dict[str, float]:
    """
    First-pass pricing for all 100 profiles.
    Returns {state_key: base_premium}.
    """
    results = {}
    for state in corpus:
        key = _state_key(state)
        result = calculate_spanish_tariff(**state)
        results[key] = result["base_premium"]
    return results


class TestDeterminism:
    """Same inputs must always produce identical outputs."""

    def test_second_run_matches_first(self, corpus, first_pass_results, config_loader):
        """Run all 100 profiles again and verify parity within ±0.01 EUR."""
        mismatches = []
        for state in corpus:
            key = _state_key(state)
            result = calculate_spanish_tariff(**state)
            premium_2 = result["base_premium"]
            premium_1 = first_pass_results[key]

            diff = abs(premium_1 - premium_2)
            if diff > 0.01:
                mismatches.append(
                    f"key={key} run1={premium_1:.4f} run2={premium_2:.4f} diff={diff:.4f}"
                )

        assert len(mismatches) == 0, (
            f"Non-deterministic pricing on {len(mismatches)} profiles:\n"
            + "\n".join(mismatches[:5])
        )

    def test_single_profile_repeated(self, config_loader):
        """Single profile run 10 times must produce identical results."""
        state = _make_state(34, 12, "28", "C", "diesel", 0, 15000, "privado")
        premiums = [calculate_spanish_tariff(**state)["base_premium"] for _ in range(10)]
        assert all(p == premiums[0] for p in premiums), (
            f"Non-deterministic result: {premiums}"
        )


class TestMonotonicRiskOrdering:
    """Higher-risk profiles must always produce higher premiums."""

    def test_young_pays_more_than_experienced(self, config_loader):
        """18yo with 0 years license > 45yo with 25 years license."""
        base = {"postal_zone": "28001", "annual_mileage": 15000, "vehicle_age": 3,
                "fuel_type": "diesel", "claims_count_last3y": 0, "loyalty_tier": "nuevo",
                "garage_profile": "privado", "usage_type": "personal",
                "payment_frequency": "annual", "plate_number": "1234ABC",
                "vehicle_segment": "C", "emissions_band": "B"}

        young = calculate_spanish_tariff(**{**base, "driver_age": 18, "years_license": 0})
        experienced = calculate_spanish_tariff(**{**base, "driver_age": 45, "years_license": 25})

        assert young["base_premium"] > experienced["base_premium"], (
            f"Young ({young['base_premium']:.2f}) should pay more than "
            f"experienced ({experienced['base_premium']:.2f})"
        )

    def test_more_claims_higher_premium(self, config_loader):
        """0 claims < 1 claim < 3 claims (monotonically increasing)."""
        base = {"driver_age": 34, "years_license": 12, "postal_zone": "28001",
                "annual_mileage": 15000, "vehicle_age": 3, "fuel_type": "diesel",
                "loyalty_tier": "nuevo", "garage_profile": "privado",
                "usage_type": "personal", "payment_frequency": "annual",
                "plate_number": "1234ABC", "vehicle_segment": "C", "emissions_band": "B"}

        premiums = {
            c: calculate_spanish_tariff(**{**base, "claims_count_last3y": c})["base_premium"]
            for c in [0, 1, 2, 3]
        }

        assert premiums[0] < premiums[1], f"0 claims not < 1 claim: {premiums}"
        assert premiums[1] < premiums[2], f"1 claim not < 2 claims: {premiums}"
        assert premiums[2] <= premiums[3], f"2 claims not <= 3 claims: {premiums}"

    def test_high_mileage_higher_premium(self, config_loader):
        """30,000+ km/year should cost more than under 5,000 km/year."""
        base = {"driver_age": 34, "years_license": 12, "postal_zone": "28001",
                "vehicle_age": 3, "fuel_type": "diesel", "claims_count_last3y": 0,
                "loyalty_tier": "nuevo", "garage_profile": "privado",
                "usage_type": "personal", "payment_frequency": "annual",
                "plate_number": "1234ABC", "vehicle_segment": "C", "emissions_band": "B"}

        low_mileage = calculate_spanish_tariff(**{**base, "annual_mileage": 3000})
        high_mileage = calculate_spanish_tariff(**{**base, "annual_mileage": 35000})

        assert high_mileage["base_premium"] > low_mileage["base_premium"], (
            f"High mileage ({high_mileage['base_premium']:.2f}) should cost more "
            f"than low mileage ({low_mileage['base_premium']:.2f})"
        )

    def test_street_parking_higher_than_private_garage(self, config_loader):
        """Street parking (calle) is riskier than private garage (privado)."""
        base = {"driver_age": 34, "years_license": 12, "postal_zone": "28001",
                "annual_mileage": 15000, "vehicle_age": 3, "fuel_type": "diesel",
                "claims_count_last3y": 0, "loyalty_tier": "nuevo",
                "usage_type": "personal", "payment_frequency": "annual",
                "plate_number": "1234ABC", "vehicle_segment": "C", "emissions_band": "B"}

        street = calculate_spanish_tariff(**{**base, "garage_profile": "calle"})
        private = calculate_spanish_tariff(**{**base, "garage_profile": "privado"})

        assert street["base_premium"] > private["base_premium"], (
            f"Street parking ({street['base_premium']:.2f}) should cost more "
            f"than private garage ({private['base_premium']:.2f})"
        )

    def test_suv_higher_than_small_car(self, config_loader):
        """SUV segment should produce higher premium than segment A."""
        base = {"driver_age": 34, "years_license": 12, "postal_zone": "28001",
                "annual_mileage": 15000, "vehicle_age": 3, "fuel_type": "gasolina",
                "claims_count_last3y": 0, "loyalty_tier": "nuevo",
                "garage_profile": "privado", "usage_type": "personal",
                "payment_frequency": "annual", "plate_number": "1234ABC",
                "emissions_band": "B"}

        suv = calculate_spanish_tariff(**{**base, "vehicle_segment": "SUV"})
        small = calculate_spanish_tariff(**{**base, "vehicle_segment": "A"})

        assert suv["base_premium"] > small["base_premium"], (
            f"SUV ({suv['base_premium']:.2f}) should cost more than "
            f"small car ({small['base_premium']:.2f})"
        )


class TestRegulatoryCompliance:
    """All pricing outputs must satisfy DGSFP constraints."""

    def test_all_corpus_profiles_are_compliant(self, corpus, config_loader):
        """Every sampled profile must pass DGSFP compliance checks."""
        non_compliant = []
        for state in corpus:
            result = calculate_spanish_tariff(**state)
            compliance = result.get("regulatory_compliance", {})

            issues = []
            if not compliance.get("dgsfp_compliant", False):
                issues.append("dgsfp_compliant=False")
            if not compliance.get("minimum_premium_met", False):
                issues.append("minimum_premium_met=False")
            if not compliance.get("surcharge_limit_respected", False):
                issues.append("surcharge_limit_respected=False")

            if issues:
                non_compliant.append(
                    f"age={state['driver_age']}, claims={state['claims_count_last3y']}, "
                    f"zone={state['postal_zone']}: {', '.join(issues)}"
                )

        assert len(non_compliant) == 0, (
            f"{len(non_compliant)} non-compliant profiles:\n"
            + "\n".join(non_compliant[:5])
        )

    def test_minimum_premium_enforced(self, config_loader):
        """Minimum premium is enforced even for the best-risk profiles."""
        from apps.shared.config_loader import get_config_loader
        loader = get_config_loader()
        min_rc = loader.get_regulatory_constraint("spain", "min_premium_rc")

        # Best-risk profile: experienced driver, no claims, private garage, electric
        best_state = {
            "driver_age": 45, "years_license": 25, "postal_zone": "46001",
            "annual_mileage": 8000, "vehicle_age": 3, "fuel_type": "electrico",
            "claims_count_last3y": 0, "loyalty_tier": "oro",
            "garage_profile": "privado", "usage_type": "personal",
            "payment_frequency": "annual", "plate_number": "1234ABC",
            "vehicle_segment": "A", "emissions_band": "A",
        }
        result = calculate_spanish_tariff(**best_state)
        assert result["base_premium"] >= min_rc, (
            f"Best-risk premium {result['base_premium']:.2f} is below "
            f"regulatory minimum {min_rc:.2f}"
        )


class TestPricingBreakdown:
    """Verify that breakdown factors are within expected ranges."""

    def test_breakdown_factors_are_in_valid_range(self, corpus, config_loader):
        """All risk multipliers in the breakdown must be positive and bounded."""
        FACTOR_BOUNDS = {
            "driver_risk_factor": (0.5, 3.0),
            "zone_risk_factor": (0.7, 1.5),
            "segment_risk_factor": (0.7, 1.5),
            "fuel_environmental_bonus": (0.8, 1.2),
            "claims_impact_factor": (0.8, 1.8),
            "mileage_risk_factor": (0.85, 1.4),
            "vehicle_age_factor": (0.9, 1.3),
            "garage_security_factor": (0.9, 1.2),
            "usage_risk_factor": (0.9, 1.2),
        }

        violations = []
        for state in corpus[:20]:  # Check subset for speed
            result = calculate_spanish_tariff(**state)
            breakdown = result.get("breakdown", {})

            for factor_name, (lo, hi) in FACTOR_BOUNDS.items():
                value = breakdown.get(factor_name)
                if value is not None and not (lo <= value <= hi):
                    violations.append(
                        f"{factor_name}={value:.4f} outside [{lo},{hi}] "
                        f"for age={state['driver_age']}"
                    )

        assert len(violations) == 0, (
            f"Factor bound violations:\n" + "\n".join(violations)
        )

    def test_all_required_breakdown_fields_present(self, complete_state, config_loader):
        """Breakdown must contain all expected keys."""
        result = calculate_spanish_tariff(**complete_state)
        breakdown = result.get("breakdown", {})

        required_keys = [
            "base_technical",
            "driver_risk_factor",
            "zone_risk_factor",
            "segment_risk_factor",
            "claims_impact_factor",
            "final_premium",
        ]
        for key in required_keys:
            assert key in breakdown, (
                f"Missing breakdown key '{key}'. Present: {list(breakdown.keys())}"
            )
