#!/usr/bin/env python3
"""
Phase 4: LLM Extraction Accuracy Tests

Validates the update_quote_fields tool that LLM agents use for extraction.
Tests:
- Correct field extraction from simulated LLM output
- driver_age vs years_license disambiguation
- Validation rejects out-of-range values
- Spanish plate number normalization
- Categorical field normalization
"""
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from apps.shared.tools import update_quote_fields


def test_basic_extraction():
    """Test 1: Basic field extraction works correctly."""
    print("\n" + "=" * 70)
    print("TEST 1: Basic Field Extraction")
    print("=" * 70)

    result = update_quote_fields(
        driver_age=34,
        years_license=12,
        postal_zone="28001",
    )

    assert result["status"] == "success"
    assert "driver_age" in result["updated_fields"]
    assert "years_license" in result["updated_fields"]
    assert "postal_zone" in result["updated_fields"]
    assert result["values"]["driver_age"] == 34
    assert result["values"]["years_license"] == 12
    assert result["values"]["postal_zone"] == "28001"
    print("  Extracted: driver_age=34, years_license=12, postal_zone=28001")
    print("  PASSED")
    return True


def test_driver_age_vs_years_license():
    """Test 2: driver_age and years_license are independent fields."""
    print("\n" + "=" * 70)
    print("TEST 2: driver_age vs years_license Disambiguation")
    print("=" * 70)

    # Case: "Tengo 34 años y 12 de carnet" → agent extracts both
    result = update_quote_fields(driver_age=34, years_license=12)
    assert result["values"]["driver_age"] == 34
    assert result["values"]["years_license"] == 12
    print("  Case 1: age=34, license=12 → both extracted correctly")

    # Case: "5 años de carnet" → only years_license
    result2 = update_quote_fields(years_license=5)
    assert "driver_age" not in result2["updated_fields"]
    assert result2["values"]["years_license"] == 5
    print("  Case 2: years_license=5 only → no driver_age extracted")

    # Case: "Tengo 18 años" → only driver_age
    result3 = update_quote_fields(driver_age=18)
    assert "years_license" not in result3["updated_fields"]
    assert result3["values"]["driver_age"] == 18
    print("  Case 3: driver_age=18 only → no years_license extracted")

    # Case: "48 años, carnet desde hace 20" → both
    result4 = update_quote_fields(driver_age=48, years_license=20)
    assert result4["values"]["driver_age"] == 48
    assert result4["values"]["years_license"] == 20
    print("  Case 4: age=48, license=20 → both extracted correctly")

    print("  PASSED")
    return True


def test_range_validation():
    """Test 3: Out-of-range values are rejected."""
    print("\n" + "=" * 70)
    print("TEST 3: Range Validation")
    print("=" * 70)

    # driver_age out of range
    try:
        update_quote_fields(driver_age=5)
        assert False, "Should have raised ValueError for age=5"
    except ValueError as e:
        assert "driver_age" in str(e)
        print(f"  Rejected age=5: {e}")

    try:
        update_quote_fields(driver_age=150)
        assert False, "Should have raised ValueError for age=150"
    except ValueError as e:
        assert "driver_age" in str(e)
        print(f"  Rejected age=150: OK")

    # years_license out of range
    try:
        update_quote_fields(years_license=-1)
        assert False, "Should have raised ValueError"
    except ValueError:
        print("  Rejected years_license=-1: OK")

    # annual_mileage out of range
    try:
        update_quote_fields(annual_mileage=300000)
        assert False, "Should have raised ValueError"
    except ValueError:
        print("  Rejected annual_mileage=300000: OK")

    # Valid edge values should work
    result = update_quote_fields(driver_age=16, years_license=0, annual_mileage=0)
    assert result["status"] == "success"
    print("  Accepted edge values: age=16, license=0, mileage=0")

    result = update_quote_fields(driver_age=99, years_license=80)
    assert result["status"] == "success"
    print("  Accepted edge values: age=99, license=80")

    print("  PASSED")
    return True


def test_plate_normalization():
    """Test 4: Spanish plate numbers are normalized."""
    print("\n" + "=" * 70)
    print("TEST 4: Plate Number Normalization")
    print("=" * 70)

    # Standard format
    result = update_quote_fields(plate_number="1234ABC")
    assert result["values"]["plate_number"] == "1234ABC"
    print("  1234ABC → 1234ABC (unchanged)")

    # With spaces/dashes
    result = update_quote_fields(plate_number="1234-ABC")
    assert result["values"]["plate_number"] == "1234ABC"
    print("  1234-ABC → 1234ABC (normalized)")

    result = update_quote_fields(plate_number="1234 abc")
    assert result["values"]["plate_number"] == "1234ABC"
    print("  1234 abc → 1234ABC (uppercase + stripped)")

    # Invalid plate
    try:
        update_quote_fields(plate_number="INVALID")
        assert False, "Should have raised ValueError"
    except ValueError as e:
        assert "plate_number" in str(e)
        print(f"  Rejected INVALID: OK")

    try:
        update_quote_fields(plate_number="12345AB")
        assert False, "Should have raised ValueError for wrong format"
    except ValueError:
        print("  Rejected 12345AB (wrong format): OK")

    print("  PASSED")
    return True


