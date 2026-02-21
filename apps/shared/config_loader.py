"""
Configuration Loader Service

Centralized configuration management with database-backed storage.
Replaces 100+ hardcoded values across the application.

Usage:
    config = ConfigurationLoader(db_engine)

    # Get actuarial parameter
    zone_multiplier = config.get_actuarial_param('risk_zone', '28')['multiplier']

    # Get discount rules
    loyalty_discounts = config.get_discount_rules('loyalty')

    # Get regulatory constraint
    max_variation = config.get_regulatory_constraint('spain', 'max_price_variation_age')

    # Get model configuration
    model_params = config.get_model_config('spanish_tariff', 'latest')
"""
from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any
from functools import lru_cache
from sqlalchemy import select, and_, or_, text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)


class ConfigurationLoader:
    """
    Centralized configuration management.

    Loads all configuration from database tables, eliminating hardcoded values.
    """

    def __init__(self, db_engine: Engine):
        """
        Initialize configuration loader.

        Args:
            db_engine: SQLAlchemy engine for database connections
        """
        self.engine = db_engine

    def get_actuarial_param(
        self,
        param_type: str,
        param_key: str,
        effective_date: date | None = None
    ) -> dict[str, Any]:
        """
        Get actuarial parameter (risk zone, segment multiplier, age factor, etc.).

        Examples:
            # Get Madrid risk zone multiplier
            >>> config.get_actuarial_param('risk_zone', '28')
            {'multiplier': 1.25, 'description': 'Madrid'}

            # Get vehicle segment C risk
            >>> config.get_actuarial_param('segment_risk', 'C')
            {'multiplier': 1.00, 'description': 'Compact'}

            # Get diesel fuel bonus
            >>> config.get_actuarial_param('fuel_bonus', 'diesel')
            {'multiplier': 1.05, 'description': 'Diesel surcharge'}

        Args:
            param_type: Parameter type (risk_zone, segment_risk, fuel_bonus, etc.)
            param_key: Parameter key (postal prefix, segment code, fuel type, etc.)
            effective_date: Date for which to get parameter (defaults to today)

        Returns:
            dict: Parameter value (typically includes 'multiplier' and 'description')

        Raises:
            ValueError: If parameter not found
        """
        effective_date = effective_date or date.today()

        # Query database using raw SQL for simplicity
        with self.engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT parameter_value
                    FROM actuarial_parameters
                    WHERE parameter_type = :param_type
                      AND parameter_key = :param_key
                      AND effective_date <= :effective_date
                      AND (expiry_date IS NULL OR expiry_date > :effective_date)
                    ORDER BY version DESC
                    LIMIT 1
                """),
                {
                    "param_type": param_type,
                    "param_key": param_key,
                    "effective_date": effective_date
                }
            ).first()

            if not result:
                # Try default value
                if param_key != 'default':
                    logger.warning(
                        f"No actuarial parameter found for {param_type}:{param_key}, "
                        f"trying default"
                    )
                    return self.get_actuarial_param(param_type, 'default', effective_date)

                raise ValueError(
                    f"No actuarial parameter found for {param_type}:{param_key} "
                    f"(effective_date: {effective_date})"
                )

            return result[0]

    def get_discount_rules(
        self,
        rule_type: str,
        effective_date: date | None = None
    ) -> list[dict[str, Any]]:
        """
        Get all active discount rules for a type.

        Examples:
            # Get loyalty discounts
            >>> config.get_discount_rules('loyalty')
            [
                {'rule_key': 'oro', 'discount_rate': 0.08, 'conditions': None},
                {'rule_key': 'plata', 'discount_rate': 0.05, 'conditions': None},
                {'rule_key': 'nuevo', 'discount_rate': 0.00, 'conditions': None}
            ]

        Args:
            rule_type: Rule type (loyalty, safety_feature, green_vehicle, telematics)
            effective_date: Date for which to get rules (defaults to today)

        Returns:
            list: List of active discount rules sorted by priority (highest first)
        """
        effective_date = effective_date or date.today()

        # Query database using raw SQL
        with self.engine.connect() as conn:
            results = conn.execute(
                text("""
                    SELECT rule_key, discount_rate, conditions, priority
                    FROM discount_rules
                    WHERE rule_type = :rule_type
                      AND active = true
                      AND effective_date <= :effective_date
                    ORDER BY priority DESC, rule_key
                """),
                {"rule_type": rule_type, "effective_date": effective_date}
            ).fetchall()

            rules = [
                {
                    'rule_key': row.rule_key,
                    'discount_rate': float(row.discount_rate),
                    'conditions': row.conditions,
                    'priority': row.priority
                }
                for row in results
            ]

            return rules

    def get_discount_rate(
        self,
        rule_type: str,
        rule_key: str,
        effective_date: date | None = None
    ) -> float:
        """
        Get specific discount rate.

        Example:
            >>> config.get_discount_rate('loyalty', 'oro')
            0.08  # 8% discount

        Args:
            rule_type: Rule type (loyalty, safety_feature, etc.)
            rule_key: Specific rule key (oro, airbags, etc.)
            effective_date: Date for which to get rate

        Returns:
            float: Discount rate (0.08 for 8%)

        Raises:
            ValueError: If discount rule not found
        """
        rules = self.get_discount_rules(rule_type, effective_date)
        for rule in rules:
            if rule['rule_key'] == rule_key:
                return rule['discount_rate']

        raise ValueError(f"Discount rule not found: {rule_type}:{rule_key}")

    def get_regulatory_constraint(
        self,
        jurisdiction: str,
        constraint_type: str,
        effective_date: date | None = None
    ) -> Any:
        """
        Get regulatory constraint value (compliance-critical).

        Examples:
            # Get maximum age-based price variation (DGSFP)
            >>> config.get_regulatory_constraint('spain', 'max_price_variation_age')
            0.30  # Maximum 30% variation

            # Get minimum RC premium
            >>> config.get_regulatory_constraint('spain', 'min_premium_rc')
            180.0  # Euros

        Args:
            jurisdiction: Jurisdiction (spain, eu)
            constraint_type: Constraint type (max_price_variation_age, min_premium_rc, etc.)
            effective_date: Date for which to get constraint

        Returns:
            Any: Constraint value (can be number, dict, etc.)

        Raises:
            ValueError: If constraint not found
        """
        effective_date = effective_date or date.today()

        # Query database using raw SQL
        with self.engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT constraint_value
                    FROM regulatory_constraints
                    WHERE jurisdiction = :jurisdiction
                      AND constraint_type = :constraint_type
                      AND effective_date <= :effective_date
                    ORDER BY effective_date DESC
                    LIMIT 1
                """),
                {
                    "jurisdiction": jurisdiction,
                    "constraint_type": constraint_type,
                    "effective_date": effective_date
                }
            ).first()

            if not result:
                raise ValueError(
                    f"Regulatory constraint not found: {jurisdiction}:{constraint_type}"
                )

            constraint_value = result[0]

            # Extract scalar value if it's a simple dict
            if isinstance(constraint_value, dict):
                if 'value' in constraint_value:
                    constraint_value = constraint_value['value']
                elif 'max' in constraint_value:
                    constraint_value = constraint_value['max']
                elif 'min' in constraint_value:
                    constraint_value = constraint_value['min']
                elif 'min_euro' in constraint_value:
                    constraint_value = constraint_value['min_euro']
            # Handle boolean values stored as strings
            elif isinstance(constraint_value, str):
                if constraint_value.lower() == 'true':
                    constraint_value = True
                elif constraint_value.lower() == 'false':
                    constraint_value = False

            return constraint_value

    def get_model_config(
        self,
        model_name: str,
        version: str = "latest"
    ) -> dict[str, Any]:
        """
        Get model configuration and parameters.

        Examples:
            # Get spanish tariff model config
            >>> config.get_model_config('spanish_tariff', 'latest')
            {
                'base_premium': 450.0,
                'adjustment_factor': 1.0,
                'regulatory_floor': 180.0
            }

            # Get ML blend config
            >>> config.get_model_config('ml_blend', 'v2.1.0')
            {
                'blend_ratio_spanish': 0.7,
                'blend_ratio_ml': 0.3,
                'ml_multiplier': 1.2
            }

        Args:
            model_name: Model name (spanish_tariff, ml_blend, llm_pricing)
            version: Model version (default: 'latest')

        Returns:
            dict: Model parameters

        Raises:
            ValueError: If model configuration not found
        """
        # Query database using raw SQL
        with self.engine.connect() as conn:
            if version == "latest":
                # Get latest active version
                result = conn.execute(
                    text("""
                        SELECT parameters
                        FROM model_configurations
                        WHERE model_name = :model_name
                          AND active = true
                        ORDER BY deployed_at DESC
                        LIMIT 1
                    """),
                    {"model_name": model_name}
                ).first()
            else:
                # Get specific version
                result = conn.execute(
                    text("""
                        SELECT parameters
                        FROM model_configurations
                        WHERE model_name = :model_name
                          AND model_version = :version
                        LIMIT 1
                    """),
                    {"model_name": model_name, "version": version}
                ).first()

            if not result:
                raise ValueError(
                    f"Model configuration not found: {model_name}:{version}"
                )

            return result[0]

    def get_service_endpoint(self, service_name: str) -> dict[str, Any]:
        """
        Get service endpoint configuration.

        Example:
            >>> config.get_service_endpoint('dgt')
            {
                'endpoint_url': 'https://api.dgt.es/v1',
                'stub_mode': False,
                'timeout_ms': 5000,
                'retry_policy': {'max_attempts': 3, 'base_delay_ms': 100}
            }

        Args:
            service_name: Service name (dgt, mcp, llm_api)

        Returns:
            dict: Service endpoint configuration

        Raises:
            ValueError: If service endpoint not found
        """
        # Query database using raw SQL
        with self.engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT endpoint_url, stub_mode, stub_config, timeout_ms,
                           retry_policy, circuit_breaker_config
                    FROM service_endpoints
                    WHERE service_name = :service_name
                      AND active = true
                    LIMIT 1
                """),
                {"service_name": service_name}
            ).first()

            if not result:
                raise ValueError(f"Service endpoint not found: {service_name}")

            endpoint_config = {
                'endpoint_url': result.endpoint_url,
                'stub_mode': result.stub_mode,
                'stub_config': result.stub_config,
                'timeout_ms': result.timeout_ms,
                'retry_policy': result.retry_policy,
                'circuit_breaker_config': result.circuit_breaker_config,
            }

            return endpoint_config

    def invalidate_cache(self, pattern: str | None = None):
        """
        Invalidate configuration cache.

        Call this after updating configuration in the database.

        Args:
            pattern: Cache key pattern to invalidate (None = all config cache)

        Examples:
            # Invalidate all cache
            >>> config.invalidate_cache()

            # Invalidate specific type
            >>> config.invalidate_cache('actuarial:*')
            >>> config.invalidate_cache('discount_rules:*')
        """
        # Note: Implementation depends on cache backend
        # For Redis: use DEL or SCAN + DEL
        # For now, just log
        logger.info(f"Cache invalidation requested: pattern={pattern}")
        # TODO: Implement cache invalidation based on cache backend


# Global configuration loader instance (initialized in main app startup)
_config_loader: ConfigurationLoader | None = None


def get_config_loader() -> ConfigurationLoader:
    """Get global configuration loader instance"""
    if _config_loader is None:
        raise RuntimeError(
            "ConfigurationLoader not initialized. "
            "Call init_config_loader(engine) during app startup."
        )
    return _config_loader


def init_config_loader(db_engine: Engine) -> ConfigurationLoader:
    """
    Initialize global configuration loader.

    Call this during application startup.

    Args:
        db_engine: SQLAlchemy engine

    Returns:
        ConfigurationLoader: Initialized configuration loader
    """
    global _config_loader
    _config_loader = ConfigurationLoader(db_engine)
    logger.info("ConfigurationLoader initialized")
    return _config_loader
