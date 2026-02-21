from __future__ import annotations

import re
from typing import Any


REQUIRED_FIELDS = [
    "driver_age",
    "years_license",
    "postal_zone",
    "annual_mileage",
    "vehicle_age",
    "fuel_type",
    "claims_count_last3y",
    "loyalty_tier",
    "garage_profile",
    "usage_type",
    "payment_frequency",
    "plate_number",
]

NUMERIC_FIELDS = {
    "driver_age",
    "years_license",
    "annual_mileage",
    "vehicle_age",
    "claims_count_last3y",
}

STRING_FIELDS = {
    "postal_zone",
    "fuel_type",
    "loyalty_tier",
    "garage_profile",
    "usage_type",
    "payment_frequency",
    "plate_number",
}

PLATE_PATTERN = re.compile(r"^[0-9]{4}[A-Z]{3}$")

QUESTION_MAP = {
    "driver_age": "Para calcular el riesgo, ¿qué edad tiene el conductor principal?",
    "years_license": "¿Cuántos años lleva con el carnet? Nos ayuda a medir experiencia.",
    "postal_zone": "¿Cuál es el código postal o la zona? Se usa para el riesgo por zona.",
    "annual_mileage": "¿Aproximadamente cuántos km al año conduce? Es clave para la exposición.",
    "vehicle_age": "¿Cuántos años tiene el coche? Afecta a valor y reparaciones.",
    "fuel_type": "¿Qué combustible usa (gasolina, diésel, híbrido, eléctrico)? Afecta emisiones.",
    "claims_count_last3y": "¿Cuántos siniestros tuvo en los últimos 3 años? Impacta la siniestralidad.",
    "loyalty_tier": "¿Nivel de fidelidad con Mutua (nuevo, plata, oro)? Puede aplicar descuentos.",
    "garage_profile": "¿Dónde duerme el coche por la noche (garaje privado, comunitario, calle)?",
    "usage_type": "¿Uso principal del vehículo (particular, trabajo, mixto)?",
    "payment_frequency": "¿Prefiere pago anual, semestral o mensual?",
    "plate_number": "¿Cuál es la matrícula? Necesitamos validar el vehículo en DGT.",
}


def missing_fields(state: dict[str, Any]) -> list[str]:
    missing: list[str] = []
    for field in REQUIRED_FIELDS:
        if field not in state or state.get(field) is None:
            missing.append(field)
            continue
        value = state.get(field)
        if field == "plate_number":
            if not isinstance(value, str):
                missing.append(field)
                continue
            from apps.shared.input_parser import normalize_plate  # local import to avoid cycle

            if not normalize_plate(value):
                missing.append(field)
                continue
        if field in NUMERIC_FIELDS and not isinstance(value, (int, float)):
            missing.append(field)
            continue
        if field in STRING_FIELDS and not isinstance(value, str):
            missing.append(field)
            continue
        if field in STRING_FIELDS and isinstance(value, str) and not value.strip():
            missing.append(field)
    return missing


def merge_state(state: dict[str, Any], updates: dict[str, Any]) -> dict[str, Any]:
    merged = dict(state)
    for key, value in updates.items():
        if value is not None:
            merged[key] = value
    return merged


def next_missing_field(state: dict[str, Any]) -> str | None:
    missing = missing_fields(state)
    if not missing:
        return None
    pending = state.get("pending_field")
    if pending in missing:
        return pending
    return missing[0]
