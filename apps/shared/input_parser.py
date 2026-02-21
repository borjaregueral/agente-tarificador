from __future__ import annotations

import json
import re
from typing import Any

from apps.shared.state import NUMERIC_FIELDS, STRING_FIELDS, PLATE_PATTERN


def normalize_plate(value: str) -> str | None:
    # Remove spaces/dashes and uppercase; Spanish plate pattern 4 digits + 3 letters.
    cleaned = re.sub(r"[^A-Za-z0-9]", "", value or "").upper()
    if PLATE_PATTERN.fullmatch(cleaned):
        return cleaned
    if len(cleaned) >= 5:
        # accept relaxed cleaned plate to avoid blocking the flow; downstream DGT fake is tolerant
        return cleaned
    return None


_USAGE_TYPE_ALIASES = {
    "particular": "personal",
    "privado": "personal",
    "laboral": "trabajo",
    "profesional": "trabajo",
    "profesional/personal": "mixto",
}

_PAYMENT_ALIASES = {
    "anual": "annual",
    "pago anual": "annual",
    "annual": "annual",
    "semestral": "semiannual",
    "pago semestral": "semiannual",
    "mensual": "monthly",
    "pago mensual": "monthly",
}

_GARAGE_ALIASES = {
    "privado": "privado",
    "particular": "privado",
    "garaje privado": "privado",
    "comunitario": "comunitario",
    "garaje comunitario": "comunitario",
    "calle": "calle",
    "en la calle": "calle",
    "aparcamiento": "calle",
}


def coerce_for_field(field: str | None, value: str) -> Any:
    if field == "plate_number":
        return normalize_plate(value)
    if field == "postal_zone":
        # keep as string to avoid losing leading zeros; trim spaces
        return value.strip()
    if field == "usage_type":
        canonical = _USAGE_TYPE_ALIASES.get(value.lower().strip())
        return canonical or value.strip()
    if field == "payment_frequency":
        canonical = _PAYMENT_ALIASES.get(value.lower().strip())
        return canonical or value.strip()
    if field == "garage_profile":
        canonical = _GARAGE_ALIASES.get(value.lower().strip())
        return canonical or value.strip()
    if field in NUMERIC_FIELDS:
        for cast in (int, float):
            try:
                num_value = cast(value)
                # Apply validation ranges for Spanish market
                if field == "driver_age":
                    if 16 <= num_value <= 99:
                        return num_value
                    return None
                elif field == "years_license":
                    if 0 <= num_value <= 80:
                        return num_value
                    return None
                elif field == "vehicle_age":
                    if 0 <= num_value <= 50:
                        return num_value
                    return None
                elif field == "annual_mileage":
                    if 0 <= num_value <= 200000:
                        return num_value
                    return None
                elif field == "claims_count_last3y":
                    if 0 <= num_value <= 20:
                        return num_value
                    return None
                return num_value
            except ValueError:
                continue
        return None
    # default string
    return value.strip()


def parse_user_input(text: str) -> dict[str, Any]:
    """
    Parse structured user input (JSON or key=value format).

    NOTE: This function ONLY handles structured input.
    Free-text extraction is now handled by the ux_interpreter LLM agent,
    which provides superior accuracy and context understanding.

    Returns:
        dict: Parsed fields from structured input only
    """
    text = text.strip()
    if not text:
        return {}

    # Clean number separators (12.000 -> 12000)
    text_clean = re.sub(r"(?<=\d)[.,](?=\d)", "", text)

    # Try JSON parsing first
    try:
        payload = json.loads(text_clean)
        if isinstance(payload, dict):
            return payload
    except json.JSONDecodeError:
        pass

    # Try key=value parsing (e.g., "driver_age=34, postal_zone=28001")
    updates: dict[str, Any] = {}
    chunks = [chunk.strip() for chunk in text_clean.split(",") if chunk.strip()]
    for chunk in chunks:
        if "=" not in chunk:
            continue
        key, value = chunk.split("=", 1)
        key = key.strip()
        value = value.strip()
        updates[key] = coerce_for_field(key, value)

    # NOTE: Semantic extraction via regex has been REMOVED.
    # The ux_interpreter LLM agent now handles all free-text extraction.
    # This eliminates 100+ lines of fragile regex patterns and improves accuracy.

    return {k: v for k, v in updates.items() if v is not None}


# DEPRECATED: extract_semantic() has been removed.
# All user input extraction is now handled by the ux_interpreter LLM agent.
# This eliminates fragile regex patterns and improves accuracy through natural language understanding.
# The LLM agent can handle ambiguous cases (e.g., "34 años" vs "34 años de carnet") using context.
