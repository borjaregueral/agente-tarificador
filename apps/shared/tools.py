from __future__ import annotations

import re
from google.adk.tools import FunctionTool
from google.adk.tools.tool_context import ToolContext
from apps.shared.rag import retrieve_snippets


def update_quote_fields(
    *,
    driver_age: int | None = None,
    years_license: int | None = None,
    postal_zone: str | None = None,
    annual_mileage: int | None = None,
    vehicle_age: int | None = None,
    fuel_type: str | None = None,
    claims_count_last3y: int | None = None,
    loyalty_tier: str | None = None,
    garage_profile: str | None = None,
    usage_type: str | None = None,
    payment_frequency: str | None = None,
    plate_number: str | None = None,
    tool_context: ToolContext | None = None,
) -> dict:
    """
    Tool for agents to update quote fields with comprehensive validation.

    This replaces the old regex-based extraction with LLM-driven extraction.
    All values are validated before being accepted.

    Raises:
        ValueError: If any field value is invalid or out of acceptable range
    """
    # Validation helper
    validation_errors = []

    # Validate numeric ranges
    if driver_age is not None:
        if not isinstance(driver_age, int) or not (16 <= driver_age <= 99):
            validation_errors.append(
                f"driver_age must be between 16 and 99 (got: {driver_age})"
            )

    if years_license is not None:
        if not isinstance(years_license, int) or not (0 <= years_license <= 80):
            validation_errors.append(
                f"years_license must be between 0 and 80 (got: {years_license})"
            )

    if annual_mileage is not None:
        if not isinstance(annual_mileage, int) or not (0 <= annual_mileage <= 200000):
            validation_errors.append(
                f"annual_mileage must be between 0 and 200000 (got: {annual_mileage})"
            )

    if vehicle_age is not None:
        if not isinstance(vehicle_age, int) or not (0 <= vehicle_age <= 50):
            validation_errors.append(
                f"vehicle_age must be between 0 and 50 (got: {vehicle_age})"
            )

    if claims_count_last3y is not None:
        if not isinstance(claims_count_last3y, int) or not (0 <= claims_count_last3y <= 20):
            validation_errors.append(
                f"claims_count_last3y must be between 0 and 20 (got: {claims_count_last3y})"
            )

    # Validate postal zone (5 digits)
    if postal_zone is not None:
        postal_zone = str(postal_zone).strip()
        if not re.match(r'^\d{5}$', postal_zone):
            validation_errors.append(
                f"postal_zone must be exactly 5 digits (got: {postal_zone})"
            )

    # Validate plate number (Spanish format: 4 digits + 3 letters)
    if plate_number is not None:
        plate_clean = re.sub(r'[^A-Za-z0-9]', '', str(plate_number)).upper()
        if not re.match(r'^[0-9]{4}[A-Z]{3}$', plate_clean):
            validation_errors.append(
                f"plate_number must match Spanish format 1234ABC (got: {plate_number})"
            )
        else:
            plate_number = plate_clean  # Normalize

    # Validate categorical fields
    VALID_FUEL_TYPES = {'gasolina', 'diesel', 'hibrido', 'electrico'}
    if fuel_type is not None:
        fuel_type = fuel_type.lower().strip()
        if fuel_type not in VALID_FUEL_TYPES:
            validation_errors.append(
                f"fuel_type must be one of {VALID_FUEL_TYPES} (got: {fuel_type})"
            )

    VALID_LOYALTY_TIERS = {'nuevo', 'plata', 'oro'}
    if loyalty_tier is not None:
        loyalty_tier = loyalty_tier.lower().strip()
        if loyalty_tier not in VALID_LOYALTY_TIERS:
            validation_errors.append(
                f"loyalty_tier must be one of {VALID_LOYALTY_TIERS} (got: {loyalty_tier})"
            )

    VALID_GARAGE_PROFILES = {'calle', 'comunitario', 'privado'}
    if garage_profile is not None:
        garage_profile = garage_profile.lower().strip()
        if garage_profile not in VALID_GARAGE_PROFILES:
            validation_errors.append(
                f"garage_profile must be one of {VALID_GARAGE_PROFILES} (got: {garage_profile})"
            )

    VALID_USAGE_TYPES = {'personal', 'trabajo', 'mixto'}
    if usage_type is not None:
        usage_type = usage_type.lower().strip()
        if usage_type not in VALID_USAGE_TYPES:
            validation_errors.append(
                f"usage_type must be one of {VALID_USAGE_TYPES} (got: {usage_type})"
            )

    VALID_PAYMENT_FREQUENCIES = {'monthly', 'semiannual', 'annual'}
    if payment_frequency is not None:
        payment_frequency = payment_frequency.lower().strip()
        if payment_frequency not in VALID_PAYMENT_FREQUENCIES:
            validation_errors.append(
                f"payment_frequency must be one of {VALID_PAYMENT_FREQUENCIES} (got: {payment_frequency})"
            )

    # If there are validation errors, raise exception
    if validation_errors:
        raise ValueError(
            "Field validation failed:\n  - " + "\n  - ".join(validation_errors)
        )

    # Build updates dict with validated values
    updates = {
        "driver_age": driver_age,
        "years_license": years_license,
        "postal_zone": postal_zone,
        "annual_mileage": annual_mileage,
        "vehicle_age": vehicle_age,
        "fuel_type": fuel_type,
        "claims_count_last3y": claims_count_last3y,
        "loyalty_tier": loyalty_tier,
        "garage_profile": garage_profile,
        "usage_type": usage_type,
        "payment_frequency": payment_frequency,
        "plate_number": plate_number,
    }

    # Filter out None values
    updates = {k: v for k, v in updates.items() if v is not None}

    # Update session state via tool context
    if tool_context:
        for key, value in updates.items():
            tool_context.state[key] = value

    return {
        "status": "success",
        "updated_fields": list(updates.keys()),
        "values": updates,
    }


retrieve_snippets_tool = FunctionTool(retrieve_snippets)
update_quote_fields_tool = FunctionTool(update_quote_fields)
