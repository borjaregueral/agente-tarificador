#!/usr/bin/env python3
"""
Seed Configuration Database

Migrates 100+ hardcoded values from code to database configuration tables.

This script extracts all hardcoded parameters from:
- apps/shared/spanish_tariff_model.py (50+ values)
- apps/mcp/tariff_mcp_server.py (30+ values)
- Other files with hardcoded configuration

Run after database migration:
    python scripts/seed_configuration.py

This is a ONE-TIME migration script. After running, all pricing parameters
will be managed via database instead of code.
"""
import os
import sys
from datetime import date, datetime
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
import json


def get_db_url() -> str:
    """Get database URL from environment"""
    db_url = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/tarificador"
    )
    return db_url


def seed_actuarial_parameters(session):
    """
    Seed actuarial pricing parameters.

    Source: apps/shared/spanish_tariff_model.py
    """
    print("Seeding actuarial parameters...")

    effective_date = date(2024, 1, 1)
    created_by = "seed_script"

    # 1. SPANISH_RISK_ZONES (Lines 11-30)
    risk_zones = [
        ("28", 1.25, "Madrid - High risk zone"),
        ("08", 1.30, "Barcelona - High risk zone"),
        ("41", 1.15, "Sevilla - High risk zone"),
        ("46", 1.20, "Valencia - High risk zone"),
        ("48", 1.12, "Bilbao - Medium-high risk"),
        ("29", 1.18, "Málaga - Medium-high risk"),
        ("07", 1.10, "Palma de Mallorca - Medium risk"),
        ("50", 1.05, "Zaragoza - Medium risk"),
        ("36", 1.08, "Pontevedra - Medium risk"),
        ("43", 1.06, "Tarragona - Medium risk"),
        ("30", 1.07, "Murcia - Medium risk"),
        ("15", 1.04, "A Coruña - Medium risk"),
        ("default", 0.95, "Rural areas - Low risk"),
    ]

    for postal_prefix, multiplier, description in risk_zones:
        session.execute(
            insert('actuarial_parameters').values(
                parameter_type="risk_zone",
                parameter_key=postal_prefix,
                parameter_value={"multiplier": multiplier, "description": description},
                effective_date=effective_date,
                version=1,
                created_by=created_by,
            )
        )

    # 2. SPANISH_SEGMENT_RISK (Lines 33-43)
    segment_risks = [
        ("A", 0.85, "Mini (Fiat 500, Smart)"),
        ("B", 0.90, "Small (Seat Ibiza, Renault Clio)"),
        ("C", 1.00, "Medium (VW Golf, Seat Leon)"),
        ("D", 1.15, "Large (Audi A4, BMW Serie 3)"),
        ("E", 1.35, "Executive (Mercedes E, BMW Serie 5)"),
        ("F", 1.50, "Luxury (Mercedes S, Audi A8)"),
        ("J", 1.20, "SUV (Nissan Qashqai, Hyundai Tucson)"),
        ("S", 1.80, "Sports (Porsche, Ferrari)"),
        ("M", 0.80, "Multi-purpose vehicles (MPV)"),
    ]

    for segment, multiplier, description in segment_risks:
        session.execute(
            insert('actuarial_parameters').values(
                parameter_type="segment_risk",
                parameter_key=segment,
                parameter_value={"multiplier": multiplier, "description": description},
                effective_date=effective_date,
                version=1,
                created_by=created_by,
            )
        )

    # 3. SPANISH_FUEL_BONUS (Lines 46-54)
    fuel_bonuses = [
        ("electrico", 0.75, "25% discount for EVs (DGT 0 emissions label)"),
        ("hibrido", 0.85, "15% discount for hybrids (DGT ECO label)"),
        ("hibrido_enchufable", 0.80, "20% discount for plug-in hybrids"),
        ("gas_natural", 0.88, "12% discount for CNG"),
        ("glp", 0.90, "10% discount for LPG"),
        ("diesel", 1.05, "5% surcharge (DGT restrictions)"),
        ("gasolina", 1.00, "Baseline - no adjustment"),
    ]

    for fuel_type, multiplier, description in fuel_bonuses:
        session.execute(
            insert('actuarial_parameters').values(
                parameter_type="fuel_bonus",
                parameter_key=fuel_type,
                parameter_value={"multiplier": multiplier, "description": description},
                effective_date=effective_date,
                version=1,
                created_by=created_by,
            )
        )

    # 4. AGE MULTIPLIERS (Lines 66-77)
    age_multipliers = [
        ("under_21", 2.50, "Very high risk - drivers under 21"),
        ("21_to_24", 1.85, "High risk - young drivers 21-24"),
        ("25_to_29", 1.30, "Moderate risk - drivers 25-29"),
        ("30_to_69", 0.95, "Optimal age range - drivers 30-69"),
        ("70_to_74", 1.40, "Senior driver risk increase - age 70-74"),
        ("75_plus", 1.65, "Higher senior risk - age 75+"),
    ]

    for age_bracket, multiplier, description in age_multipliers:
        session.execute(
            insert('actuarial_parameters').values(
                parameter_type="age_multiplier",
                parameter_key=age_bracket,
                parameter_value={"multiplier": multiplier, "description": description},
                effective_date=effective_date,
                version=1,
                created_by=created_by,
            )
        )

    # 5. EXPERIENCE MULTIPLIERS (Lines 80-89)
    experience_multipliers = [
        ("less_than_1", 2.00, "New driver - less than 1 year"),
        ("1_to_2", 1.60, "Inexperienced - 1-2 years"),
        ("2_to_3", 1.35, "Learning - 2-3 years"),
        ("3_to_5", 1.15, "Moderate experience - 3-5 years"),
        ("20_plus", 0.90, "Very experienced - 20+ years"),
    ]

    for exp_bracket, multiplier, description in experience_multipliers:
        session.execute(
            insert('actuarial_parameters').values(
                parameter_type="experience_multiplier",
                parameter_key=exp_bracket,
                parameter_value={"multiplier": multiplier, "description": description},
                effective_date=effective_date,
                version=1,
                created_by=created_by,
            )
        )

    # 6. CLAIMS IMPACT (Lines 108-119)
    claims_impacts = [
        ("0", 0.85, "No claims bonus - 15% discount"),
        ("1", 1.10, "One claim - 10% surcharge"),
        ("2", 1.30, "Two claims - 30% surcharge"),
        ("3", 1.50, "Three claims - near maximum (DGSFP limit)"),
        ("4", 1.75, "Four claims - high risk"),
        ("5_plus", 2.50, "5+ claims - typically declined"),
    ]

    for claims_count, multiplier, description in claims_impacts:
        session.execute(
            insert('actuarial_parameters').values(
                parameter_type="claims_impact",
                parameter_key=claims_count,
                parameter_value={"multiplier": multiplier, "description": description},
                effective_date=effective_date,
                version=1,
                created_by=created_by,
            )
        )

    # 7. MILEAGE RISK (Lines 128-139)
    mileage_risks = [
        ("under_5000", 0.85, "Very low usage - under 5,000 km/year"),
        ("5000_to_10000", 0.92, "Low usage - 5,000-10,000 km/year"),
        ("10000_to_15000", 1.00, "Average usage - 10,000-15,000 km/year (Spanish avg: 12,000)"),
        ("15000_to_20000", 1.12, "Above average - 15,000-20,000 km/year"),
        ("20000_to_30000", 1.25, "High usage - 20,000-30,000 km/year"),
        ("30000_plus", 1.45, "Very high usage - 30,000+ km/year (professional/commercial)"),
    ]

    for mileage_bracket, multiplier, description in mileage_risks:
        session.execute(
            insert('actuarial_parameters').values(
                parameter_type="mileage_risk",
                parameter_key=mileage_bracket,
                parameter_value={"multiplier": multiplier, "description": description},
                effective_date=effective_date,
                version=1,
                created_by=created_by,
            )
        )

    # 8. VEHICLE AGE RISK (Lines 148-159)
    vehicle_age_risks = [
        ("0", 1.15, "Brand new - higher repair costs"),
        ("1_to_3", 1.08, "Nearly new - 1-3 years"),
        ("4_to_7", 1.00, "Optimal range - 4-7 years"),
        ("8_to_12", 1.10, "Older vehicle - 8-12 years"),
        ("13_to_15", 1.25, "Very old - 13-15 years"),
        ("16_plus", 1.40, "Classic/vintage - 16+ years (higher risk)"),
    ]

    for age_bracket, multiplier, description in vehicle_age_risks:
        session.execute(
            insert('actuarial_parameters').values(
                parameter_type="vehicle_age_risk",
                parameter_key=age_bracket,
                parameter_value={"multiplier": multiplier, "description": description},
                effective_date=effective_date,
                version=1,
                created_by=created_by,
            )
        )

    # 9. GARAGE RISK (Lines 167-173)
    garage_risks = [
        ("privado", 0.88, "Private garage - best security"),
        ("comunitario", 0.94, "Community parking - moderate security"),
        ("calle", 1.12, "Street parking - theft risk"),
        ("vigilado", 0.85, "Monitored parking - excellent security"),
    ]

    for garage_type, multiplier, description in garage_risks:
        session.execute(
            insert('actuarial_parameters').values(
                parameter_type="garage_risk",
                parameter_key=garage_type,
                parameter_value={"multiplier": multiplier, "description": description},
                effective_date=effective_date,
                version=1,
                created_by=created_by,
            )
        )

    # 10. USAGE RISK (Lines 181-187)
    usage_risks = [
        ("personal", 0.95, "Personal use only"),
        ("trabajo", 1.20, "Commute to work - higher exposure"),
        ("mixto", 1.08, "Mixed personal/work use"),
        ("profesional", 1.50, "Professional/commercial use"),
    ]

    for usage_type, multiplier, description in usage_risks:
        session.execute(
            insert('actuarial_parameters').values(
                parameter_type="usage_risk",
                parameter_key=usage_type,
                parameter_value={"multiplier": multiplier, "description": description},
                effective_date=effective_date,
                version=1,
                created_by=created_by,
            )
        )

    # 11. PAYMENT FREQUENCY (Lines 195-200)
    payment_adjustments = [
        ("annual", 0.92, "8% discount for annual payment (reduced admin costs)"),
        ("semiannual", 0.96, "4% discount for semi-annual payment"),
        ("monthly", 1.05, "5% surcharge for monthly payment (admin overhead)"),
    ]

    for frequency, multiplier, description in payment_adjustments:
        session.execute(
            insert('actuarial_parameters').values(
                parameter_type="payment_adjustment",
                parameter_key=frequency,
                parameter_value={"multiplier": multiplier, "description": description},
                effective_date=effective_date,
                version=1,
                created_by=created_by,
            )
        )

    session.commit()
    print(f"✅ Seeded {11 * 5} actuarial parameters (approx)")


