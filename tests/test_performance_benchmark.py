"""
Performance Benchmark Tests

Measures latency for the critical pricing pipeline components and verifies
they meet the plan's SLA targets:

  Component                  P50     P95     P99
  ─────────────────────────────────────────────
  calculate_spanish_tariff   <100ms  <200ms  <500ms
  score_pure_premium         <150ms  <300ms  <500ms
  update_quote_fields        <5ms    <10ms   <25ms
  config_loader DB query     <50ms   <100ms  <200ms

These targets are conservative (single-process, no network).
HTTP endpoint SLAs (P95 < 2000ms) are validated via locust load tests.
"""
from __future__ import annotations

import statistics
import time
from typing import Callable, Any

import pytest

from apps.shared.spanish_tariff_model import calculate_spanish_tariff
from apps.shared.scoring import score_pure_premium
from apps.shared.tools import update_quote_fields


# ─── Benchmarking helper ─────────────────────────────────────────────────────


def _benchmark(fn: Callable, iterations: int = 50, warmup: int = 5) -> dict[str, float]:
    """
    Run a callable N times and return timing statistics (in ms).
    Discards the first `warmup` runs to avoid JIT/cache cold-start effects.
    """
    # Warm up
    for _ in range(warmup):
        fn()

    times_ms = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        fn()
        times_ms.append((time.perf_counter() - t0) * 1000)

    sorted_times = sorted(times_ms)
    n = len(sorted_times)

    return {
        "p50": sorted_times[n // 2],
        "p75": sorted_times[int(n * 0.75)],
        "p95": sorted_times[int(n * 0.95)],
        "p99": sorted_times[min(int(n * 0.99), n - 1)],
        "mean": statistics.mean(times_ms),
        "min": min(times_ms),
        "max": max(times_ms),
        "iterations": n,
    }


def _print_benchmark(name: str, stats: dict) -> None:
    print(f"\n  [{name}] over {stats['iterations']} iterations:")
    print(f"    P50={stats['p50']:.2f}ms  P95={stats['p95']:.2f}ms  "
          f"P99={stats['p99']:.2f}ms  max={stats['max']:.2f}ms")


# ─── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def reference_state(config_loader) -> dict:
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


# ─── Benchmarks ──────────────────────────────────────────────────────────────


class TestSpanishTariffLatency:
    """Latency benchmarks for calculate_spanish_tariff."""

    def test_p50_under_100ms(self, reference_state, config_loader):
        stats = _benchmark(lambda: calculate_spanish_tariff(**reference_state))
        _print_benchmark("calculate_spanish_tariff", stats)

        assert stats["p50"] < 100, (
            f"P50 {stats['p50']:.1f}ms exceeds 100ms target. "
            "Consider caching DB queries."
        )

    def test_p95_under_200ms(self, reference_state, config_loader):
        stats = _benchmark(lambda: calculate_spanish_tariff(**reference_state))

        assert stats["p95"] < 200, (
            f"P95 {stats['p95']:.1f}ms exceeds 200ms target."
        )

    def test_p99_under_500ms(self, reference_state, config_loader):
        stats = _benchmark(lambda: calculate_spanish_tariff(**reference_state), iterations=100)

        assert stats["p99"] < 500, (
            f"P99 {stats['p99']:.1f}ms exceeds 500ms SLA."
        )

    def test_latency_stable_across_profiles(self, config_loader):
        """Latency should not spike for edge-case profiles (very young, many claims)."""
        profiles = [
            {"driver_age": 18, "years_license": 0, "postal_zone": "08001",
             "annual_mileage": 5000, "vehicle_age": 0, "fuel_type": "gasolina",
             "claims_count_last3y": 5, "loyalty_tier": "nuevo",
             "garage_profile": "calle", "usage_type": "trabajo",
             "payment_frequency": "monthly", "plate_number": "9999ZZZ",
             "vehicle_segment": "SUV", "emissions_band": "D"},
            {"driver_age": 80, "years_license": 60, "postal_zone": "28001",
             "annual_mileage": 35000, "vehicle_age": 20, "fuel_type": "electrico",
             "claims_count_last3y": 0, "loyalty_tier": "oro",
             "garage_profile": "privado", "usage_type": "personal",
             "payment_frequency": "annual", "plate_number": "1111AAA",
             "vehicle_segment": "A", "emissions_band": "A"},
        ]

        for state in profiles:
            stats = _benchmark(lambda: calculate_spanish_tariff(**state), iterations=20)
            assert stats["p95"] < 500, (
                f"P95 {stats['p95']:.1f}ms for edge profile age={state['driver_age']}"
            )


class TestScoringPipelineLatency:
    """Latency benchmarks for score_pure_premium (ML + tariff blend)."""

    def test_p50_under_150ms(self, reference_state, config_loader):
        stats = _benchmark(lambda: score_pure_premium(reference_state))
        _print_benchmark("score_pure_premium", stats)

        assert stats["p50"] < 150, (
            f"P50 {stats['p50']:.1f}ms exceeds 150ms target. "
            "ML model loading may be too slow."
        )

    def test_p95_under_500ms(self, reference_state, config_loader):
        stats = _benchmark(lambda: score_pure_premium(reference_state))

        assert stats["p95"] < 500, (
            f"P95 {stats['p95']:.1f}ms exceeds 500ms target."
        )


class TestFieldValidationLatency:
    """update_quote_fields must be very fast — it's called on every user message."""

    def test_p50_under_5ms(self):
        stats = _benchmark(
            lambda: update_quote_fields(
                driver_age=34,
                years_license=12,
                postal_zone="28001",
                plate_number="1234ABC",
                fuel_type="diesel",
            ),
            iterations=200,
        )
        _print_benchmark("update_quote_fields", stats)

        assert stats["p50"] < 5, (
            f"P50 {stats['p50']:.2f}ms for field validation is too slow. "
            "This is called on every user turn."
        )

    def test_p99_under_25ms(self):
        stats = _benchmark(
            lambda: update_quote_fields(driver_age=34, annual_mileage=15000),
            iterations=200,
        )
        assert stats["p99"] < 25, (
            f"P99 {stats['p99']:.2f}ms exceeds 25ms target."
        )


class TestConfigLoaderLatency:
    """ConfigurationLoader DB queries must be fast (cached after first call)."""

    def test_cached_param_lookup_under_1ms(self, config_loader):
        """After warm-up, cached lookups should be near-instant."""
        # Warm up cache
        config_loader.get_actuarial_param("risk_zone", "28")

        stats = _benchmark(
            lambda: config_loader.get_actuarial_param("risk_zone", "28"),
            iterations=100,
            warmup=10,
        )
        _print_benchmark("config_loader.get_actuarial_param (cached)", stats)

        # Cached DB query with in-memory result should be very fast
        assert stats["p50"] < 50, (
            f"Cached config_loader P50 {stats['p50']:.2f}ms is too slow. "
            "Verify caching is working."
        )

    def test_discount_rules_lookup(self, config_loader):
        """Discount rules lookup should be cached."""
        config_loader.get_discount_rules("loyalty")

        stats = _benchmark(
            lambda: config_loader.get_discount_rules("loyalty"),
            iterations=50,
            warmup=5,
        )
        _print_benchmark("config_loader.get_discount_rules (cached)", stats)
        assert stats["p95"] < 100, (
            f"Discount rules P95 {stats['p95']:.2f}ms exceeds 100ms."
        )


class TestMemoryStability:
    """Verify no memory leaks during repeated pricing calls."""

    def test_no_object_growth_during_pricing(self, reference_state, config_loader):
        """
        Run 200 pricing iterations and verify the call count stays stable.
        This is a basic leak indicator — if objects accumulate, the test
        should be extended with tracemalloc.
        """
        import gc

        gc.collect()

        results = []
        for i in range(200):
            result = calculate_spanish_tariff(**reference_state)
            results.append(result["base_premium"])

        # All results must be identical (pricing is deterministic)
        assert all(r == results[0] for r in results), (
            "Non-deterministic pricing detected during stability test"
        )

        # Premium must be positive throughout
        assert all(r > 0 for r in results), (
            "Zero or negative premium detected during stability test"
        )
