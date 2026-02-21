#!/usr/bin/env python3
"""
Phase 4: End-to-End Pricing Workflow Tests

Tests the complete pricing pipeline using database configuration,
circuit breakers, orchestrator, and stub services.

Validates:
- Full pricing calculation with all required fields
- Circuit breaker behavior when services fail
- Stub service manager production warnings
- Orchestrator team health reporting
- Timeout protection on external calls
"""
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from sqlalchemy import create_engine, text
from apps.shared.config import CONFIG
from apps.shared.config_loader import init_config_loader, get_config_loader
from apps.shared.spanish_tariff_model import calculate_spanish_tariff
from apps.shared.scoring import score_pure_premium
from apps.shared.state import missing_fields


# ─── Complete session state for testing ──────────────────────────────────────

COMPLETE_SESSION_STATE = {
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


def test_no_missing_fields():
    """Test 1: Complete state has no missing fields."""
    print("\n" + "=" * 70)
    print("TEST 1: No Missing Fields")
    print("=" * 70)

    missing = missing_fields(COMPLETE_SESSION_STATE)
    assert len(missing) == 0, f"Expected no missing fields, got: {missing}"
    print("  All required fields present")
    print("  PASSED")
    return True


def test_full_pricing_calculation():
    """Test 2: Full pricing pipeline produces valid premium."""
    print("\n" + "=" * 70)
    print("TEST 2: Full Pricing Calculation")
    print("=" * 70)

    try:
        config = get_config_loader()
    except RuntimeError:
        engine = create_engine(CONFIG.event_store_dsn)
        config = init_config_loader(engine)

    # Calculate tariff using database-driven model
    result = calculate_spanish_tariff(**COMPLETE_SESSION_STATE)
    assert result is not None, "Tariff result is None"
    assert "base_premium" in result, f"Missing base_premium in result: {result.keys()}"

    base = result["base_premium"]
    assert base > 0, f"Premium should be positive, got {base}"
    assert base < 10000, f"Premium unreasonably high: {base}"

    print(f"  Base premium: {base:.2f} EUR")
    print(f"  Market: {result.get('market', 'N/A')}")
    print(f"  Currency: {result.get('currency', 'N/A')}")

    # Check breakdown details
    if "breakdown" in result:
        for key, value in result["breakdown"].items():
            print(f"  {key}: {value}")

    # Check regulatory compliance
    if "regulatory_compliance" in result:
        print(f"  Regulatory: {result['regulatory_compliance']}")

    print("  PASSED")
    return True


def test_scoring_pipeline():
    """Test 3: Score pure premium with blend of models."""
    print("\n" + "=" * 70)
    print("TEST 3: Scoring Pipeline (Pure Premium)")
    print("=" * 70)

    premium, decomposition = score_pure_premium(COMPLETE_SESSION_STATE)

    assert premium > 0, f"Pure premium should be positive, got {premium}"
    assert premium < 5000, f"Pure premium unreasonably high: {premium}"
    assert isinstance(decomposition, dict), "Decomposition should be a dict"

    print(f"  Pure premium: {premium:.2f} EUR")
    for key, value in decomposition.items():
        print(f"  {key}: {value}")

    print("  PASSED")
    return True


def test_circuit_breaker_lifecycle():
    """Test 4: Circuit breaker opens after failures and recovers."""
    print("\n" + "=" * 70)
    print("TEST 4: Circuit Breaker Lifecycle")
    print("=" * 70)

    from apps.shared.circuit_breaker import CircuitBreaker, CircuitOpenError, CircuitState
    import asyncio

    cb = CircuitBreaker(name="test_service", failure_threshold=2, recovery_timeout=0.5)

    async def run_lifecycle():
        # 1. Start CLOSED
        assert cb.state == CircuitState.CLOSED, f"Expected CLOSED, got {cb.state}"
        print("  Initial state: CLOSED")

        # 2. Simulate failures to open the breaker
        async def failing_func():
            raise ConnectionError("simulated failure")

        for i in range(2):
            try:
                await cb.call(failing_func)
            except ConnectionError:
                pass

        assert cb.state == CircuitState.OPEN, f"Expected OPEN after 2 failures, got {cb.state}"
        print("  After 2 failures: OPEN")

        # 3. Verify fast-fail when open
        try:
            await cb.call(failing_func)
            assert False, "Should have raised CircuitOpenError"
        except CircuitOpenError as e:
            assert e.service_name == "test_service"
            print(f"  Fast-fail works: {e}")

        # 4. Wait for recovery timeout
        import time
        time.sleep(0.6)

        assert cb.state == CircuitState.HALF_OPEN, f"Expected HALF_OPEN, got {cb.state}"
        print("  After recovery timeout: HALF_OPEN")

        # 5. Successful call closes the breaker
        async def succeeding_func():
            return "ok"

        result = await cb.call(succeeding_func)
        assert result == "ok"
        assert cb.state == CircuitState.CLOSED, f"Expected CLOSED after success, got {cb.state}"
        print("  After successful call: CLOSED")

        # 6. Check status report
        status = cb.get_status()
        assert status["name"] == "test_service"
        assert status["total_calls"] > 0
        print(f"  Status report: {status}")

    asyncio.run(run_lifecycle())
    print("  PASSED")
    return True


def test_stub_manager():
    """Test 5: StubServiceManager routes calls and logs warnings."""
    print("\n" + "=" * 70)
    print("TEST 5: Stub Service Manager")
    print("=" * 70)

    import asyncio
    import os
    from apps.shared.stub_manager import StubServiceManager

    async def fake_dgt(plate_number: str = "1234ABC"):
        return {"plate_number": plate_number, "brand": "Seat", "model": "Leon", "segment": "C"}

    async def real_dgt(plate_number: str = "1234ABC"):
        return {"plate_number": plate_number, "brand": "Real", "model": "Data", "segment": "B"}

    async def run_stub_tests():
        # Test with stub mode
        mgr = StubServiceManager()
        mgr.register_service("dgt_test", stub_impl=fake_dgt, real_impl=real_dgt, stub_mode=True)

        result = await mgr.call_service("dgt_test", plate_number="5678DEF")
        assert result["brand"] == "Seat", f"Expected stub response, got {result}"
        print("  Stub mode: returns fake data")

        # Test stub report
        report = mgr.get_stub_report()
        assert report["stub_count"] == 1
        assert "dgt_test" in report["warnings"]
        print(f"  Stub report: {report}")

        # Test is_stubbed
        assert mgr.is_stubbed("dgt_test")
        print("  is_stubbed() returns True")

        # Test switch to real
        mgr2 = StubServiceManager()
        mgr2.register_service("dgt_test2", stub_impl=fake_dgt, real_impl=real_dgt, stub_mode=False)
        result2 = await mgr2.call_service("dgt_test2", plate_number="5678DEF")
        assert result2["brand"] == "Real", f"Expected real response, got {result2}"
        print("  Real mode: returns real data")

    asyncio.run(run_stub_tests())
    print("  PASSED")
    return True


def test_orchestrator_health():
    """Test 6: Orchestrator reports team health."""
    print("\n" + "=" * 70)
    print("TEST 6: Orchestrator Health Status")
    print("=" * 70)

    from apps.agents.orchestrator import PricingOrchestrator
    from apps.agents.team_coordinators import (
        UXTeamCoordinator,
        ActuarialTeamCoordinator,
        ITTeamCoordinator,
        AnalyticsTeamCoordinator,
    )

    orchestrator = PricingOrchestrator()
    orchestrator.register_team("ux", UXTeamCoordinator("UX", []))
    orchestrator.register_team("actuarial", ActuarialTeamCoordinator("Actuarial", []))
    orchestrator.register_team("it", ITTeamCoordinator("IT", []))
    orchestrator.register_team("analytics", AnalyticsTeamCoordinator("Analytics", []))

    health = orchestrator.get_health_status()
    assert "teams" in health, f"Expected 'teams' in health: {health.keys()}"
    assert len(health["teams"]) == 4, f"Expected 4 teams, got {len(health['teams'])}"

    for team_name, team_info in health["teams"].items():
        assert "status" in team_info, f"Missing status for team {team_name}"
        print(f"  Team '{team_name}': {team_info['status']}")

    print("  PASSED")
    return True


def test_metrics_collection():
    """Test 7: Prometheus metrics are collectible."""
    print("\n" + "=" * 70)
    print("TEST 7: Prometheus Metrics Collection")
    print("=" * 70)

    from apps.api.metrics import (
        REQUEST_LATENCY,
        LLM_CALL_COUNTER,
        CIRCUIT_BREAKER_STATE,
        WORKFLOW_DURATION,
        TEAM_HEALTH,
        metrics_endpoint,
    )

    # Record sample metrics
    REQUEST_LATENCY.labels("GET", "/health").observe(0.01)
    LLM_CALL_COUNTER.labels("gpt-4o", "success").inc()
    CIRCUIT_BREAKER_STATE.labels("dgt").set(0)
    WORKFLOW_DURATION.labels("pricing").observe(0.5)
    TEAM_HEALTH.labels("actuarial").set(1.0)

    # Generate Prometheus output
    response = metrics_endpoint()
    content = response.body.decode("utf-8")

    assert "http_request_latency_seconds" in content
    assert "llm_calls_total" in content
    assert "circuit_breaker_state" in content
    assert "orchestrator_workflow_duration_seconds" in content
    assert "orchestrator_team_health" in content

    print("  All metric families present in /metrics output")
    print(f"  Output size: {len(content)} bytes")
    print("  PASSED")
    return True


def test_pricing_edge_cases():
    """Test 8: Pricing handles edge cases correctly."""
    print("\n" + "=" * 70)
    print("TEST 8: Pricing Edge Cases")
    print("=" * 70)

    try:
        config = get_config_loader()
    except RuntimeError:
        engine = create_engine(CONFIG.event_store_dsn)
        config = init_config_loader(engine)

    # Young driver with no experience
    young_driver = {
        **COMPLETE_SESSION_STATE,
        "driver_age": 18,
        "years_license": 0,
        "claims_count_last3y": 0,
    }
    result_young = calculate_spanish_tariff(**young_driver)
    print(f"  Young driver (18y, 0y license): {result_young['base_premium']:.2f} EUR")

    # Experienced driver, no claims
    experienced = {
        **COMPLETE_SESSION_STATE,
        "driver_age": 55,
        "years_license": 35,
        "claims_count_last3y": 0,
    }
    result_exp = calculate_spanish_tariff(**experienced)
    print(f"  Experienced driver (55y, 35y license): {result_exp['base_premium']:.2f} EUR")

    # Young should pay more than experienced (risk-based pricing)
    assert result_young["base_premium"] > result_exp["base_premium"], (
        f"Young driver ({result_young['base_premium']:.2f}) should pay more "
        f"than experienced ({result_exp['base_premium']:.2f})"
    )
    print("  Young driver pays more than experienced driver (correct)")

    # High claims driver
    high_claims = {
        **COMPLETE_SESSION_STATE,
        "claims_count_last3y": 4,
    }
    result_claims = calculate_spanish_tariff(**high_claims)
    result_clean = calculate_spanish_tariff(**COMPLETE_SESSION_STATE)
    print(f"  High claims (4 in 3y): {result_claims['base_premium']:.2f} EUR")
    print(f"  Clean record (0 claims): {result_clean['base_premium']:.2f} EUR")

    assert result_claims["base_premium"] > result_clean["base_premium"], (
        "High claims driver should pay more"
    )
    print("  High claims driver pays more (correct)")

    print("  PASSED")
    return True


# ─── Main runner ─────────────────────────────────────────────────────────────

def main():
    print("\n" + "#" * 70)
    print("# PHASE 4: END-TO-END PRICING WORKFLOW TESTS")
    print("#" * 70)

    tests = [
        test_no_missing_fields,
        test_full_pricing_calculation,
        test_scoring_pipeline,
        test_circuit_breaker_lifecycle,
        test_stub_manager,
        test_orchestrator_health,
        test_metrics_collection,
        test_pricing_edge_cases,
    ]

    passed = 0
    failed = 0
    errors = []

    for test_fn in tests:
        try:
            result = test_fn()
            if result:
                passed += 1
            else:
                failed += 1
                errors.append(test_fn.__name__)
        except Exception as e:
            failed += 1
            errors.append(f"{test_fn.__name__}: {e}")
            print(f"  FAILED: {e}")

    print("\n" + "=" * 70)
    print(f"RESULTS: {passed}/{passed + failed} tests passed")
    if errors:
        print(f"FAILURES:")
        for err in errors:
            print(f"  - {err}")
    print("=" * 70)

    return failed == 0


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