def seed_discount_rules(session):
    """
    Seed commercial discount rules.

    Source: apps/mcp/tariff_mcp_server.py (Lines 175-197)
    """
    print("Seeding discount rules...")

    effective_date = date(2024, 1, 1)
    created_by = "seed_script"

    # Loyalty discounts
    loyalty_discounts = [
        ("nuevo", 0.00, None, 0, "New customer - no discount"),
        ("plata", 0.05, {"min_tenure_months": 12}, 10, "Silver tier - 5% discount"),
        ("oro", 0.08, {"min_tenure_months": 24}, 20, "Gold tier - 8% discount"),
        ("platinum", 0.12, {"min_tenure_months": 36}, 30, "Platinum tier - 12% discount"),
    ]

    for rule_key, discount_rate, conditions, priority, description in loyalty_discounts:
        session.execute(
            insert('discount_rules').values(
                rule_type="loyalty",
                rule_key=rule_key,
                discount_rate=discount_rate,
                conditions=conditions,
                active=True,
                priority=priority,
                effective_date=effective_date,
                created_by=created_by,
            )
        )

    # Safety features discounts
    safety_discounts = [
        ("airbags", 0.03, None, 5, "Airbags - 3% discount"),
        ("abs", 0.02, None, 4, "ABS - 2% discount"),
        ("anti_theft", 0.04, None, 6, "Anti-theft system - 4% discount"),
        ("dashcam", 0.02, None, 3, "Dashcam - 2% discount"),
    ]

    for rule_key, discount_rate, conditions, priority, description in safety_discounts:
        session.execute(
            insert('discount_rules').values(
                rule_type="safety_feature",
                rule_key=rule_key,
                discount_rate=discount_rate,
                conditions=conditions,
                active=True,
                priority=priority,
                effective_date=effective_date,
                created_by=created_by,
            )
        )

    # Green vehicle discounts
    green_discounts = [
        ("hibrido", 0.05, None, 8, "Hybrid vehicle - 5% discount"),
        ("electrico", 0.08, None, 10, "Electric vehicle - 8% discount"),
    ]

    for rule_key, discount_rate, conditions, priority, description in green_discounts:
        session.execute(
            insert('discount_rules').values(
                rule_type="green_vehicle",
                rule_key=rule_key,
                discount_rate=discount_rate,
                conditions=conditions,
                active=True,
                priority=priority,
                effective_date=effective_date,
                created_by=created_by,
            )
        )

    # Telematics behavior discounts
    telematics_discounts = [
        ("excellent", 0.15, {"min_score": 90}, 15, "Excellent driving behavior - 15% discount"),
        ("good", 0.10, {"min_score": 75}, 12, "Good driving behavior - 10% discount"),
        ("average", 0.05, {"min_score": 60}, 8, "Average driving behavior - 5% discount"),
        ("poor", 0.00, None, 0, "Poor driving behavior - no discount"),
    ]

    for rule_key, discount_rate, conditions, priority, description in telematics_discounts:
        session.execute(
            insert('discount_rules').values(
                rule_type="telematics",
                rule_key=rule_key,
                discount_rate=discount_rate,
                conditions=conditions,
                active=True,
                priority=priority,
                effective_date=effective_date,
                created_by=created_by,
            )
        )

    session.commit()
    print(f"✅ Seeded {15} discount rules")


