#!/usr/bin/env python3
"""
Phase 2 Integration Tests

Tests that all refactored code works with database-driven configuration.
Validates:
- ConfigurationLoader reads from database
- Spanish tariff model uses database values
- Scoring uses database blend ratios
- No hardcoded values remain in active code paths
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


def test_database_connection():
    """Test 1: Database connection works"""
    print("\n" + "="*70)
    print("TEST 1: Database Connection")
    print("="*70)

    try:
        engine = create_engine(CONFIG.event_store_dsn)
        with engine.connect() as conn:
            result = conn.execute(text("SELECT 1")).scalar()
            assert result == 1
            print("✅ Database connection successful")
            return True
    except Exception as e:
        print(f"❌ Database connection failed: {e}")
        return False


def test_config_loader_initialization():
    """Test 2: ConfigurationLoader initializes"""
    print("\n" + "="*70)
    print("TEST 2: ConfigurationLoader Initialization")
    print("="*70)

    try:
        engine = create_engine(CONFIG.event_store_dsn)
        config = init_config_loader(engine)
        print("✅ ConfigurationLoader initialized")
        return True
    except Exception as e:
        print(f"❌ ConfigurationLoader initialization failed: {e}")
        return False


def test_actuarial_parameters():
    """Test 3: Actuarial parameters load from database"""
    print("\n" + "="*70)
    print("TEST 3: Actuarial Parameters")
    print("="*70)

    try:
        config = get_config_loader()

        # Test risk zone loading
        madrid_risk = config.get_actuarial_param('risk_zone', '28')
        assert madrid_risk['multiplier'] == 1.25
        print(f"✅ Risk zone (Madrid): {madrid_risk}")

        # Test segment risk
        segment_c = config.get_actuarial_param('segment_risk', 'C')
        assert segment_c['multiplier'] == 1.00
        print(f"✅ Segment risk (C): {segment_c}")

        # Test age multiplier
        age_young = config.get_actuarial_param('age_multiplier', 'under_21')
        assert age_young['multiplier'] == 1.80
        print(f"✅ Age multiplier (under 21): {age_young}")

        # Test fuel bonus
        fuel_electric = config.get_actuarial_param('fuel_bonus', 'electrico')
        assert fuel_electric['multiplier'] == 0.90
        print(f"✅ Fuel bonus (electric): {fuel_electric}")

        return True
    except Exception as e:
        print(f"❌ Actuarial parameters test failed: {e}")
        return False


def test_discount_rules():
    """Test 4: Discount rules load from database"""
    print("\n" + "="*70)
    print("TEST 4: Discount Rules")
    print("="*70)

    try:
        config = get_config_loader()

        # Test loyalty discounts
        loyalty_rules = config.get_discount_rules('loyalty')
        assert len(loyalty_rules) >= 3
        print(f"✅ Loyalty discounts loaded: {len(loyalty_rules)} rules")

        # Test specific discount rate
        oro_discount = config.get_discount_rate('loyalty', 'oro')
        assert oro_discount == 0.08
        print(f"✅ Oro loyalty discount: {oro_discount * 100}%")

        # Test green vehicle discounts
        green_rules = config.get_discount_rules('green_vehicle')
        assert len(green_rules) >= 2
        print(f"✅ Green vehicle discounts loaded: {len(green_rules)} rules")

        return True
    except Exception as e:
        print(f"❌ Discount rules test failed: {e}")
        return False


def test_regulatory_constraints():
    """Test 5: Regulatory constraints load from database"""
    print("\n" + "="*70)
    print("TEST 5: Regulatory Constraints")
    print("="*70)

    try:
        config = get_config_loader()

        # Test minimum RC premium
        min_rc = config.get_regulatory_constraint('spain', 'min_premium_rc')
        assert min_rc == 180.0
        print(f"✅ Min RC premium: €{min_rc}")

        # Test max price variation
        max_variation = config.get_regulatory_constraint('spain', 'max_price_variation_age')
        assert max_variation == 0.30
        print(f"✅ Max age variation: {max_variation * 100}%")

        # Test GDPR compliance
        gdpr = config.get_regulatory_constraint('eu', 'gdpr_compliance')
        assert gdpr == True
        print(f"✅ GDPR compliance: {gdpr}")

        return True
    except Exception as e:
        print(f"❌ Regulatory constraints test failed: {e}")
        return False


def test_model_configurations():
    """Test 6: Model configurations load from database"""
    print("\n" + "="*70)
    print("TEST 6: Model Configurations")
    print("="*70)

    try:
        config = get_config_loader()

        # Test spanish tariff config
        spanish_config = config.get_model_config('spanish_tariff', 'latest')
        assert 'base_premium' in spanish_config
        assert spanish_config['base_premium'] == 450.0
        print(f"✅ Spanish tariff base premium: €{spanish_config['base_premium']}")

        # Test ML blend config
        blend_config = config.get_model_config('ml_blend', 'latest')
        assert blend_config['blend_ratio_spanish'] == 0.7
        assert blend_config['blend_ratio_ml'] == 0.3
        print(f"✅ ML blend ratios: {blend_config['blend_ratio_spanish']}/{blend_config['blend_ratio_ml']}")

        # Test LLM pricing config
        llm_config = config.get_model_config('llm_pricing', 'latest')
        assert 'gpt-4o' in llm_config
        print(f"✅ LLM pricing loaded: {len(llm_config)} models")

        return True
    except Exception as e:
        print(f"❌ Model configurations test failed: {e}")
        return False


def test_service_endpoints():
    """Test 7: Service endpoints load from database"""
    print("\n" + "="*70)
    print("TEST 7: Service Endpoints")
    print("="*70)

    try:
        config = get_config_loader()

        # Test DGT endpoint
        dgt_config = config.get_service_endpoint('dgt')
        assert dgt_config['stub_mode'] == True
        assert 'stub_config' in dgt_config
        print(f"✅ DGT endpoint: stub_mode={dgt_config['stub_mode']}")
        print(f"   Stub config: {dgt_config['stub_config']}")

        # Test MCP endpoint
        mcp_config = config.get_service_endpoint('mcp')
        assert mcp_config['stub_mode'] == True
        print(f"✅ MCP endpoint: stub_mode={mcp_config['stub_mode']}")

        return True
    except Exception as e:
        print(f"❌ Service endpoints test failed: {e}")
        return False


def test_spanish_tariff_calculation():
    """Test 8: Spanish tariff calculation uses database config"""
    print("\n" + "="*70)
    print("TEST 8: Spanish Tariff Calculation")
    print("="*70)

    try:
        # Sample quote data
        quote_data = {
            "driver_age": 35,
            "years_license": 10,
            "postal_zone": "28001",  # Madrid
            "annual_mileage": 12000,
            "vehicle_age": 3,
            "vehicle_segment": "C",
            "fuel_type": "gasolina",
            "claims_count_last3y": 0,
            "garage_profile": "comunitario",
            "usage_type": "personal",
            "payment_frequency": "annual",
            "loyalty_tier": "nuevo",
            "emissions_band": "C",
        }

        result = calculate_spanish_tariff(**quote_data)

        assert 'base_premium' in result
        assert result['base_premium'] > 0
        assert 'breakdown' in result
        assert 'regulatory_compliance' in result

        print(f"✅ Premium calculated: €{result['base_premium']}")
        print(f"   Zone risk factor: {result['breakdown']['zone_risk_factor']}")
        print(f"   Driver risk factor: {result['breakdown']['driver_risk_factor']}")
        print(f"   Compliance: {result['regulatory_compliance']['dgsfp_compliant']}")

        return True
    except Exception as e:
        print(f"❌ Spanish tariff calculation failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_scoring_with_database():
    """Test 9: Scoring uses database blend ratios"""
    print("\n" + "="*70)
    print("TEST 9: Scoring with Database Config")
    print("="*70)

    try:
        # Sample features
        features = {
            "driver_age": 35,
            "years_license": 10,
            "postal_zone": "28001",
            "annual_mileage": 12000,
            "vehicle_age": 3,
            "vehicle_segment": "C",
            "fuel_type": "gasolina",
            "claims_count_last3y": 0,
            "garage_profile": "comunitario",
            "usage_type": "personal",
            "payment_frequency": "annual",
            "loyalty_tier": "nuevo",
            "emissions_band": "C",
        }

        premium, breakdown = score_pure_premium(features)

        assert premium > 0
        assert 'model_blend' in breakdown

        print(f"✅ Premium scored: €{premium:.2f}")
        print(f"   Model blend: {breakdown['model_blend']}")

        return True
    except Exception as e:
        print(f"❌ Scoring test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_no_hardcoded_values():
    """Test 10: Verify no hardcoded values in key functions"""
    print("\n" + "="*70)
    print("TEST 10: No Hardcoded Values Check")
    print("="*70)

    try:
        import inspect
        from apps.shared import spanish_tariff_model

        # Check that hardcoded dictionaries were removed
        source = inspect.getsource(spanish_tariff_model)

        # These dictionaries should NOT exist
        forbidden_patterns = [
            "SPANISH_RISK_ZONES =",
            "SPANISH_SEGMENT_RISK =",
            "SPANISH_FUEL_BONUS =",
            "SPANISH_MIN_PREMIUM_RC =",
        ]

        found_hardcoded = []
        for pattern in forbidden_patterns:
            if pattern in source:
                found_hardcoded.append(pattern)

        if found_hardcoded:
            print(f"❌ Found hardcoded values: {found_hardcoded}")
            return False

        print("✅ No hardcoded dictionaries found in spanish_tariff_model.py")

        # Verify get_config_loader is used
        if "get_config_loader()" not in source:
            print("❌ get_config_loader() not found in spanish_tariff_model.py")
            return False

        print("✅ get_config_loader() is being used")

        return True
    except Exception as e:
        print(f"❌ Hardcoded values check failed: {e}")
        return False


def run_all_tests():
    """Run all Phase 2 integration tests"""
    print("\n" + "="*70)
    print("PHASE 2 INTEGRATION TESTS")
    print("Database-Driven Configuration Validation")
    print("="*70)

    tests = [
        ("Database Connection", test_database_connection),
        ("ConfigLoader Init", test_config_loader_initialization),
        ("Actuarial Parameters", test_actuarial_parameters),
        ("Discount Rules", test_discount_rules),
        ("Regulatory Constraints", test_regulatory_constraints),
        ("Model Configurations", test_model_configurations),
        ("Service Endpoints", test_service_endpoints),
        ("Spanish Tariff Calc", test_spanish_tariff_calculation),
        ("Scoring", test_scoring_with_database),
        ("No Hardcoded Values", test_no_hardcoded_values),
    ]

    results = []
    for name, test_func in tests:
        try:
            result = test_func()
            results.append((name, result))
        except Exception as e:
            print(f"\n❌ Test '{name}' crashed: {e}")
            results.append((name, False))

    # Summary
    print("\n" + "="*70)
    print("TEST SUMMARY")
    print("="*70)

    passed = sum(1 for _, result in results if result)
    total = len(results)

    for name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status}: {name}")

    print(f"\nTotal: {passed}/{total} tests passed ({passed/total*100:.0f}%)")

    if passed == total:
        print("\n🎉 ALL TESTS PASSED! Phase 2 is working correctly!")
        return 0
    else:
        print(f"\n⚠️  {total - passed} test(s) failed. Review errors above.")
        return 1


if __name__ == "__main__":
    exit_code = run_all_tests()
    sys.exit(exit_code)