def test_postal_zone_validation():
    """Test 5: Postal zone must be 5 digits."""
    print("\n" + "=" * 70)
    print("TEST 5: Postal Zone Validation")
    print("=" * 70)

    # Valid postal codes
    result = update_quote_fields(postal_zone="28001")
    assert result["values"]["postal_zone"] == "28001"
    print("  28001 → accepted")

    result = update_quote_fields(postal_zone="08001")
    assert result["values"]["postal_zone"] == "08001"
    print("  08001 → accepted (leading zero preserved)")

    # Invalid postal codes
    try:
        update_quote_fields(postal_zone="2800")
        assert False, "Should reject 4-digit postal code"
    except ValueError:
        print("  Rejected 2800 (4 digits): OK")

    try:
        update_quote_fields(postal_zone="ABCDE")
        assert False, "Should reject non-numeric postal code"
    except ValueError:
        print("  Rejected ABCDE (non-numeric): OK")

    print("  PASSED")
    return True


def test_categorical_normalization():
    """Test 6: Categorical fields are normalized to lowercase."""
    print("\n" + "=" * 70)
    print("TEST 6: Categorical Field Normalization")
    print("=" * 70)

    # fuel_type normalization
    result = update_quote_fields(fuel_type="DIESEL")
    assert result["values"]["fuel_type"] == "diesel"
    print("  DIESEL → diesel (lowercased)")

    result = update_quote_fields(fuel_type="Gasolina")
    assert result["values"]["fuel_type"] == "gasolina"
    print("  Gasolina → gasolina")

    # Invalid fuel type
    try:
        update_quote_fields(fuel_type="gas_natural")
        assert False, "Should reject invalid fuel type"
    except ValueError:
        print("  Rejected gas_natural: OK")

    # garage_profile
    result = update_quote_fields(garage_profile="Privado")
    assert result["values"]["garage_profile"] == "privado"
    print("  Privado → privado")

    # usage_type
    result = update_quote_fields(usage_type="TRABAJO")
    assert result["values"]["usage_type"] == "trabajo"
    print("  TRABAJO → trabajo")

    # loyalty_tier
    result = update_quote_fields(loyalty_tier="ORO")
    assert result["values"]["loyalty_tier"] == "oro"
    print("  ORO → oro")

    # payment_frequency
    result = update_quote_fields(payment_frequency="Annual")
    assert result["values"]["payment_frequency"] == "annual"
    print("  Annual → annual")

    print("  PASSED")
    return True


def test_complete_extraction():
    """Test 7: All fields extracted in a single call (simulated full message)."""
    print("\n" + "=" * 70)
    print("TEST 7: Complete Extraction (All Fields)")
    print("=" * 70)

    # Simulates what the LLM would extract from:
    # "Soy conductor de 34 años con 12 de carnet, vivo en Madrid 28001.
    #  Hago 15000 km al año, coche de 3 años diésel, sin siniestros.
    #  Soy cliente oro, garaje privado, uso personal, pago anual.
    #  Matrícula 1234ABC."
    result = update_quote_fields(
        driver_age=34,
        years_license=12,
        postal_zone="28001",
        annual_mileage=15000,
        vehicle_age=3,
        fuel_type="diesel",
        claims_count_last3y=0,
        loyalty_tier="oro",
        garage_profile="privado",
        usage_type="personal",
        payment_frequency="annual",
        plate_number="1234ABC",
    )

    assert result["status"] == "success"
    assert len(result["updated_fields"]) == 12, (
        f"Expected 12 fields, got {len(result['updated_fields'])}: {result['updated_fields']}"
    )

    print(f"  Extracted {len(result['updated_fields'])} fields successfully")
    for field, value in result["values"].items():
        print(f"    {field}: {value}")

    print("  PASSED")
    return True


def test_multiple_validation_errors():
    """Test 8: Multiple invalid fields produce combined error."""
    print("\n" + "=" * 70)
    print("TEST 8: Multiple Validation Errors")
    print("=" * 70)

    try:
        update_quote_fields(
            driver_age=5,        # Too young
            years_license=100,   # Too high
            postal_zone="ABC",   # Non-numeric
            fuel_type="hydrogen", # Invalid category
        )
        assert False, "Should have raised ValueError"
    except ValueError as e:
        error_msg = str(e)
        assert "driver_age" in error_msg
        assert "years_license" in error_msg
        assert "postal_zone" in error_msg
        assert "fuel_type" in error_msg
        print(f"  All 4 errors reported in single exception:")
        for line in error_msg.split("\n"):
            if line.strip().startswith("-"):
                print(f"    {line.strip()}")

    print("  PASSED")
    return True


# ─── Main runner ─────────────────────────────────────────────────────────────

def main():
    print("\n" + "#" * 70)
    print("# PHASE 4: LLM EXTRACTION ACCURACY TESTS")
    print("#" * 70)

    tests = [
        test_basic_extraction,
        test_driver_age_vs_years_license,
        test_range_validation,
        test_plate_normalization,
        test_postal_zone_validation,
        test_categorical_normalization,
        test_complete_extraction,
        test_multiple_validation_errors,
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
        print("FAILURES:")
        for err in errors:
            print(f"  - {err}")
    print("=" * 70)

    return failed == 0


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