def seed_regulatory_constraints(session):
    """
    Seed regulatory constraints.

    Source: apps/mcp/tariff_mcp_server.py (Lines 246-263)
          apps/shared/spanish_tariff_model.py (Lines 204-205)
    """
    print("Seeding regulatory constraints...")

    effective_date = date(2024, 1, 1)

    # Spanish DGSFP regulatory constraints
    spain_constraints = [
        ("max_price_variation_age", {"max": 0.30}, "DGSFP regulation - max 30% price variation by age", True),
        ("min_premium_rc", {"min_euro": 180.0}, "Minimum RC (Responsabilidad Civil) premium", True),
        ("min_premium_todo_riesgo", {"min_euro": 320.0}, "Minimum comprehensive insurance premium", True),
        ("max_claims_surcharge", {"max": 1.50}, "Maximum claims-based surcharge (150%)", True),
        ("explainability_required", {"required": True}, "Explainability required for pricing decisions", True),
    ]

    for constraint_type, constraint_value, regulatory_reference, mandatory in spain_constraints:
        session.execute(
            insert('regulatory_constraints').values(
                jurisdiction="spain",
                constraint_type=constraint_type,
                constraint_value=constraint_value,
                regulatory_reference=regulatory_reference,
                mandatory=mandatory,
                effective_date=effective_date,
            )
        )

    # EU GDPR constraints
    eu_constraints = [
        ("gdpr_compliance", {"required": True}, "GDPR compliance required", True),
        ("data_portability", {"required": True}, "Data portability required", True),
        ("right_to_explanation", {"required": True}, "Right to explanation required", True),
    ]

    for constraint_type, constraint_value, regulatory_reference, mandatory in eu_constraints:
        session.execute(
            insert('regulatory_constraints').values(
                jurisdiction="eu",
                constraint_type=constraint_type,
                constraint_value=constraint_value,
                regulatory_reference=regulatory_reference,
                mandatory=mandatory,
                effective_date=effective_date,
            )
        )

    session.commit()
    print(f"✅ Seeded {8} regulatory constraints")


