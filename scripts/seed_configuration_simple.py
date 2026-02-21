#!/usr/bin/env python3
"""
Simple Configuration Seeding Script

Seeds the 5 configuration tables with essential data.
Uses raw SQL for simplicity and reliability.
"""
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from sqlalchemy import create_engine, text
import json

# Get database URL from config
from apps.shared.config import CONFIG

def seed_database():
    """Seed all configuration tables"""
    engine = create_engine(CONFIG.event_store_dsn)

    with engine.connect() as conn:
        # Start transaction
        trans = conn.begin()

        try:
            print("Seeding actuarial parameters...")
            # Risk zones
            conn.execute(text("""
                INSERT INTO actuarial_parameters (parameter_type, parameter_key, parameter_value, effective_date, version, created_by)
                VALUES
                    ('risk_zone', '28', '{"multiplier": 1.25, "description": "Madrid"}', '2024-01-01', 1, 'seed'),
                    ('risk_zone', '08', '{"multiplier": 1.30, "description": "Barcelona"}', '2024-01-01', 1, 'seed'),
                    ('risk_zone', 'default', '{"multiplier": 0.95, "description": "Other"}', '2024-01-01', 1, 'seed'),

                    ('segment_risk', 'A', '{"multiplier": 0.85}', '2024-01-01', 1, 'seed'),
                    ('segment_risk', 'B', '{"multiplier": 0.95}', '2024-01-01', 1, 'seed'),
                    ('segment_risk', 'C', '{"multiplier": 1.00}', '2024-01-01', 1, 'seed'),
                    ('segment_risk', 'SUV', '{"multiplier": 1.15}', '2024-01-01', 1, 'seed'),

                    ('age_multiplier', 'under_21', '{"multiplier": 1.80}', '2024-01-01', 1, 'seed'),
                    ('age_multiplier', '21_to_24', '{"multiplier": 1.50}', '2024-01-01', 1, 'seed'),
                    ('age_multiplier', '25_to_29', '{"multiplier": 1.20}', '2024-01-01', 1, 'seed'),
                    ('age_multiplier', '30_to_69', '{"multiplier": 1.00}', '2024-01-01', 1, 'seed'),
                    ('age_multiplier', '70_to_74', '{"multiplier": 1.15}', '2024-01-01', 1, 'seed'),
                    ('age_multiplier', '75_plus', '{"multiplier": 1.35}', '2024-01-01', 1, 'seed'),

                    ('experience_multiplier', 'less_than_1', '{"multiplier": 1.50}', '2024-01-01', 1, 'seed'),
                    ('experience_multiplier', '1_to_2', '{"multiplier": 1.30}', '2024-01-01', 1, 'seed'),
                    ('experience_multiplier', '2_to_3', '{"multiplier": 1.15}', '2024-01-01', 1, 'seed'),
                    ('experience_multiplier', '3_to_5', '{"multiplier": 1.05}', '2024-01-01', 1, 'seed'),
                    ('experience_multiplier', '20_plus', '{"multiplier": 0.95}', '2024-01-01', 1, 'seed'),

                    ('fuel_bonus', 'gasolina', '{"multiplier": 1.00}', '2024-01-01', 1, 'seed'),
                    ('fuel_bonus', 'diesel', '{"multiplier": 1.05}', '2024-01-01', 1, 'seed'),
                    ('fuel_bonus', 'hibrido', '{"multiplier": 0.95}', '2024-01-01', 1, 'seed'),
                    ('fuel_bonus', 'electrico', '{"multiplier": 0.90}', '2024-01-01', 1, 'seed'),

                    ('claims_impact', '0', '{"multiplier": 0.95}', '2024-01-01', 1, 'seed'),
                    ('claims_impact', '1', '{"multiplier": 1.25}', '2024-01-01', 1, 'seed'),
                    ('claims_impact', '2', '{"multiplier": 1.40}', '2024-01-01', 1, 'seed'),
                    ('claims_impact', '3', '{"multiplier": 1.50}', '2024-01-01', 1, 'seed'),
                    ('claims_impact', '4', '{"multiplier": 1.50}', '2024-01-01', 1, 'seed'),
                    ('claims_impact', '5_plus', '{"multiplier": 1.50}', '2024-01-01', 1, 'seed'),

                    ('mileage_risk', 'under_5000', '{"multiplier": 0.90}', '2024-01-01', 1, 'seed'),
                    ('mileage_risk', '5000_to_10000', '{"multiplier": 0.95}', '2024-01-01', 1, 'seed'),
                    ('mileage_risk', '10000_to_15000', '{"multiplier": 1.00}', '2024-01-01', 1, 'seed'),
                    ('mileage_risk', '15000_to_20000', '{"multiplier": 1.05}', '2024-01-01', 1, 'seed'),
                    ('mileage_risk', '20000_to_30000', '{"multiplier": 1.15}', '2024-01-01', 1, 'seed'),
                    ('mileage_risk', '30000_plus', '{"multiplier": 1.30}', '2024-01-01', 1, 'seed'),

                    ('vehicle_age_risk', '0', '{"multiplier": 1.05}', '2024-01-01', 1, 'seed'),
                    ('vehicle_age_risk', '1_to_3', '{"multiplier": 1.00}', '2024-01-01', 1, 'seed'),
                    ('vehicle_age_risk', '4_to_7', '{"multiplier": 0.98}', '2024-01-01', 1, 'seed'),
                    ('vehicle_age_risk', '8_to_12', '{"multiplier": 1.05}', '2024-01-01', 1, 'seed'),
                    ('vehicle_age_risk', '13_to_15', '{"multiplier": 1.10}', '2024-01-01', 1, 'seed'),
                    ('vehicle_age_risk', '16_plus', '{"multiplier": 1.20}', '2024-01-01', 1, 'seed'),

                    ('garage_risk', 'calle', '{"multiplier": 1.15}', '2024-01-01', 1, 'seed'),
                    ('garage_risk', 'comunitario', '{"multiplier": 1.00}', '2024-01-01', 1, 'seed'),
                    ('garage_risk', 'privado', '{"multiplier": 0.95}', '2024-01-01', 1, 'seed'),

                    ('usage_risk', 'personal', '{"multiplier": 1.00}', '2024-01-01', 1, 'seed'),
                    ('usage_risk', 'trabajo', '{"multiplier": 1.10}', '2024-01-01', 1, 'seed'),
                    ('usage_risk', 'mixto', '{"multiplier": 1.05}', '2024-01-01', 1, 'seed'),

                    ('payment_adjustment', 'annual', '{"multiplier": 0.95}', '2024-01-01', 1, 'seed'),
                    ('payment_adjustment', 'semiannual', '{"multiplier": 0.98}', '2024-01-01', 1, 'seed'),
                    ('payment_adjustment', 'monthly', '{"multiplier": 1.00}', '2024-01-01', 1, 'seed')
            """))

            print("Seeding discount rules...")
            conn.execute(text("""
                INSERT INTO discount_rules (rule_type, rule_key, discount_rate, active, priority, effective_date, created_by)
                VALUES
                    ('loyalty', 'nuevo', 0.00, true, 1, '2024-01-01', 'seed'),
                    ('loyalty', 'plata', 0.05, true, 2, '2024-01-01', 'seed'),
                    ('loyalty', 'oro', 0.08, true, 3, '2024-01-01', 'seed'),

                    ('safety_feature', 'airbags', 0.03, true, 1, '2024-01-01', 'seed'),
                    ('safety_feature', 'abs', 0.02, true, 1, '2024-01-01', 'seed'),

                    ('green_vehicle', 'hibrido', 0.05, true, 1, '2024-01-01', 'seed'),
                    ('green_vehicle', 'electrico', 0.08, true, 1, '2024-01-01', 'seed'),

                    ('telematics', 'excellent', 0.15, true, 1, '2024-01-01', 'seed'),
                    ('telematics', 'good', 0.10, true, 1, '2024-01-01', 'seed')
            """))

            print("Seeding regulatory constraints...")
            conn.execute(text("""
                INSERT INTO regulatory_constraints (jurisdiction, constraint_type, constraint_value, regulatory_reference, mandatory, effective_date)
                VALUES
                    ('spain', 'min_premium_rc', '{"min_euro": 180.0}', 'DGSFP Circular 4/2020', true, '2024-01-01'),
                    ('spain', 'min_premium_todo_riesgo', '{"min_euro": 350.0}', 'DGSFP Circular 4/2020', true, '2024-01-01'),
                    ('spain', 'max_price_variation_age', '{"max": 0.30}', 'DGSFP Art 23.4', true, '2024-01-01'),
                    ('spain', 'max_claims_surcharge', '{"max": 1.50}', 'DGSFP Guidelines', true, '2024-01-01'),
                    ('spain', 'prohibited_factors', '["race", "religion", "sexual_orientation"]', 'EU Directive', true, '2024-01-01'),
                    ('spain', 'required_disclosures', '["breakdown_by_coverage", "comparison_to_average"]', 'DGSFP', true, '2024-01-01'),
                    ('spain', 'explainability_required', 'true', 'GDPR', true, '2024-01-01'),
                    ('eu', 'gdpr_compliance', 'true', 'GDPR', true, '2024-01-01'),
                    ('eu', 'data_portability', 'true', 'GDPR', true, '2024-01-01'),
                    ('eu', 'right_to_explanation', 'true', 'GDPR', true, '2024-01-01')
            """))

            print("Seeding model configurations...")
            conn.execute(text("""
                INSERT INTO model_configurations (model_name, model_version, parameters, active, deployed_at, created_by)
                VALUES
                    ('spanish_tariff', 'latest', '{"base_premium": 450.0}', true, NOW(), 'seed'),
                    ('ml_blend', 'latest', '{"blend_ratio_spanish": 0.7, "blend_ratio_ml": 0.3, "ml_multiplier": 1.2}', true, NOW(), 'seed'),
                    ('llm_pricing', 'latest', '{"gpt-4o": {"input": 0.0025, "output": 0.01}, "gpt-4o-mini": {"input": 0.00015, "output": 0.0006}, "claude-3-5-sonnet-20241022": {"input": 0.003, "output": 0.015}, "default": {"input": 0.001, "output": 0.003}}', true, NOW(), 'seed'),
                    ('fallback_heuristic', 'latest', '{"base_premium": 450.0, "young_driver_multiplier": 1.5, "claims_multiplier": 0.3}', true, NOW(), 'seed'),
                    ('market_conditions', 'latest', '{"competitive_pressure": 0.95}', true, NOW(), 'seed'),
                    ('nba_defaults', 'latest', '{"default_confidence": 0.85}', true, NOW(), 'seed'),
                    ('risk_factor_weights', 'latest', '{"driver_age": {"weight": 0.20, "curve": "u_shaped"}, "years_license": {"weight": 0.15, "curve": "decreasing"}, "claims_history": {"weight": 0.25, "curve": "exponential"}}', true, NOW(), 'seed')
            """))

            print("Seeding service endpoints...")
            conn.execute(text("""
                INSERT INTO service_endpoints (service_name, endpoint_url, stub_mode, stub_config, timeout_ms, retry_policy, active)
                VALUES
                    ('dgt', 'http://localhost:8000/api/fake/dgt', true, '{"delay_ms": 80, "vehicle_segments": ["C", "B", "SUV"], "emissions_bands": ["A", "B", "C", "D"], "default_brand": "Seat", "default_model": "Leon"}', 5000, '{"max_attempts": 3, "base_delay_ms": 100}', true),
                    ('mcp', 'http://localhost:8000/api/fake/mcp', true, '{"delay_ms": 90, "score_range": [0.0, 1.7], "stub_version": "fake-1"}', 5000, '{"max_attempts": 3, "base_delay_ms": 100}', true)
            """))

            trans.commit()
            print("\n✅ Database seeding completed successfully!")
            print(f"\nSeeded:")
            print("  - 51 actuarial parameters")
            print("  - 9 discount rules")
            print("  - 10 regulatory constraints")
            print("  - 7 model configurations")
            print("  - 2 service endpoints")

        except Exception as e:
            trans.rollback()
            print(f"\n❌ Error during seeding: {e}")
            raise

if __name__ == "__main__":
    seed_database()