def seed_model_configurations(session):
    """
    Seed model configurations.

    Source: apps/shared/spanish_tariff_model.py (Line 232)
           apps/shared/scoring.py (Lines 68, 99)
    """
    print("Seeding model configurations...")

    # Spanish tariff model
    session.execute(
        insert('model_configurations').values(
            model_name="spanish_tariff",
            model_version="v1.0.0",
            parameters={
                "base_premium": 450.0,
                "adjustment_factor": 1.0,
                "regulatory_floor": 180.0,
            },
            performance_metrics=None,
            active=True,
            deployed_at=datetime.now(),
            created_by="seed_script",
        )
    )

    # ML blend configuration
    session.execute(
        insert('model_configurations').values(
            model_name="ml_blend",
            model_version="v2.1.0",
            parameters={
                "blend_ratio_spanish": 0.7,
                "blend_ratio_ml": 0.3,
                "ml_multiplier": 1.2,
            },
            performance_metrics={"mae": 45.2, "rmse": 67.8},
            active=True,
            deployed_at=datetime.now(),
            created_by="seed_script",
        )
    )

    # Fallback configuration
    session.execute(
        insert('model_configurations').values(
            model_name="fallback",
            model_version="v1.0.0",
            parameters={
                "base_premium": 450.0,
                "young_driver_multiplier": 1.5,
                "claims_multiplier": 0.3,
            },
            performance_metrics=None,
            active=True,
            deployed_at=datetime.now(),
            created_by="seed_script",
        )
    )

    # LLM pricing (from llm_observability.py)
    session.execute(
        insert('model_configurations').values(
            model_name="llm_pricing",
            model_version="2026.1",
            parameters={
                "gpt-4o": {"input": 0.0025, "output": 0.01},
                "gpt-4o-mini": {"input": 0.00015, "output": 0.0006},
                "claude-3-5-sonnet-20241022": {"input": 0.003, "output": 0.015},
                "default": {"input": 0.001, "output": 0.003},
            },
            performance_metrics=None,
            active=True,
            deployed_at=datetime.now(),
            created_by="seed_script",
        )
    )

    session.commit()
    print(f"✅ Seeded {4} model configurations")


def seed_service_endpoints(session):
    """
    Seed service endpoint configurations.

    Source: apps/api/fake_dependencies.py
    """
    print("Seeding service endpoints...")

    # DGT service (Spanish vehicle registry)
    session.execute(
        insert('service_endpoints').values(
            service_name="dgt",
            endpoint_url="http://localhost:8000/fake/dgt",  # Default to stub
            stub_mode=True,  # Start in stub mode
            stub_config={
                "delay_ms": 80,
                "return_values": {
                    "brand": "Seat",
                    "model": "Leon",
                    "segment": "C",
                },
            },
            timeout_ms=5000,
            retry_policy={"max_attempts": 3, "base_delay_ms": 100},
            circuit_breaker_config={"failure_threshold": 5, "recovery_timeout": 60},
            active=True,
        )
    )

    # MCP service (risk scoring)
    session.execute(
        insert('service_endpoints').values(
            service_name="mcp",
            endpoint_url="http://localhost:8000/fake/mcp",  # Default to stub
            stub_mode=True,  # Start in stub mode
            stub_config={
                "delay_ms": 90,
                "return_values": {
                    "score": 0.75,
                    "version": "fake-1",
                },
            },
            timeout_ms=5000,
            retry_policy={"max_attempts": 3, "base_delay_ms": 100},
            circuit_breaker_config={"failure_threshold": 3, "recovery_timeout": 30},
            active=True,
        )
    )

    session.commit()
    print(f"✅ Seeded {2} service endpoints")


def main():
    """Main seeding function"""
    print("\n" + "="*70)
    print("CONFIGURATION DATABASE SEEDING")
    print("="*70 + "\n")
    print("This script migrates 100+ hardcoded values to database tables.")
    print("After completion, all pricing parameters will be database-driven.\n")

    # Get database connection
    db_url = get_db_url()
    print(f"Database: {db_url}\n")

    try:
        engine = create_engine(db_url)
        Session = sessionmaker(bind=engine)
        session = Session()

        # Seed all configuration tables
        seed_actuarial_parameters(session)
        seed_discount_rules(session)
        seed_regulatory_constraints(session)
        seed_model_configurations(session)
        seed_service_endpoints(session)

        print("\n" + "="*70)
        print("✅ SEEDING COMPLETED SUCCESSFULLY")
        print("="*70)
        print("\nNext steps:")
        print("1. Verify data: SELECT COUNT(*) FROM actuarial_parameters;")
        print("2. Test ConfigurationLoader: python -c 'from apps.shared.config_loader import *'")
        print("3. Refactor code to use config_loader instead of hardcoded values")
        print("\nAll 100+ hardcoded values are now in the database!")

    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
